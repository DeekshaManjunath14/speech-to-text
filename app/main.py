import asyncio
import json
import os
import threading
from contextlib import asynccontextmanager
from pathlib import Path

import numpy as np
from fastapi import Depends, FastAPI, HTTPException, Query, WebSocket
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from .db import Base, SessionLocal, engine, get_db
from .models import Transcription
from .schemas import TranscriptionCreate, TranscriptionOut, TranscriptionPage, TranscriptionUpdate
from .stt import SAMPLE_RATE, transcriber

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
DECODE_INTERVAL = 1.0      # seconds between partial decodes
SILENCE_RMS = 0.01         # tail energy below this == pause in speech
SILENCE_TAIL_SEC = 0.8     # pause length that commits an utterance
MAX_UTTERANCE_SEC = 20     # force-commit very long utterances


@asynccontextmanager
async def lifespan(_: FastAPI):
    Base.metadata.create_all(engine)
    if os.getenv("PRELOAD_MODEL", "1") == "1":
        threading.Thread(target=transcriber.load, daemon=True).start()
    yield


app = FastAPI(title="Speech to Text", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/")
def index():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/healthz")
def healthz():
    return {"status": "ok"}


# ------------------------------------------------------------------ CRUD
@app.get("/api/transcriptions", response_model=TranscriptionPage)
def list_transcriptions(
    q: str = "",
    skip: int = Query(0, ge=0),
    limit: int = Query(10, ge=1, le=100),
    db: Session = Depends(get_db),
):
    stmt = select(Transcription)
    if q:
        like = f"%{q}%"
        stmt = stmt.where(or_(Transcription.title.ilike(like), Transcription.text.ilike(like)))
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    items = db.scalars(stmt.order_by(Transcription.created_at.desc()).offset(skip).limit(limit)).all()
    return {"items": items, "total": total}


@app.post("/api/transcriptions", response_model=TranscriptionOut, status_code=201)
def create_transcription(body: TranscriptionCreate, db: Session = Depends(get_db)):
    row = Transcription(**body.model_dump())
    db.add(row)
    db.commit()
    return row


@app.get("/api/transcriptions/{tid}", response_model=TranscriptionOut)
def get_transcription(tid: int, db: Session = Depends(get_db)):
    row = db.get(Transcription, tid)
    if not row:
        raise HTTPException(404, "Transcription not found")
    return row


@app.put("/api/transcriptions/{tid}", response_model=TranscriptionOut)
def update_transcription(tid: int, body: TranscriptionUpdate, db: Session = Depends(get_db)):
    row = db.get(Transcription, tid)
    if not row:
        raise HTTPException(404, "Transcription not found")
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(row, k, v)
    db.commit()
    return row


@app.delete("/api/transcriptions/{tid}", status_code=204)
def delete_transcription(tid: int, db: Session = Depends(get_db)):
    row = db.get(Transcription, tid)
    if not row:
        raise HTTPException(404, "Transcription not found")
    db.delete(row)
    db.commit()


# ------------------------------------------------------- real-time socket
@app.websocket("/ws/transcribe")
async def ws_transcribe(ws: WebSocket, language: str = "auto"):
    """Client streams 16 kHz mono Int16 PCM frames (binary) and finally {"type":"stop"} (text).
    Server replies: {"type":"partial"|"final","text":...} and finally {"type":"saved","id":...}."""
    await ws.accept()
    lang = None if language == "auto" else language
    buf = np.zeros(0, dtype=np.float32)
    committed: list[str] = []
    total_samples = 0
    detected = lang or "auto"
    stop = asyncio.Event()

    async def send(payload: dict):
        try:
            await ws.send_json(payload)
        except Exception:
            pass

    async def receiver():
        nonlocal buf, total_samples
        try:
            while True:
                msg = await ws.receive()
                if msg["type"] == "websocket.disconnect":
                    break
                if msg.get("bytes"):
                    pcm = np.frombuffer(msg["bytes"], dtype=np.int16).astype(np.float32) / 32768.0
                    buf = np.concatenate([buf, pcm])
                    total_samples += len(pcm)
                elif msg.get("text") and json.loads(msg["text"]).get("type") == "stop":
                    break
        except Exception:
            pass
        finally:
            stop.set()

    async def decoder():
        nonlocal buf, detected
        while True:
            try:
                await asyncio.wait_for(stop.wait(), timeout=DECODE_INTERVAL)
            except asyncio.TimeoutError:
                pass
            snap = buf.copy()
            finishing = stop.is_set()
            if len(snap) < SAMPLE_RATE * 0.4:
                if finishing:
                    break
                continue
            text, det = await asyncio.to_thread(transcriber.transcribe, snap, lang)
            tail = snap[-int(SAMPLE_RATE * SILENCE_TAIL_SEC):]
            silent = float(np.sqrt(np.mean(tail ** 2))) < SILENCE_RMS
            too_long = len(snap) > SAMPLE_RATE * MAX_UTTERANCE_SEC
            if finishing or silent or too_long:
                buf = buf[len(snap):]          # keep audio that arrived during decoding
                if text:
                    committed.append(text)
                    detected = det or detected
                    await send({"type": "final", "text": text})
            elif text:
                await send({"type": "partial", "text": text})
            if finishing:
                break

    await asyncio.gather(receiver(), decoder())

    saved_id = None
    full_text = " ".join(committed).strip()
    if full_text:
        with SessionLocal() as db:
            row = Transcription(
                title="Live recording",
                text=full_text,
                language=detected,
                duration_sec=round(total_samples / SAMPLE_RATE, 1),
            )
            db.add(row)
            db.commit()
            saved_id = row.id
    await send({"type": "saved", "id": saved_id})
    try:
        await ws.close()
    except Exception:
        pass
