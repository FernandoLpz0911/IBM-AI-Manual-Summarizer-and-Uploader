from django.urls import path
from . import views

urlpatterns = [
    path('library/', views.get_user_library, name='user_library'),
    path('doc-content/', views.get_document_content, name='get_doc_content'),
    path('upload/', views.upload_document, name='upload_document'),
    path('delete/', views.delete_document, name='delete_document'),
    path('chat/', views.chat_with_document, name='chat_with_document'),
]
