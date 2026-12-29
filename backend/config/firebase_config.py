import logging
from pathlib import Path

import firebase_admin
from firebase_admin import credentials, firestore

logger = logging.getLogger(__name__)

# Render mounts secret files here. Locally the key sits next to this file.
RENDER_KEY = Path('/etc/secrets/serviceAccountKey.json')
LOCAL_KEY = Path(__file__).parent / 'serviceAccountKey.json'

db = None
key = RENDER_KEY if RENDER_KEY.exists() else LOCAL_KEY
if key.exists():
    firebase_admin.initialize_app(credentials.Certificate(str(key)))
    db = firestore.client()
else:
    logger.warning('No serviceAccountKey.json at %s, so sign-in and the database will not work.', key)
