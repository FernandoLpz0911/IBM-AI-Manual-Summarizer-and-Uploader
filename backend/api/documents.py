"""Everything stored in Firestore.

documents/{id}                 owner, title, summary, page count, file hash, status
documents/{id}/pages/{n}       the text of one page
documents/{id}/index/words     how often each word is on each page, for the search
documents/{id}/questions/{id}  past questions with their answers
usage/{user}/days/{date}       questions asked that day
"""
import json
import zlib
from datetime import datetime, timezone

from firebase_admin import firestore

from config.firebase_config import db as DB_CLIENT
from .search import count_words, rank_pages

# Firestore allows 500 writes in a batch and 1 MiB in a document.
BATCH_SIZE = 450
MAX_INDEX_BYTES = 1_000_000


class AlreadyUploaded(Exception):
    """This user has the same file under another document. The message is its title."""


def _document(doc_id):
    return DB_CLIENT.collection('documents').document(doc_id)


def find(doc_id, user_id):
    """The document's fields, or None if it does not exist or belongs to someone else."""
    snapshot = _document(doc_id).get()
    fields = snapshot.to_dict() if snapshot.exists else None
    return fields if fields and fields.get('user_id') == user_id else None


def library(user_id):
    found = DB_CLIENT.collection('documents').where('user_id', '==', user_id).stream()
    documents = [(snapshot.id, snapshot.to_dict()) for snapshot in found]
    documents.sort(key=lambda d: str(d[1].get('created_at') or ''), reverse=True)
    return [{
        'id': doc_id,
        'title': fields.get('title', 'Untitled'),
        'summary': fields.get('summary', ''),
        'uploadDate': str(fields.get('created_at') or ''),
        'page_count': fields.get('page_count', 0),
        # Documents from before there was a status were only listed once they were complete.
        'ready': fields.get('status', 'ready') == 'ready',
    } for doc_id, fields in documents]


def save(user_id, title, pages, file_hash):
    """Store a new document and return its id."""
    for snapshot in DB_CLIENT.collection('documents').where('user_id', '==', user_id).stream():
        fields = snapshot.to_dict()
        if fields.get('file_hash') == file_hash and fields.get('status') == 'ready':
            raise AlreadyUploaded(fields['title'])

    reference = DB_CLIENT.collection('documents').document()
    reference.set({
        'user_id': user_id,
        'title': title,
        'summary': next(filter(None, pages))[:300] + '...',
        'page_count': len(pages),
        'file_hash': file_hash,
        'status': 'processing',
        'created_at': firestore.SERVER_TIMESTAMP,
    })
    try:
        for start in range(0, len(pages), BATCH_SIZE):
            batch = DB_CLIENT.batch()
            for number, text in enumerate(pages[start:start + BATCH_SIZE], start):
                page = reference.collection('pages').document(str(number))
                batch.set(page, {'page_number': number, 'text': text})
            batch.commit()
        _save_index(reference, [count_words(text) for text in pages])
        reference.update({'status': 'ready'})
    except Exception:
        DB_CLIENT.recursive_delete(reference)
        raise
    return reference.id


def delete(doc_id):
    """Delete a document with its pages, index and questions."""
    DB_CLIENT.recursive_delete(_document(doc_id))


def pages(doc_id):
    """The text of every page, in order."""
    found = _document(doc_id).collection('pages').order_by('page_number').stream()
    return [snapshot.to_dict().get('text', '') for snapshot in found]


def _save_index(reference, counts):
    packed = zlib.compress(json.dumps(counts).encode())
    if len(packed) < MAX_INDEX_BYTES:
        reference.collection('index').document('words').set({'counts': packed})


def closest_pages(doc_id, question):
    """The pages that fit a question best.

    Firestore charges for every document read. With the index a question costs about five reads
    instead of one for each page.
    """
    reference = _document(doc_id)
    index = reference.collection('index').document('words').get()
    if index.exists:
        counts = json.loads(zlib.decompress(index.to_dict()['counts']))
    else:
        # Uploaded before there was an index.
        counts = [count_words(text) for text in pages(doc_id)]
        _save_index(reference, counts)
    return [
        reference.collection('pages').document(str(number)).get().to_dict()
        for number in rank_pages(question, counts)
    ]


def questions(doc_id):
    found = _document(doc_id).collection('questions').order_by('asked_at').limit_to_last(50).get()
    past = [snapshot.to_dict() for snapshot in found]
    for item in past:
        del item['asked_at']
    return past


def save_question(doc_id, question, answer):
    _document(doc_id).collection('questions').document().set({
        'question': question, **answer, 'asked_at': firestore.SERVER_TIMESTAMP,
    })


def _today(who):
    day = datetime.now(timezone.utc).date().isoformat()
    return DB_CLIENT.collection('usage').document(who).collection('days').document(day)


def take_question(who, limit):
    """Count one more question for today. False once the limit is reached."""
    today = _today(who)
    # The increment happens in the database, so questions sent at the same moment all count.
    today.set({'questions': firestore.Increment(1)}, merge=True)
    if today.get().to_dict()['questions'] <= limit:
        return True
    give_back_question(who)
    return False


def give_back_question(who):
    _today(who).set({'questions': firestore.Increment(-1)}, merge=True)
