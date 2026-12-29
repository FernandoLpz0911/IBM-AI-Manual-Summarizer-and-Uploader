from django.urls import path

from . import views

urlpatterns = [
    path('library/', views.get_user_library),
    path('doc-content/', views.get_document_content),
    path('upload/', views.upload_document),
    path('delete/', views.delete_document),
    path('chat/', views.chat_with_document),
    path('sample/', views.get_sample),
    path('sample/chat/', views.chat_with_sample),
]
