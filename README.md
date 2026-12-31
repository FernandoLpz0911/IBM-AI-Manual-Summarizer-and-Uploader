# DocuMind AI

Upload a PDF manual and ask questions about it. Every answer shows the exact sentence and page it came from. I built it with Esteban Garcia Taquez and Andres Popoca.

The live IBM watsonx model is not connected right now, so the app answers from the manual itself: it returns the sentence on the page that best matches your question. When watsonx credentials are set it uses the Granite 3 8B Instruct model instead. Either way the answer is a real sentence from the manual, never a made-up one.

Live demo: https://ibm-ai-manual-summarizer-and-upload.vercel.app (running without the IBM model, as above)

![The sample manual on the left, and questions to try on the right](docs/screenshot.png)

## How it works

The first screen has a sample manual you can ask about without an account. To use your own manuals, sign in with an email and password through Firebase. The Django backend pulls the text out of your PDF with pypdf and saves it to Firestore one page at a time.

When you ask a question, the backend finds the three pages that fit it best with BM25, a standard search formula where rare words count more than common ones. The word counts of all pages are saved together, so a question reads about five Firestore documents instead of one for every page.

With watsonx connected, those pages go to the Granite 3 8B Instruct model, which has to return the sentence its answer comes from. Without watsonx, the backend picks the sentence on those pages that shares the most words with your question. In both cases the backend checks that the sentence is really on the page, word for word. If it is not, you see "I could not find that in this manual" and links to the closest pages instead of a guess. You can click an answer to go to its page, where the sentence is marked.

Your past questions are kept with each manual, and deleting a manual deletes them too.

Files can be up to 20 MB and 500 pages, and each person can ask 50 questions a day. Scans without text do not work yet.

I have not measured how often the answers are right.

The frontend is React and TypeScript, built with Vite and Tailwind. It runs on Vercel and the backend runs on Render.

## Running locally

1. Optional: to use the live model, create `backend/.env` with your watsonx credentials. Without this the app answers from the manual on the server, which is enough for the sample manual.

   ```
   WATSONX_APIKEY=...
   PROJECT_ID=...
   ```

2. Save a Firebase service-account key as `backend/config/serviceAccountKey.json`. This is only needed for sign-in and your own uploads; the sample manual works without it.
3. Start both services:

   ```bash
   docker compose up
   ```

   The frontend runs on http://localhost:5173 and the backend on http://localhost:8000. Set `VITE_API_URL` if the backend runs elsewhere.

Other settings for the backend, all optional:

- `FRONTEND_URLS`: the websites that may call the API, separated by commas. The default is the live demo and localhost.
- `SAMPLE_QUESTIONS_A_DAY`: how many questions all visitors together can ask the sample manual. The default is 50.
- `WATSONX_MODEL`: another watsonx model, for when IBM retires this one.

## Checks

```bash
cd backend && python manage.py test api
cd frontend && npm run lint && npm test && npm run build
```
