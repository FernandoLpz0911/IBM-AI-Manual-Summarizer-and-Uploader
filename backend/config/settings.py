"""Django settings. Firebase handles accounts and data, so Django's own database, admin and
sessions are not used."""

import os
from pathlib import Path

from django.core.management.utils import get_random_secret_key
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / '.env')
load_dotenv(BASE_DIR.parent / '.env')

DEBUG = os.getenv('DJANGO_DEBUG') == '1'

# Nothing is signed with it, so a fresh key on each start is fine.
SECRET_KEY = os.getenv('DJANGO_SECRET_KEY') or get_random_secret_key()

# No page or link is built from the host name, so any name is safe.
ALLOWED_HOSTS = ['*']

INSTALLED_APPS = ['corsheaders']

MIDDLEWARE = [
    'corsheaders.middleware.CorsMiddleware',
    'django.middleware.security.SecurityMiddleware',
    'django.middleware.common.CommonMiddleware',
]

ROOT_URLCONF = 'config.urls'
WSGI_APPLICATION = 'config.wsgi.application'
DATABASES = {}
USE_TZ = True

# Websites that may call the API from a browser.
CORS_ALLOWED_ORIGINS = os.getenv(
    'FRONTEND_URLS',
    'https://ibm-ai-manual-summarizer-and-upload.vercel.app,http://localhost:5173',
).split(',')
