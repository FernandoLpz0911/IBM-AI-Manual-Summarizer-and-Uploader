import json
from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase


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
