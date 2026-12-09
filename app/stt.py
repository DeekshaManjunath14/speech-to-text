"""Self-hosted, open-source speech-to-text using faster-whisper (OpenAI Whisper weights, CTranslate2)."""
import os
import threading

import numpy as np

SAMPLE_RATE = 16000
MODEL_SIZE = os.getenv("WHISPER_MODEL", "small")  # tiny | base | small | medium | large-v3
DEVICE = os.getenv("WHISPER_DEVICE", "cpu")
COMPUTE_TYPE = os.getenv("WHISPER_COMPUTE", "int8")

# A mixed-script prompt nudges Whisper to keep code-switched English words as-is.
HINGLISH_PROMPT = "Namaste, मैं आज meeting में जा रहा हूँ, so please send the report. ठीक है, thank you."


class Transcriber:
    def __init__(self):
        self._model = None
        self._lock = threading.Lock()  # one decode at a time across all sockets

    def load(self):
        with self._lock:
            if self._model is None:
                from faster_whisper import WhisperModel  # lazy: keeps tests/imports light

                self._model = WhisperModel(MODEL_SIZE, device=DEVICE, compute_type=COMPUTE_TYPE)
        return self._model

    def transcribe(self, audio: np.ndarray, language: str | None = None):
        """audio: float32 mono @16kHz. Returns (text, detected_language)."""
        model = self.load()
        with self._lock:
            segments, info = model.transcribe(
                audio,
                language=language,
                task="transcribe",
                beam_size=1,
                vad_filter=True,
                vad_parameters={"min_silence_duration_ms": 300},
                condition_on_previous_text=False,
                initial_prompt=HINGLISH_PROMPT,
            )
            text = " ".join(s.text.strip() for s in segments).strip()
        return text, info.language


transcriber = Transcriber()
