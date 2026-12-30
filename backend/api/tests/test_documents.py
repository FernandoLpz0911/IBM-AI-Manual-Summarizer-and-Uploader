from unittest.mock import patch

from django.test import SimpleTestCase

from api import documents
from api.tests.fake_firestore import FakeFirestore

PAGES = ['Welcome to the manual.', 'Check the valve pressure daily.', '', 'Replace the filter.']


class DocumentsTests(SimpleTestCase):
    def setUp(self):
        self.db = FakeFirestore()
        fake = patch('api.documents.DB_CLIENT', self.db)
        fake.start()
        self.addCleanup(fake.stop)

    def save(self, user='ana', pages=PAGES, file_hash='abc'):
        return documents.save(user, 'pump.pdf', pages, file_hash)

    def test_a_saved_document_can_be_read_back(self):
        doc_id = self.save()
        self.assertEqual(documents.pages(doc_id), PAGES)
        [listed] = documents.library('ana')
        self.assertEqual((listed['title'], listed['page_count'], listed['ready']), ('pump.pdf', 4, True))
        self.assertEqual(documents.library('ben'), [])

    def test_long_manuals_need_more_than_one_batch(self):
        pages = [f'Page {number}' for number in range(500)]
        self.assertEqual(documents.pages(self.save(pages=pages)), pages)

    def test_a_failed_upload_leaves_nothing_behind(self):
        with patch('api.documents._save_index', side_effect=RuntimeError), self.assertRaises(RuntimeError):
            self.save()
        self.assertEqual(self.db.data, {})

    def test_an_interrupted_upload_is_not_ready(self):
        doc_id = self.save()
        documents._document(doc_id).update({'status': 'processing'})
        self.assertFalse(documents.library('ana')[0]['ready'])
        self.save()  # and the file can be uploaded again

    def test_the_same_file_twice(self):
        self.save()
        with self.assertRaises(documents.AlreadyUploaded):
            self.save()
        self.save(user='ben')

    def test_a_question_reads_only_a_few_pages(self):
        doc_id = self.save(pages=[f'Part {n} has a bolt.' for n in range(300)] + ['Check the valve.'])
        self.db.reads = 0
        [page] = documents.closest_pages(doc_id, 'Where is the valve?')
        self.assertEqual(page, {'page_number': 300, 'text': 'Check the valve.'})
        self.assertLess(self.db.reads, 6)

    def test_older_documents_get_an_index_on_the_first_question(self):
        doc_id = self.save()
        index = ('documents', doc_id, 'index', 'words')
        del self.db.data[index]
        self.assertEqual(documents.closest_pages(doc_id, 'valve')[0]['page_number'], 1)
        self.assertIn(index, self.db.data)

    def test_delete_removes_everything(self):
        doc_id = self.save()
        documents.save_question(doc_id, 'valve?', {'answer': 'Daily.'})
        documents.delete(doc_id)
        self.assertEqual(self.db.data, {})

    def test_past_questions_come_back_in_order(self):
        doc_id = self.save()
        for number in range(60):
            documents.save_question(doc_id, f'Question {number}', {'answer': 'Yes.'})
        past = documents.questions(doc_id)
        self.assertEqual([past[0], past[-1]], [
            {'question': 'Question 10', 'answer': 'Yes.'}, {'question': 'Question 59', 'answer': 'Yes.'},
        ])

    def test_daily_limit(self):
        self.assertEqual([documents.take_question('ana', 2) for _ in range(4)], [True, True, False, False])
        self.assertTrue(documents.take_question('ben', 2))
        documents.give_back_question('ana')
        self.assertTrue(documents.take_question('ana', 2))
