# DocuMind AI

Upload a PDF manual and ask questions about it. Each answer comes from IBM watsonx and shows the sentence and page it came from. I built it with Esteban Garcia Taquez and Andres Popoca.

Live demo: https://ibm-ai-manual-summarizer-and-upload.vercel.app

![DocuMind AI sign-in screen](docs/screenshot.png)

## How it works

You sign in with an email and password through Firebase. When you upload a PDF, the Django backend pulls out the text with pypdf and saves it to Firestore one page at a time.

When you ask a question, the backend finds the three pages that fit it best and sends them to the Granite 3 8B Instruct model. It uses BM25, a standard search formula where rare words count more than common ones.

The model has to return the sentence its answer comes from. The backend looks for that sentence on those pages, word for word. If it is not there, you see "I could not find that in this manual" and links to the closest pages instead of a guess. You can click an answer to go to its page, where the sentence is marked.

Files can be up to 20 MB and 500 pages. Scans without text do not work yet.

The frontend is React and TypeScript, built with Vite and Tailwind. It runs on Vercel and the backend runs on Render.

## Running locally

1. Create `backend/.env` with your watsonx credentials:

   ```
   WATSONX_APIKEY=...
   PROJECT_ID=...
   ```

2. Save a Firebase service-account key as `backend/config/serviceAccountKey.json`.
3. Start both services:

   ```bash
   docker compose up
   ```

   The frontend runs on http://localhost:5173 and the backend on http://localhost:8000. Set `VITE_API_URL` if the backend runs elsewhere.

Set `DJANGO_SECRET_KEY` where the backend is hosted. Leave `DJANGO_DEBUG` unset there. Docker Compose turns it on for local work.

## Checks

```bash
cd backend && python manage.py test api
cd frontend && npm run lint && npm run build
```
