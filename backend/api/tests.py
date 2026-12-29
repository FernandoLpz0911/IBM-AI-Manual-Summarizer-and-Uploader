import json
from unittest.mock import MagicMock, patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase

from api.watsonx import UNAVAILABLE, ask_watsonx


def database_with_document(owner):
    db = MagicMock()
    document = db.collection.return_value.document.return_value
    document.get.return_value.exists = True
    document.get.return_value.to_dict.return_value = {'user_id': owner}

    page = MagicMock()
    page.to_dict.return_value = {'page_number': 4, 'text': 'Check the valve pressure daily.'}
    pages = document.collection.return_value
    pages.stream.return_value = [page]
    pages.order_by.return_value.stream.return_value = [page]
    return db


class DocumentAccessTests(SimpleTestCase):
    def post(self, path, body, signed_in=True):
        headers = {'Authorization': 'Bearer test-token'} if signed_in else {}
        return self.client.post(path, json.dumps(body), content_type='application/json', headers=headers)

    def setUp(self):
        verify = patch('api.auth.auth.verify_id_token', return_value={'uid': 'ana'})
        verify.start()
        self.addCleanup(verify.stop)

        ask = patch('api.views.ask_watsonx', return_value={'answer': 'Daily.', 'reference_index': 4})
        self.ask = ask.start()
        self.addCleanup(ask.stop)

    def test_chat_needs_sign_in(self):
        response = self.post('/api/chat/', {'question': 'valve', 'doc_id': 'd1'}, signed_in=False)
        self.assertEqual(response.status_code, 401)
        self.ask.assert_not_called()

    def test_chat_refuses_someone_elses_document(self):
        with patch('api.views.DB_CLIENT', database_with_document('ben')):
            response = self.post('/api/chat/', {'question': 'valve', 'doc_id': 'd1'})
        self.assertEqual(response.status_code, 404)
        self.ask.assert_not_called()

    def test_chat_answers_from_your_own_document(self):
        with patch('api.views.DB_CLIENT', database_with_document('ana')):
            response = self.post('/api/chat/', {'question': 'valve', 'doc_id': 'd1'})
        self.assertEqual(response.json()['answer'], 'Daily.')
        self.assertIn('valve pressure', self.ask.call_args.args[0])

    def test_reading_refuses_someone_elses_document(self):
        with patch('api.views.DB_CLIENT', database_with_document('ben')):
            response = self.post('/api/doc-content/', {'doc_id': 'd1'})
        self.assertEqual(response.status_code, 404)

    def test_reading_your_own_document(self):
        with patch('api.views.DB_CLIENT', database_with_document('ana')):
            response = self.post('/api/doc-content/', {'doc_id': 'd1'})
        self.assertEqual(response.json()['content'], ['Check the valve pressure daily.'])

    def test_upload_rejects_a_file_that_is_not_a_pdf(self):
        upload = SimpleUploadedFile('notes.pdf', b'just some text', content_type='application/pdf')
        response = self.client.post('/api/upload/', {'file': upload}, headers={'Authorization': 'Bearer test-token'})
        self.assertEqual(response.status_code, 400)

    def test_errors_do_not_reach_the_visitor(self):
        with patch('api.views.DB_CLIENT', MagicMock(collection=MagicMock(side_effect=RuntimeError('db host 10.0.0.5')))):
            with self.assertLogs('api.views', 'ERROR'):
                response = self.post('/api/doc-content/', {'doc_id': 'd1'})
        self.assertEqual(response.status_code, 500)
        self.assertNotIn('10.0.0.5', response.content.decode())


@patch.dict('os.environ', {'WATSONX_APIKEY': 'test-key', 'PROJECT_ID': 'test-project'})
class WatsonxTests(SimpleTestCase):
    def ask(self, text, status=200):
        token = MagicMock(status_code=200, json=lambda: {'access_token': 'token'})
        reply = MagicMock(status_code=status, text='secret detail', json=lambda: {'results': [{'generated_text': text}]})
        with patch('api.watsonx.requests.post', side_effect=[token, reply]):
            return ask_watsonx('Some page text', 'A question')

    def test_reads_json_with_text_around_it(self):
        self.assertEqual(
            self.ask('Sure. {"answer": "Every 4 hours", "reference_index": 2} Done.'),
            {'answer': 'Every 4 hours', 'reference_index': 2},
        )

    def test_uses_plain_text_when_there_is_no_json(self):
        self.assertEqual(self.ask(' Every 4 hours '), {'answer': 'Every 4 hours', 'reference_index': None})

    def test_ibm_errors_stay_in_the_log(self):
        with self.assertLogs('api.watsonx', 'ERROR'):
            self.assertEqual(self.ask('', status=500), UNAVAILABLE)
