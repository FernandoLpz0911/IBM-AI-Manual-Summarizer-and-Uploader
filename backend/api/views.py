import json
import logging
import re
from pypdf import PdfReader
from pypdf.errors import PyPdfError
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from firebase_admin import firestore

from config.firebase_config import db as DB_CLIENT
from .auth import firebase_auth_required
from .search import best_pages
from .watsonx import ask_watsonx

logger = logging.getLogger(__name__)

def clean_text(text):
    """Tidy the spacing in text pulled out of a PDF."""
    if not text: return ""
    
    # Join spaced-out letters: "N o t i c e" becomes "Notice". Three or more in a row, so that
    # "option B a day" stays as it is, and before the double spaces between words are gone.
    text = re.sub(r'\b[a-zA-Z](?: [a-zA-Z]\b){2,}', lambda found: found[0].replace(' ', ''), text)
    
    return re.sub(r'\s+', ' ', text).strip()

def owns_document(doc_id, user_id):
    snapshot = DB_CLIENT.collection('documents').document(doc_id).get()
    return snapshot.exists and snapshot.to_dict().get('user_id') == user_id


@csrf_exempt
@firebase_auth_required
def upload_document(request):
    """Store a PDF, one Firestore document per page."""
    if request.method != 'POST':
        return JsonResponse({'error': 'Method not allowed'}, status=405)

    try:
        if 'file' not in request.FILES:
            return JsonResponse({'error': 'No file provided'}, status=400)
        
        uploaded_file = request.FILES['file']
        user_id = request.user_id

        try:
            reader = PdfReader(uploaded_file)
            all_pages_text = [clean_text(page.extract_text()) for page in reader.pages]
        except PyPdfError:
            return JsonResponse({'error': 'This file is not a readable PDF, or it needs a password'}, status=400)
        if not any(all_pages_text):
            return JsonResponse({'error': 'This PDF has no text to read. It may be a scan.'}, status=400)
        
        doc_ref = DB_CLIENT.collection('documents').document()
        batch = DB_CLIENT.batch()
        
        for i, cleaned_text in enumerate(all_pages_text):
            page_ref = doc_ref.collection('pages').document(str(i))
            
            batch.set(page_ref, {
                'page_number': i,
                'text': cleaned_text
            })
            
            # Firestore allows 500 writes per batch.
            if (i + 1) % 450 == 0:
                batch.commit()
                batch = DB_CLIENT.batch()
        
        batch.commit()

        doc_ref.set({
            'user_id': user_id,
            'title': uploaded_file.name,
            'summary': next(filter(None, all_pages_text))[:300] + "...",
            'page_count': len(all_pages_text),
            'created_at': firestore.SERVER_TIMESTAMP
        })
        
        return JsonResponse({
            'message': 'Upload successful', 
            'id': doc_ref.id, 
            'title': uploaded_file.name,
            'content': all_pages_text
        })

    except Exception:
        logger.exception("Upload failed")
        return JsonResponse({'error': 'Could not save this document'}, status=500)


@firebase_auth_required 
def get_user_library(request):
    """List the user's documents without their text."""
    user_id = request.user_id 

    if DB_CLIENT is None:
        return JsonResponse({'error': 'DB not connected'}, status=500)

    docs_stream = DB_CLIENT.collection('documents').where('user_id', '==', user_id).stream() 

    library_data = []
    for doc in docs_stream:
        doc_data = doc.to_dict()
        library_data.append({
            'id': doc.id,              
            'title': doc_data.get('title', 'Untitled'), 
            'summary': doc_data.get('summary', 'No Summary'),
            'uploadDate': str(doc_data.get('created_at', '')), 
            'page_count': doc_data.get('page_count', 0),
            'content': []  # loaded when the document is opened
        })

    return JsonResponse({'documents': library_data})


@csrf_exempt
@firebase_auth_required
def get_document_content(request):
    """Return the text of one document, page by page."""
    if request.method != 'POST':
        return JsonResponse({'error': 'Method not allowed'}, status=405)
        
    try:
        data = json.loads(request.body)
        doc_id = data.get('doc_id')
        
        if not doc_id:
            return JsonResponse({'error': 'Missing doc_id'}, status=400)

        if not owns_document(doc_id, request.user_id):
            return JsonResponse({'error': 'Document not found'}, status=404)
            
        pages_ref = DB_CLIENT.collection('documents').document(doc_id).collection('pages')
        pages_stream = pages_ref.order_by('page_number').stream()
        
        full_content = []
        for page in pages_stream:
            page_data = page.to_dict()
            full_content.append(page_data.get('text', ''))
            
        return JsonResponse({'content': full_content})

    except Exception:
        logger.exception("Reading a document failed")
        return JsonResponse({'error': 'Could not open this document'}, status=500)


@csrf_exempt
@firebase_auth_required
def chat_with_document(request):
    """Answer a question using the three pages that fit it best."""
    if request.method != 'POST': 
        return JsonResponse({'error': 'Method not allowed'}, status=405)

    try:
        data = json.loads(request.body)
        question = data.get('question', '')
        doc_id = data.get('doc_id')

        if not question or not doc_id:
            return JsonResponse({'error': 'Missing question or doc_id'}, status=400)

        if not owns_document(doc_id, request.user_id):
            return JsonResponse({'error': 'Document not found'}, status=404)

        pages_ref = DB_CLIENT.collection('documents').document(doc_id).collection('pages')
        pages_stream = pages_ref.stream()

        pages = [page.to_dict() for page in pages_stream]
        # With no match, fall back to the first page.
        top_pages = best_pages(question, pages) or [p for p in pages if p['page_number'] == 0]

        rag_context = ""
        for page in top_pages:
            rag_context += f"[{page['page_number']}] {page['text']}\n\n"

        ai_response = ask_watsonx(rag_context, question)
        
        # Only point to a page the model was given.
        if ai_response['reference_index'] not in [page['page_number'] for page in top_pages]:
            ai_response['reference_index'] = None
        
        return JsonResponse(ai_response)

    except Exception:
        logger.exception("Chat failed")
        return JsonResponse({'error': 'Could not answer this question'}, status=500)
