# Speech to Text – real-time multilingual transcription

Speak Hindi, English or a mix of both; words appear live and the finished transcript is saved to PostgreSQL. A dashboard lists, searches, edits, creates and deletes transcriptions.

**Stack:** FastAPI · SQLAlchemy 2 · PostgreSQL · [faster-whisper](https://github.com/SYSTRAN/faster-whisper) (open-source Whisper, self-hosted, no external API) · vanilla JS + AudioWorklet.

## How it works
1. Browser captures the mic, an `AudioWorklet` downsamples to 16 kHz mono PCM and streams it over a WebSocket (`/ws/transcribe`).
2. Server keeps a rolling buffer and re-decodes it every ~1 s, sending `partial` text. When the speaker pauses (or an utterance passes 20 s) the text is committed as `final`.
3. On **Stop**, the full transcript is stored in the `transcriptions` table and the dashboard refreshes.

## Run locally
```bash
docker compose up --build          # http://localhost:8000  (first start downloads the model)
# or without Docker (SQLite fallback):
pip install -r requirements.txt && uvicorn app.main:app --reload
```
Tests: `pytest`

## REST API
| Method | Path | Purpose |
|---|---|---|
| GET | `/api/transcriptions?q=&skip=&limit=` | list / search (paginated) |
| POST | `/api/transcriptions` | create |
| GET/PUT/DELETE | `/api/transcriptions/{id}` | read / update / delete |
| WS | `/ws/transcribe?language=hi\|en\|auto` | live transcription |

## Configuration
`DATABASE_URL`, `WHISPER_MODEL` (`tiny`/`base`/`small`/`medium`/`large-v3`), `WHISPER_DEVICE`, `WHISPER_COMPUTE`.

## Notes & limitations
- Whisper handles one primary language per decode window. For Hindi–English code-switching, "Hindi + English" mode with the built-in mixed-script prompt works best; larger models (`medium`, `large-v3`) improve accuracy noticeably. English words may occasionally appear in Devanagari.
- "Real time" = ~1–2 s latency using chunked re-decoding (not true token streaming). A GPU lowers latency.
- Browsers only allow the microphone on **HTTPS** or `localhost`, so the deployed app must be served over TLS.
- Possible next steps: auth, per-user history, audio storage, Alembic migrations, diarization.
