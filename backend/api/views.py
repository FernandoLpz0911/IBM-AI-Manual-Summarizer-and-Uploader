import hashlib
import json
import logging
import os
from functools import wraps
from pathlib import Path

from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from . import documents
from .auth import firebase_auth_required
from .pdf import UnreadablePdf, read_pages
from .search import best_sentence, count_words, find_quote, rank_pages
from .watsonx import UNAVAILABLE, WatsonxError, ask_watsonx, is_live

logger = logging.getLogger(__name__)

MAX_FILE_MB = 20
MAX_QUESTION = 1000
QUESTIONS_A_DAY = 50
NOT_IN_MANUAL = 'I could not find that in this manual.'

# The sample manual needs no account, so everyone shares one limit for it.
SAMPLE = json.loads((Path(__file__).parent / 'sample_manual.json').read_text())
SAMPLE_COUNTS = [count_words(text) for text in SAMPLE['pages']]
SAMPLE_QUESTIONS_A_DAY = int(os.getenv('SAMPLE_QUESTIONS_A_DAY', '50'))


def problem(message, status=400):
    return JsonResponse({'error': message}, status=status)


def says_sorry(message):
    """Log an unexpected error and answer with a plain message instead of its details."""
    def decorate(view):
        @wraps(view)
        def wrapped(request, *args, **kwargs):
            try:
                return view(request, *args, **kwargs)
            except Exception:
                logger.exception('%s failed', view.__name__)
                return problem(message, 500)
        return wrapped
    return decorate


def with_document(view):
    """Read the JSON body and check that the document belongs to the user."""
    @wraps(view)
    def wrapped(request):
        body = read_json(request)
        doc_id = body.get('doc_id')
        if not isinstance(doc_id, str) or not doc_id or '/' in doc_id:
            return problem('Missing doc_id')
        if documents.find(doc_id, request.user_id) is None:
            return problem('Document not found', 404)
        return view(request, body, doc_id)
    return wrapped


def read_json(request):
    try:
        body = json.loads(request.body)
    except ValueError:
        return {}
    return body if isinstance(body, dict) else {}


def answer(question, pages):
    """Answer from these pages, or say that the manual does not."""
    not_found = {
        'answer': NOT_IN_MANUAL,
        'reference_index': None,
        'quote': None,
        'closest_pages': [page['page_number'] for page in pages],
    }
    if not pages:
        return not_found

    if is_live():
        context = ''.join(f"[{page['page_number']}] {page['text']}\n\n" for page in pages)
        text, quote = ask_watsonx(context, question)
    else:
        # No watsonx credentials, so answer from the manual on the server: the best-matching
        # sentence stands in for both the answer and its quote.
        text = quote = best_sentence(pages, question)
    # The model can make things up, so an answer only counts if the sentence it quotes is really
    # on one of the pages.
    page_number, quote = find_quote(quote, pages)
    if not text or page_number is None:
        return not_found
    return {'answer': str(text), 'reference_index': page_number, 'quote': quote, 'closest_pages': []}


def reply_to(question, who, limit, limit_message, find_pages):
    """Check the question and the daily limit, then answer. Returns the answer or an error."""
    if not isinstance(question, str) or not question.strip():
        return None, problem('Please type a question')
    if len(question) > MAX_QUESTION:
        return None, problem('Please ask a shorter question')
    if not documents.take_question(who, limit):
        return None, problem(limit_message, 429)
    try:
        return answer(question, find_pages(question)), None
    except Exception as error:
        documents.give_back_question(who)
        if isinstance(error, WatsonxError):
            return None, problem(UNAVAILABLE, 503)
        raise


@csrf_exempt
@require_POST
@firebase_auth_required
@says_sorry('Could not save this document')
def upload_document(request):
    file = request.FILES.get('file')
    if file is None:
        return problem('No file provided')
    if file.size > MAX_FILE_MB * 1024 * 1024:
        return problem(f'This file is larger than {MAX_FILE_MB} MB')
    file_hash = hashlib.sha256(file.read()).hexdigest()
    file.seek(0)
    try:
        doc_id = documents.save(request.user_id, file.name, read_pages(file), file_hash)
    except UnreadablePdf as error:
        return problem(str(error))
    except documents.AlreadyUploaded as error:
        return problem(f'You already have this file, as "{error}"', 409)
    return JsonResponse({'id': doc_id, 'title': file.name})


@require_GET
@firebase_auth_required
@says_sorry('Could not load your library')
def get_user_library(request):
    return JsonResponse({'documents': documents.library(request.user_id)})


@csrf_exempt
@require_POST
@firebase_auth_required
@says_sorry('Could not open this document')
@with_document
def get_document_content(request, body, doc_id):
    return JsonResponse({'content': documents.pages(doc_id), 'questions': documents.questions(doc_id)})


@csrf_exempt
@require_POST
@firebase_auth_required
@says_sorry('Could not answer this question')
@with_document
def chat_with_document(request, body, doc_id):
    question = body.get('question')
    result, error = reply_to(
        question, request.user_id, QUESTIONS_A_DAY,
        f'You have asked {QUESTIONS_A_DAY} questions today. Please come back tomorrow.',
        lambda text: documents.closest_pages(doc_id, text),
    )
    if error:
        return error
    try:
        documents.save_question(doc_id, question, result)
    except Exception:
        logger.exception('Could not save a question')  # the visitor still gets the answer
    return JsonResponse(result)


@csrf_exempt
@require_POST
@firebase_auth_required
@says_sorry('Could not delete this document')
@with_document
def delete_document(request, body, doc_id):
    documents.delete(doc_id)
    return JsonResponse({'message': 'Deleted'})


@require_GET
def get_sample(request):
    return JsonResponse({
        'title': SAMPLE['title'], 'content': SAMPLE['pages'], 'suggestions': SAMPLE['suggestions'],
    })


@csrf_exempt
@require_POST
@says_sorry('Could not answer this question')
def chat_with_sample(request):
    result, error = reply_to(
        read_json(request).get('question'), 'sample', SAMPLE_QUESTIONS_A_DAY,
        'The sample manual has had a lot of questions today. Sign up to ask about your own manual.',
        lambda text: [
            {'page_number': number, 'text': SAMPLE['pages'][number]}
            for number in rank_pages(text, SAMPLE_COUNTS)
        ],
    )
    return error or JsonResponse(result)
