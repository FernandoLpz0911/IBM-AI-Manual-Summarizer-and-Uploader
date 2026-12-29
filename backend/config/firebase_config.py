import os

import firebase_admin
from firebase_admin import credentials, firestore

# Render mounts secret files here. Locally the key sits next to this file.
render_secret_path = "/etc/secrets/serviceAccountKey.json"
local_key_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'serviceAccountKey.json')
key_path = render_secret_path if os.path.exists(render_secret_path) else local_key_path

db = None

try:
    if not firebase_admin._apps:
        if os.path.exists(key_path):
            firebase_admin.initialize_app(credentials.Certificate(key_path))
        else:
            print(f"No serviceAccountKey.json at {key_path}, so sign-in and the database will not work.")

    if firebase_admin._apps:
        db = firestore.client()

except Exception as e:
    print(f"Could not start Firebase: {e}")
