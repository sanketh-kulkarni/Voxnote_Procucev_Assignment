# Voxnote: real-time Hindi, Kannada + English speech-to-text

A web app that transcribes speech in near real time, including sentences that mix Hindi, Kannada and English. Every transcript is saved to a database, and a history dashboard supports create, read, search, update and delete.

**Stack:** FastAPI, WebSocket streaming, Gemini API (audio transcription), SQLAlchemy, PostgreSQL (SQLite locally), vanilla JS

**Live demo:** https://voxnoteprocucevassignment.vercel.app/

## How it works
1. The browser captures mic audio, converts it to 16 kHz mono WAV, and sends a chunk every ~3 seconds over a WebSocket. Silent chunks are skipped.
2. The server sends each chunk to Gemini, which handles code-switching between languages, and streams the text back.
3. When you stop recording, the transcript is saved through the REST API .

## Features
- Live transcription of Hindi, Kannada, English and mixed speech
- Output in native scripts (Devanagari, Kannada, Latin) or all in Roman letters
- History dashboard with create, read, search, update, delete and copy
- Works on desktop and mobile browsers

## Run locally
1. Get a free API key at https://aistudio.google.com/apikey
2. Create a file named `.env` in the project folder:
   ```
   GEMINI_API_KEY=your_key_here
   GEMINI_MODEL=gemini-3.5-flash
   ```
3. Install and run:
   ```
   python -m venv venv
   venv\Scripts\activate        # Mac/Linux: source venv/bin/activate
   pip install -r requirements.txt
   uvicorn main:app --reload
   ```
4. Open http://127.0.0.1:8000 in Chrome and allow microphone access.

Locally the app uses SQLite (`voxnote.db`), so no database setup is needed.

## Deploy (Vercel)
1. Push the repo to GitHub and import it in Vercel.
2. Add the environment variables `GEMINI_API_KEY`, `GEMINI_MODEL` and `DATABASE_URL` (a hosted PostgreSQL URL, for example from Neon or Supabase).
3. Deploy.

## Environment variables
| Name | Purpose |
|---|---|
| `GEMINI_API_KEY` | Gemini API key used for transcription |
| `GEMINI_MODEL` | Gemini model name (default `gemini-3.5-flash`) |
| `DATABASE_URL` | PostgreSQL connection string (falls back to local SQLite if unset) |

## API
- `GET /api/transcriptions?q=` list and search
- `POST /api/transcriptions` create
- `GET /api/transcriptions/{id}` read
- `PUT /api/transcriptions/{id}` update
- `DELETE /api/transcriptions/{id}` delete
- `WS /ws/transcribe?mode=mixed|roman` live transcription

## Project structure
```
main.py            FastAPI app, database models, REST API, WebSocket
static/index.html  Frontend (recorder and history dashboard)
requirements.txt   Python dependencies
Dockerfile         Container build
.env.example       Example environment variables
```

## Notes
- Never commit your `.env` file. It is listed in `.gitignore`.
- Transcription arrives in about 3-second chunks, so it is near real time rather than word by word.
- Accuracy depends on audio quality and the Gemini model.
