"""Local speech-to-text with faster-whisper."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Callable

import numpy as np

from ..config import Config
from ..logging_setup import get_logger
from ..network import effective_mode
from ..paths import DATA_DIR

log = get_logger("snugger.voice.stt")
MODEL_DIR = DATA_DIR / "models" / "whisper"


class Transcriber:
    def __init__(
        self,
        config: Config,
        model_name: str | None = None,
        on_status: Callable[[str], None] | None = None,
    ) -> None:
        self.config = config
        self.model_name = model_name or str(config.get("stt_model", "base.en"))
        self.on_status = on_status
        self._model = None
        self._lock = threading.Lock()
        self._infer_lock = threading.Lock()
        self._load_error = ""

    def _load(self):
        with self._lock:
            if self._model is not None:
                return self._model
            if self._load_error:
                raise RuntimeError(self._load_error)
            try:
                from faster_whisper import WhisperModel

                MODEL_DIR.mkdir(parents=True, exist_ok=True)
                if self.on_status:
                    self.on_status(f"Loading speech model {self.model_name}")
                self._model = WhisperModel(
                    self.model_name,
                    device="cpu",
                    compute_type="int8",
                    download_root=str(MODEL_DIR),
                    cpu_threads=4,
                    local_files_only=effective_mode(self.config) == "offline",
                )
                return self._model
            except Exception as exc:
                self._load_error = str(exc)
                log.exception("Could not load whisper model")
                if effective_mode(self.config) == "offline":
                    raise RuntimeError(
                        "That speech model is not downloaded. Download it once "
                        "in Cloud or Private mode, then offline listening works."
                    ) from exc
                raise

    def preload(self) -> tuple[bool, str]:
        try:
            self._load()
            return True, f"Speech model {self.model_name} ready."
        except Exception as exc:
            return False, f"Speech model failed: {exc}"

    def transcribe(
        self,
        audio: np.ndarray,
        *,
        hotwords: str | None = None,
        initial_prompt: str | None = None,
        vad_filter: bool = False,
    ) -> str:
        if audio is None or audio.size == 0:
            return ""
        model = self._load()
        with self._infer_lock:
            segments, _info = model.transcribe(
                np.asarray(audio, dtype=np.float32),
                language="en",
                beam_size=1,
                best_of=1,
                temperature=0.0,
                condition_on_previous_text=False,
                without_timestamps=True,
                vad_filter=vad_filter,
                hotwords=hotwords,
                initial_prompt=initial_prompt,
            )
            parts = [segment.text.strip() for segment in segments if segment.text.strip()]
        return " ".join(parts).strip()
