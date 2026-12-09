"""Voxnote - real-time multilingual (Hindi + Kannada + English) speech-to-text with CRUD history."""
import base64
import os
from datetime import datetime
from typing import Optional

import httpx
from fastapi import Depends, FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import Column, DateTime, Integer, String, Text, create_engine
from sqlalchemy.orm import Session, declarative_base, sessionmaker

# ---------- Database (PostgreSQL in prod, SQLite fallback locally) ----------
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./voxnote.db")
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql+psycopg2://", 1)
elif DATABASE_URL.startswith("postgresql://"):
    DATABASE_URL = DATABASE_URL.replace("postgresql://", "postgresql+psycopg2://", 1)

engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True,
    connect_args={"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {},
)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
Base = declarative_base()


class Transcription(Base):
    __tablename__ = "transcriptions"
    id = Column(Integer, primary_key=True, index=True)
    title = Column(String(200), nullable=False, default="Untitled")
    text = Column(Text, nullable=False, default="")
    language = Column(String(50), nullable=False, default="Hindi + Kannada + English")
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


Base.metadata.create_all(engine)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


class TranscriptionIn(BaseModel):
    title: Optional[str] = Field("Untitled", max_length=200)
    text: str = Field(..., min_length=1)
    language: Optional[str] = "Hindi + Kannada + English"

def to_dict(t: Transcription):
    return {
        "id": t.id,
        "title": t.title,
        "text": t.text,
        "language": t.language,
        "created_at": t.created_at.isoformat() + "Z",
        "updated_at": t.updated_at.isoformat() + "Z",
    }


app = FastAPI(title="Voxnote")

# ---------- CRUD ----------
@app.get("/api/transcriptions")
def list_items(q: str = "", db: Session = Depends(get_db)):
    query = db.query(Transcription)
    if q:
        like = f"%{q}%"
        query = query.filter(Transcription.text.ilike(like) | Transcription.title.ilike(like))
    return [to_dict(t) for t in query.order_by(Transcription.created_at.desc()).all()]


@app.post("/api/transcriptions", status_code=201)
def create_item(body: TranscriptionIn, db: Session = Depends(get_db)):
    t = Transcription(title=body.title or "Untitled", text=body.text, language=body.language)
    db.add(t)
    db.commit()
    db.refresh(t)
    return to_dict(t)


@app.get("/api/transcriptions/{item_id}")
def get_item(item_id: int, db: Session = Depends(get_db)):
    t = db.get(Transcription, item_id)
    if not t:
        raise HTTPException(404, "Not found")
    return to_dict(t)


@app.put("/api/transcriptions/{item_id}")
def update_item(item_id: int, body: TranscriptionIn, db: Session = Depends(get_db)):
    t = db.get(Transcription, item_id)
    if not t:
        raise HTTPException(404, "Not found")
    t.title, t.text, t.language = body.title or "Untitled", body.text, body.language
    t.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(t)
    return to_dict(t)


@app.delete("/api/transcriptions/{item_id}", status_code=204)
def delete_item(item_id: int, db: Session = Depends(get_db)):
    t = db.get(Transcription, item_id)
    if not t:
        raise HTTPException(404, "Not found")
    db.delete(t)
    db.commit()


# ---------- Real-time transcription over WebSocket ----------
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash")
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

PROMPTS = {
    "mixed": (
        "Transcribe this audio exactly as spoken. The speaker may use Hindi, Kannada and English, "
        "and may mix them in the same sentence. Write Hindi words in Devanagari, Kannada words in "
        "Kannada script, and English words in Latin script. "
    ),
    "roman": (
        "Transcribe this audio exactly as spoken. The speaker may use Hindi, Kannada and English, "
        "and may mix them. Write everything in Latin/Roman script, e.g. 'naale meeting ide at 5 pm'. "
    ),
}
SUFFIX = "Output only the transcript, no commentary. If there is no clear speech, output exactly: <silence>"


async def transcribe_chunk(client: httpx.AsyncClient, wav: bytes, mode: str) -> str:
    payload = {
        "contents": [{
            "parts": [
                {"text": PROMPTS.get(mode, PROMPTS["mixed"]) + SUFFIX},
                {"inline_data": {"mime_type": "audio/wav", "data": base64.b64encode(wav).decode()}},
            ]
        }],
    }
    r = await client.post(
        GEMINI_URL.format(model=GEMINI_MODEL),
        params={"key": GEMINI_API_KEY},
        json=payload,
        timeout=40,
    )
    r.raise_for_status()
    parts = r.json()["candidates"][0]["content"]["parts"]
    text = "".join(p.get("text", "") for p in parts).strip()
    return "" if "<silence>" in text else text


@app.websocket("/ws/transcribe")
async def ws_transcribe(ws: WebSocket, mode: str = "mixed"):
    await ws.accept()
    if not GEMINI_API_KEY:
        await ws.send_json({"error": "GEMINI_API_KEY is not set on the server."})
        await ws.close()
        return
    async with httpx.AsyncClient() as client:
        try:
            while True:
                wav = await ws.receive_bytes()  # one WAV chunk (16 kHz mono) every ~3 s
                try:
                    text = await transcribe_chunk(client, wav, mode)
                    await ws.send_json({"text": text})
                except Exception as e:  # keep the session alive on API errors
                    status = getattr(getattr(e, "response", None), "status_code", "")
                    await ws.send_json({"error": f"Transcription failed (HTTP {status}). Check the model name or API key."})
        except WebSocketDisconnect:
            pass


@app.get("/health")
def health():
    return {"ok": True}


app.mount("/static", StaticFiles(directory="static"), name="static")


@app.get("/")
def index():
    return FileResponse("static/index.html")
