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
from .watsonx import ask_watsonx

logger = logging.getLogger(__name__)

def clean_text(text):
    """Tidy the spacing in text pulled out of a PDF."""
    if not text: return ""
    
    text = re.sub(r'\s+', ' ', text)
    
    # Join spaced-out letters: "N o t i c e" becomes "Notice".
    text = re.sub(r'(?<=\b[a-zA-Z]) (?=[a-zA-Z]\b)', '', text)
    
    return text.strip()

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
        except PyPdfError:
            return JsonResponse({'error': 'This file is not a readable PDF'}, status=400)
        
        doc_ref = DB_CLIENT.collection('documents').document()
        batch = DB_CLIENT.batch()
        all_pages_text = []
        
        for i, page in enumerate(reader.pages):
            raw_text = page.extract_text() or ""
            cleaned_text = clean_text(raw_text)
            all_pages_text.append(cleaned_text)
            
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
            'summary': all_pages_text[0][:300] + "..." if all_pages_text else "No content found.",
            'page_count': len(reader.pages),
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
    """Answer a question using the three pages that share the most words with it."""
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

        query_words = set(question.lower().split())
        scored_pages = []

        for page in pages_stream:
            page_data = page.to_dict()
            text = page_data.get('text', '').lower()
            page_num = page_data.get('page_number', 0)
            
            score = 0
            for word in query_words:
                score += text.count(word)
            
            if score > 0:
                scored_pages.append({
                    'text': page_data.get('text', ''), 
                    'score': score, 
                    'index': page_num
                })

        top_pages = sorted(scored_pages, key=lambda x: x['score'], reverse=True)[:3]
        
        # Nothing matched, so fall back to the first page.
        if not top_pages:
            first_page = pages_ref.document('0').get()
            if first_page.exists:
                top_pages = [{'text': first_page.to_dict().get('text', ''), 'index': 0}]

        rag_context = ""
        for p in top_pages:
            rag_context += f"--- Page {p['index']} ---\n{p['text']}\n\n"

        ai_response = ask_watsonx(rag_context, question)
        
        return JsonResponse(ai_response)

    except Exception:
        logger.exception("Chat failed")
        return JsonResponse({'error': 'Could not answer this question'}, status=500)
