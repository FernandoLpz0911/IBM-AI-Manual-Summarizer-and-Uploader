import io
import json
import time
from unittest.mock import MagicMock, patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase

from pypdf import PdfWriter

from firebase_admin import auth

from api import documents
from api.pdf import clean_text
from api.search import count_words, find_quote, rank_pages
from api.tests.fake_firestore import FakeFirestore
from api.views import NOT_IN_MANUAL, SAMPLE
from api.watsonx import WatsonxError, ask_watsonx


PAGES = ['Welcome.', 'Check the valve pressure daily.']


@patch.dict('os.environ', {'WATSONX_APIKEY': 'test-key', 'PROJECT_ID': 'test-project'})
class ApiTests(SimpleTestCase):
    def setUp(self):
        self.db = FakeFirestore()
        ask = patch('api.views.ask_watsonx', return_value=('Daily.', 'check the valve  pressure daily'))
        verify = patch('api.auth.auth.verify_id_token', return_value={'uid': 'ana'})
        for target in (patch('api.documents.DB_CLIENT', self.db), verify, ask):
            started = target.start()
            self.addCleanup(target.stop)
        self.ask = started
        self.mine = documents.save('ana', 'pump.pdf', PAGES, 'a')
        self.theirs = documents.save('ben', 'saw.pdf', PAGES, 'b')

    def post(self, path, body, signed_in=True):
        headers = {'Authorization': 'Bearer test-token'} if signed_in else {}
        return self.client.post(path, json.dumps(body), content_type='application/json', headers=headers)

    def chat(self, question='How often do I check the valve?'):
        return self.post('/api/chat/', {'question': question, 'doc_id': self.mine})

    def test_everything_but_the_sample_needs_sign_in(self):
        for path in ('chat', 'doc-content', 'delete', 'upload'):
            response = self.post(f'/api/{path}/', {'question': 'valve', 'doc_id': self.mine}, signed_in=False)
            self.assertEqual(response.status_code, 401, path)
        self.assertEqual(self.client.get('/api/library/').status_code, 401)
        self.ask.assert_not_called()

    def test_expired_sign_in(self):
        with patch('api.auth.auth.verify_id_token', side_effect=auth.ExpiredIdTokenError('old', None)):
            self.assertEqual(self.chat().status_code, 401)

    def test_someone_elses_document_does_not_exist_for_you(self):
        for path in ('chat', 'doc-content', 'delete'):
            response = self.post(f'/api/{path}/', {'question': 'valve', 'doc_id': self.theirs})
            self.assertEqual(response.status_code, 404, path)
        self.ask.assert_not_called()
        self.assertEqual(documents.pages(self.theirs), PAGES)

    def test_a_strange_document_id_is_refused(self):
        for doc_id in (None, '', 5, 'a/pages/0'):
            self.assertEqual(self.post('/api/doc-content/', {'doc_id': doc_id}).status_code, 400)

    def test_chat_answers_and_remembers_the_question(self):
        answer = {
            'answer': 'Daily.',
            'reference_index': 1,
            'quote': 'Check the valve pressure daily',
            'closest_pages': [],
        }
        self.assertEqual(self.chat('How often?  Valve').json(), answer)
        self.assertIn('valve pressure', self.ask.call_args.args[0])
        opened = self.post('/api/doc-content/', {'doc_id': self.mine}).json()
        self.assertEqual(opened, {
            'content': PAGES, 'questions': [{'question': 'How often?  Valve', **answer}],
        })

    def test_the_answer_arrives_even_if_it_cannot_be_saved(self):
        with patch('api.documents.save_question', side_effect=RuntimeError), self.assertLogs('api.views', 'ERROR'):
            self.assertEqual(self.chat().json()['answer'], 'Daily.')

    def test_library_and_delete(self):
        listed = self.client.get('/api/library/', headers={'Authorization': 'Bearer t'}).json()['documents']
        self.assertEqual([document['title'] for document in listed], ['pump.pdf'])
        self.assertEqual(self.post('/api/delete/', {'doc_id': self.mine}).status_code, 200)
        self.assertEqual(self.post('/api/doc-content/', {'doc_id': self.mine}).status_code, 404)

    def test_daily_limit(self):
        with patch('api.views.QUESTIONS_A_DAY', 1):
            self.assertEqual(self.chat().status_code, 200)
            response = self.chat()
        self.assertEqual(response.status_code, 429)
        self.assertIn('tomorrow', response.json()['error'])
        self.assertEqual(self.ask.call_count, 1)

    def test_a_question_that_failed_does_not_count(self):
        with patch('api.views.QUESTIONS_A_DAY', 1):
            self.ask.side_effect = WatsonxError
            self.assertEqual(self.chat().status_code, 503)
            self.ask.side_effect = None
            self.assertEqual(self.chat().status_code, 200)

    def test_sample_manual_needs_no_account(self):
        sample = self.client.get('/api/sample/').json()
        self.assertIn('drain the tank', sample['suggestions'][0])
        self.ask.return_value = ('Every day.', 'Drain water from the tank after every day of use.')
        with patch('api.views.SAMPLE_QUESTIONS_A_DAY', 1):
            question = {'question': sample['suggestions'][0]}
            answered = self.post('/api/sample/chat/', question, signed_in=False).json()
            refused = self.post('/api/sample/chat/', question, signed_in=False)
        self.assertIn('Maintenance schedule', sample['content'][answered['reference_index']])
        self.assertEqual(refused.status_code, 429)

    def test_the_live_model_is_used_when_credentials_are_set(self):
        self.assertEqual(self.chat().status_code, 200)
        self.ask.assert_called()

    def test_the_right_page_is_sent_for_each_suggested_question(self):
        titles = ['Maintenance schedule', 'Troubleshooting', 'Changing the oil']
        for question, title in zip(SAMPLE['suggestions'], titles, strict=True):
            self.post('/api/sample/chat/', {'question': question}, signed_in=False)
            self.assertIn(title, self.ask.call_args.args[0])

    def test_other_websites_may_not_call_the_api(self):
        for origin, allowed in (('http://localhost:5173', True), ('https://example.com', False)):
            response = self.client.get('/api/sample/', headers={'Origin': origin})
            self.assertEqual('Access-Control-Allow-Origin' in response.headers, allowed)

    def test_upload_rejects_a_file_that_is_not_a_pdf(self):
        upload = SimpleUploadedFile('notes.pdf', b'just some text', content_type='application/pdf')
        response = self.client.post('/api/upload/', {'file': upload}, headers={'Authorization': 'Bearer test-token'})
        self.assertEqual(response.status_code, 400)

    def upload(self, writer):
        out = io.BytesIO()
        writer.write(out)
        upload = SimpleUploadedFile('manual.pdf', out.getvalue(), content_type='application/pdf')
        return self.client.post('/api/upload/', {'file': upload}, headers={'Authorization': 'Bearer test-token'})

    def test_upload(self):
        writer = PdfWriter()
        writer.add_blank_page(200, 200)
        with patch('api.pdf.clean_text', return_value='Oil the hinge.'):
            response = self.upload(writer)
            self.assertEqual(documents.pages(response.json()['id']), ['Oil the hinge.'])
            again = self.upload(writer)
        self.assertEqual(again.status_code, 409)
        self.assertIn('manual.pdf', again.json()['error'])

    def test_upload_explains_a_pdf_without_text(self):
        writer = PdfWriter()
        writer.add_blank_page(200, 200)
        response = self.upload(writer)
        self.assertEqual(response.status_code, 400)
        self.assertIn('scan', response.json()['error'])

    def test_upload_explains_a_pdf_with_a_password(self):
        writer = PdfWriter()
        writer.add_blank_page(200, 200)
        writer.encrypt('secret', algorithm='RC4-128')
        response = self.upload(writer)
        self.assertEqual(response.status_code, 400)
        self.assertIn('password', response.json()['error'])

    def test_chat_refuses_an_answer_whose_quote_is_not_in_the_manual(self):
        for reply in [('Weekly.', 'Check the valve pressure weekly.'), ('Daily.', None), (None, None)]:
            self.ask.return_value = reply
            data = self.chat('How often do I check the valve?').json()
            self.assertEqual(data['answer'], NOT_IN_MANUAL)
            self.assertIsNone(data['reference_index'])
            self.assertEqual(data['closest_pages'], [1])

    def test_chat_does_not_ask_the_model_when_no_page_fits(self):
        self.assertEqual(self.chat('Who won the game?').json()['answer'], NOT_IN_MANUAL)
        self.ask.assert_not_called()

    def test_chat_says_when_the_model_is_down(self):
        self.ask.side_effect = WatsonxError
        self.assertEqual(self.chat('valve').status_code, 503)

    def test_chat_refuses_a_very_long_question(self):
        self.assertEqual(self.chat('valve ' * 300).status_code, 400)

    def test_upload_refuses_large_files(self):
        writer = PdfWriter()
        for _ in range(3):
            writer.add_blank_page(200, 200)
        with patch('api.pdf.MAX_PAGES', 2):
            self.assertIn('more than 2 pages', self.upload(writer).json()['error'])
        with patch('api.views.MAX_FILE_MB', 0):
            self.assertIn('larger than', self.upload(writer).json()['error'])

    def test_errors_do_not_reach_the_visitor(self):
        with patch('api.documents.find', side_effect=RuntimeError('db host 10.0.0.5')):
            with self.assertLogs('api.views', 'ERROR'):
                response = self.post('/api/doc-content/', {'doc_id': self.mine})
        self.assertEqual(response.status_code, 500)
        self.assertNotIn('10.0.0.5', response.content.decode())


@patch.dict('os.environ', {'WATSONX_APIKEY': '', 'PROJECT_ID': ''})
class OfflineAnswerTests(SimpleTestCase):
    """With no watsonx credentials, the app answers from the manual itself, so the no-account
    sample demo still works without an IBM account."""

    def setUp(self):
        target = patch('api.documents.DB_CLIENT', FakeFirestore())
        target.start()
        self.addCleanup(target.stop)

    def test_sample_answers_from_the_manual_without_calling_watsonx(self):
        sample = self.client.get('/api/sample/').json()
        question = sample['suggestions'][0]  # about draining the tank
        with patch('api.views.ask_watsonx') as ask:
            answered = self.client.post(
                '/api/sample/chat/', json.dumps({'question': question}), content_type='application/json',
            ).json()
            ask.assert_not_called()
        self.assertIsNotNone(answered['reference_index'])
        self.assertNotEqual(answered['answer'], NOT_IN_MANUAL)
        # The answer is a real sentence copied from the page it points to, not a guess.
        self.assertIn(answered['quote'], sample['content'][answered['reference_index']])

    def test_a_question_the_manual_does_not_cover_is_refused(self):
        with patch('api.views.ask_watsonx') as ask:
            answered = self.client.post(
                '/api/sample/chat/', json.dumps({'question': 'Who won the game last night?'}),
                content_type='application/json',
            ).json()
            ask.assert_not_called()
        self.assertEqual(answered['answer'], NOT_IN_MANUAL)


@patch.dict('os.environ', {'WATSONX_APIKEY': 'test-key', 'PROJECT_ID': 'test-project'})
class WatsonxTests(SimpleTestCase):
    def ask(self, text, status=200):
        token = MagicMock(status_code=200, json=lambda: {'access_token': 'token', 'expiration': 0})
        reply = MagicMock(ok=status == 200, status_code=status, text='secret detail', json=lambda: {'results': [{'generated_text': text}]})
        with patch('api.watsonx.requests.post', side_effect=[token, reply]):
            return ask_watsonx('Some page text', 'A question')

    def test_reads_json_with_text_around_it(self):
        self.assertEqual(self.ask('Sure. {"answer": "Yes", "quote": "It is on."} Done.'), ('Yes', 'It is on.'))

    def test_ignores_a_made_up_next_question(self):
        text = '{"answer": "Yes", "quote": "It is on."}\n<|user|>\nAnd then? {"answer": "Never"}'
        self.assertEqual(self.ask(text), ('Yes', 'It is on.'))

    def test_anything_but_json_is_not_an_answer(self):
        self.assertEqual(self.ask('Every 4 hours'), (None, None))
        self.assertEqual(self.ask('{"answer": oops'), (None, None))

    def test_the_ibm_token_is_kept_until_it_runs_out(self):
        token = MagicMock(json=lambda: {'access_token': 'token', 'expiration': time.time() + 3600})
        reply = MagicMock(json=lambda: {'results': [{'generated_text': '{}'}]})
        with patch('api.watsonx._token', {'value': None, 'expires': 0}):
            with patch('api.watsonx.requests.post', side_effect=[token, reply, reply]) as post:
                ask_watsonx('Page', 'First?')
                ask_watsonx('Page', 'Second?')
        self.assertEqual(post.call_count, 3)

    def test_ibm_errors_stay_in_the_log(self):
        with self.assertLogs('api.watsonx', 'ERROR'), self.assertRaises(WatsonxError) as raised:
            self.ask('', status=500)
        self.assertEqual(str(raised.exception), '')


class QuoteTests(SimpleTestCase):
    PAGES = [
        {'page_number': 3, 'text': 'Wear gloves.'},
        {'page_number': 7, 'text': 'Tighten the bolt to 45 Nm. Then close the cover.'},
    ]

    def test_finds_the_page_and_the_printed_text(self):
        self.assertEqual(
            find_quote('tighten the  bolt to 45 nm', self.PAGES), (7, 'Tighten the bolt to 45 Nm')
        )

    def test_a_changed_number_is_not_a_quote(self):
        self.assertEqual(find_quote('Tighten the bolt to 54 Nm.', self.PAGES), (None, None))
        self.assertEqual(find_quote('Tighten the bolt to 4', self.PAGES), (None, None))

    def test_a_word_or_two_is_not_a_quote(self):
        for quote in [None, '', 'the bolt']:
            self.assertEqual(find_quote(quote, self.PAGES), (None, None))


class SearchTests(SimpleTestCase):
    PAGES = [
        'This is the introduction. It is for the operator and it is in the manual. ' * 20,
        'Replace the filters every month.',
        'Open the valve. The pressure is on the gauge.',
    ]

    def found(self, question):
        return rank_pages(question, [count_words(text) for text in self.PAGES])

    def test_common_words_do_not_pick_the_page(self):
        self.assertEqual(self.found('What is the pressure in the valve?'), [2])

    def test_common_words_that_end_in_s(self):
        self.assertEqual(count_words('Does this do it?'), {})

    def test_plurals_match(self):
        self.assertEqual(self.found('When do I replace a filter?'), [1])

    def test_nothing_fits(self):
        self.assertEqual(self.found('What is it?'), [])
        self.assertEqual(self.found('Who won the game?'), [])
        self.assertEqual(rank_pages('valve', []), [])


class CleanTextTests(SimpleTestCase):
    def test_joins_spaced_out_letters(self):
        self.assertEqual(clean_text('N o t i c e  o f  c h a n g e'), 'Notice o f change')

    def test_leaves_normal_text_alone(self):
        self.assertEqual(clean_text('Take option B a day\n later'), 'Take option B a day later')
        self.assertEqual(clean_text(None), '')
