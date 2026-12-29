import io
import json
from unittest.mock import MagicMock, patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase

from pypdf import PdfWriter

from api.search import best_pages
from api.views import clean_text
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

    def upload(self, writer):
        out = io.BytesIO()
        writer.write(out)
        upload = SimpleUploadedFile('manual.pdf', out.getvalue(), content_type='application/pdf')
        return self.client.post('/api/upload/', {'file': upload}, headers={'Authorization': 'Bearer test-token'})

    def test_upload_explains_a_pdf_without_text(self):
        writer = PdfWriter()
        writer.add_blank_page(200, 200)
        with patch('api.views.DB_CLIENT') as db:
            response = self.upload(writer)
        self.assertEqual(response.status_code, 400)
        self.assertIn('scan', response.json()['error'])
        db.collection.assert_not_called()

    def test_upload_explains_a_pdf_with_a_password(self):
        writer = PdfWriter()
        writer.add_blank_page(200, 200)
        writer.encrypt('secret', algorithm='RC4-128')
        response = self.upload(writer)
        self.assertEqual(response.status_code, 400)
        self.assertIn('password', response.json()['error'])

    def test_chat_drops_a_page_the_model_was_not_given(self):
        self.ask.return_value = {'answer': 'Daily.', 'reference_index': 99}
        with patch('api.views.DB_CLIENT', database_with_document('ana')):
            response = self.post('/api/chat/', {'question': 'valve', 'doc_id': 'd1'})
        self.assertIsNone(response.json()['reference_index'])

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

    def test_ignores_a_made_up_next_question(self):
        text = '{"answer": "Every 4 hours", "reference_index": "2"}\n<|user|>\nAnd then? {"answer": "Never"}'
        self.assertEqual(self.ask(text), {'answer': 'Every 4 hours', 'reference_index': 2})

    def test_shows_broken_json_as_text(self):
        self.assertEqual(self.ask('{"answer": oops')['answer'], '{"answer": oops')

    def test_ibm_errors_stay_in_the_log(self):
        with self.assertLogs('api.watsonx', 'ERROR'):
            self.assertEqual(self.ask('', status=500), UNAVAILABLE)


class SearchTests(SimpleTestCase):
    PAGES = [
        {'page_number': 0, 'text': 'This is the introduction. It is for the operator and it is in the manual. ' * 20},
        {'page_number': 1, 'text': 'Replace the filters every month.'},
        {'page_number': 2, 'text': 'Open the valve. The pressure is on the gauge.'},
    ]

    def found(self, question):
        return [page['page_number'] for page in best_pages(question, self.PAGES)]

    def test_common_words_do_not_pick_the_page(self):
        self.assertEqual(self.found('What is the pressure in the valve?'), [2])

    def test_plurals_match(self):
        self.assertEqual(self.found('When do I replace a filter?'), [1])

    def test_nothing_fits(self):
        self.assertEqual(self.found('What is it?'), [])
        self.assertEqual(self.found('Who won the game?'), [])
        self.assertEqual(best_pages('valve', []), [])


class CleanTextTests(SimpleTestCase):
    def test_joins_spaced_out_letters(self):
        self.assertEqual(clean_text('N o t i c e  o f  c h a n g e'), 'Notice o f change')

    def test_leaves_normal_text_alone(self):
        self.assertEqual(clean_text('Take option B a day\n later'), 'Take option B a day later')
        self.assertEqual(clean_text(None), '')
