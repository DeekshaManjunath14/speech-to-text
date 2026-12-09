import os

os.environ["DATABASE_URL"] = "sqlite:///./test.db"
os.environ["PRELOAD_MODEL"] = "0"

import numpy as np
from fastapi.testclient import TestClient

from app.main import app
from app.stt import transcriber


def test_crud():
    with TestClient(app) as c:
        r = c.post("/api/transcriptions", json={"title": "t1", "text": "नमस्ते hello"})
        assert r.status_code == 201
        tid = r.json()["id"]
        assert c.get(f"/api/transcriptions/{tid}").json()["text"] == "नमस्ते hello"
        assert c.put(f"/api/transcriptions/{tid}", json={"text": "updated"}).json()["text"] == "updated"
        assert c.get("/api/transcriptions?q=updated").json()["total"] >= 1
        assert c.delete(f"/api/transcriptions/{tid}").status_code == 204
        assert c.get(f"/api/transcriptions/{tid}").status_code == 404


def test_websocket_flow(monkeypatch):
    monkeypatch.setattr(transcriber, "transcribe", lambda audio, lang: ("मैं office जा रहा हूँ", "hi"))
    with TestClient(app) as c:
        with c.websocket_connect("/ws/transcribe?language=hi") as ws:
            ws.send_bytes((np.random.randn(16000) * 3000).astype(np.int16).tobytes())
            ws.send_text('{"type":"stop"}')
            msgs = []
            while True:
                m = ws.receive_json()
                msgs.append(m)
                if m["type"] == "saved":
                    break
        assert any(m["type"] == "final" for m in msgs)
        saved_id = msgs[-1]["id"]
        assert c.get(f"/api/transcriptions/{saved_id}").json()["text"] == "मैं office जा रहा हूँ"
