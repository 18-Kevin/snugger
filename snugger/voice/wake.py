"""Microphone loop: wake phrase, push-to-talk and command capture.

The wake phrase is checked locally with a tiny Whisper model. Audio is never
uploaded. When the wake word is off, the microphone is only opened for a
manual listen request.
"""

from __future__ import annotations

import difflib
import re
import threading
import time
from collections import deque
from typing import Callable

import numpy as np
import sounddevice as sd

from ..config import Config
from ..logging_setup import get_logger
from .audio import prepare_audio, resolve_device, rms, sensitivity_factor
from .stt import Transcriber
from .tts import Speaker

log = get_logger("snugger.voice")

HEY_WORDS = {"hey", "hi", "hello", "ok", "okay", "yo"}
TARGET = "snugger"


def _normalize(text: str) -> str:
    text = text.lower()
    text = re.sub(r"[^a-z0-9\s]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _similar(word: str, target: str = TARGET) -> float:
    return difflib.SequenceMatcher(None, word, target).ratio()


def is_wake_phrase(text: str) -> bool:
    clean = _normalize(text)
    if not clean:
        return False
    tokens = clean.split()
    if TARGET in tokens:
        index = tokens.index(TARGET)
        if index == 0 or tokens[index - 1] in HEY_WORDS:
            return True
    for index, token in enumerate(tokens):
        if (
            token == TARGET
            or (token.startswith("snug") and len(token) >= 5)
            or _similar(token) >= 0.82
        ):
            if index == 0 or tokens[index - 1] in HEY_WORDS:
                return True
    return difflib.SequenceMatcher(None, clean, "hey snugger").ratio() >= 0.84


class VoiceService:
    def __init__(
        self,
        config: Config,
        speaker: Speaker,
        on_state: Callable[[str], None] | None = None,
        on_wake: Callable[[], None] | None = None,
        on_transcript: Callable[[str], None] | None = None,
        on_error: Callable[[str], None] | None = None,
        on_status: Callable[[str], None] | None = None,
        on_partial: Callable[[str], None] | None = None,
        on_level: Callable[[float], None] | None = None,
    ) -> None:
        self.config = config
        self.speaker = speaker
        self.on_state = on_state or (lambda _state: None)
        self.on_wake = on_wake or (lambda: None)
        self.on_transcript = on_transcript or (lambda _text: None)
        self.on_error = on_error or (lambda _text: None)
        self.on_status = on_status or (lambda _text: None)
        self.on_partial = on_partial or (lambda _text: None)
        self.on_level = on_level or (lambda _level: None)

        self._enabled = bool(config.get("wake_enabled", True))
        self._sensitivity = sensitivity_factor(config.get("wake_sensitivity", "balanced"))
        self._noise_suppression = bool(config.get("noise_suppression", True))
        self._live_transcription = bool(config.get("live_transcription", True))
        self._last_error = ""
        command_model = str(config.get("stt_model", "base.en"))
        wake_model = str(config.get("wake_model", "base.en"))
        self._command_stt = Transcriber(config, command_model, on_status)
        self._wake_stt = (
            self._command_stt
            if wake_model == command_model
            else Transcriber(config, wake_model, on_status)
        )
        self._manual = threading.Event()
        self._stop = threading.Event()
        self._reopen = threading.Event()
        self._thread: threading.Thread | None = None
        self._stream: sd.InputStream | None = None
        self._samplerate = 16000
        self._block = 480
        self._threshold = 0.015
        self._was_speaking = False
        self._error_sent = False
        self._failures = 0
        self._clock = time.monotonic

    # ------------------------------------------------------------------ public

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(
            target=self._loop, name="snugger-listener", daemon=True
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._manual.set()
        self._close()
        self.on_state("off")

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = bool(enabled)
        if not enabled:
            self._manual.clear()
            self._close()
            self.on_state("off")
        else:
            self.on_state("idle")

    def apply_settings(self) -> None:
        """Re-read sensitivity, noise and device choices without a restart."""
        self._enabled = bool(self.config.get("wake_enabled", True))
        self._sensitivity = sensitivity_factor(
            self.config.get("wake_sensitivity", "balanced")
        )
        self._noise_suppression = bool(self.config.get("noise_suppression", True))
        self._live_transcription = bool(self.config.get("live_transcription", True))
        # The listener thread closes and reopens the stream itself, so saving
        # settings can never pull the microphone out from under an active read.
        self._reopen.set()
        self._last_error = ""
        self.on_state("idle" if self._enabled else "off")

    @property
    def last_error(self) -> str:
        return self._last_error

    @property
    def sensitivity(self) -> float:
        return self._sensitivity

    def request_listen(self) -> None:
        self._manual.set()
        self.start()

    def preload(self) -> None:
        def work() -> None:
            ok, message = self._wake_stt.preload()
            if not ok:
                self.on_status(message)
                return
            ok, message = self._command_stt.preload()
            self.on_status(message if ok else f"{message} (wake phrase still works)")

        threading.Thread(target=work, name="snugger-stt-preload", daemon=True).start()

    def models_ready(self) -> bool:
        return bool(getattr(self._wake_stt, "_model", None)) and bool(
            getattr(self._command_stt, "_model", None)
        )

    # ------------------------------------------------------------------- loop

    def _loop(self) -> None:
        while not self._stop.is_set():
            if self._reopen.is_set():
                self._reopen.clear()
                self._close()
                continue
            if not self._enabled and not self._manual.is_set():
                self._close()
                self.on_state("off")
                self._manual.wait(0.4)
                continue

            if self._stream is None:
                try:
                    self._open()
                    self._threshold = self._calibrate() * self._sensitivity
                    self._error_sent = False
                    self._failures = 0
                    self._last_error = ""
                    self.on_state("idle" if self._enabled else "listening")
                except Exception as exc:
                    self._last_error = str(exc)
                    if not self._error_sent:
                        self.on_error(f"Microphone unavailable: {exc}")
                        self._error_sent = True
                    self.on_state("error")
                    self._stop.wait(4)
                    continue

            try:
                if self.speaker.speaking.is_set():
                    self._was_speaking = True
                    self._drain(0.12)
                    continue
                if self._was_speaking:
                    self._was_speaking = False
                    self._drain(0.35)

                if self._manual.is_set():
                    self._manual.clear()
                    self.on_state("listening")
                    audio = self._capture(
                        start_timeout=7.0,
                        max_seconds=16.0,
                        silence_seconds=1.15,
                        threshold=self._threshold * 0.75,
                        live=True,
                    )
                    self.on_partial("")
                    if audio is not None:
                        text = self._command_stt.transcribe(audio, vad_filter=True)
                        if text:
                            self.on_transcript(text)
                    self.on_state("idle" if self._enabled else "off")
                    continue

                if not self._enabled:
                    continue

                audio = self._capture(
                    start_timeout=0.45,
                    max_seconds=4.0,
                    silence_seconds=0.55,
                    threshold=self._threshold,
                )
                if audio is None:
                    continue
                heard = self._wake_stt.transcribe(
                    audio,
                    hotwords="Hey Snugger",
                    initial_prompt="Hey Snugger.",
                )
                if not is_wake_phrase(heard):
                    continue

                self.on_wake()
                self.on_partial("")
                self.on_state("listening")
                command_audio = self._capture(
                    start_timeout=7.0,
                    max_seconds=16.0,
                    silence_seconds=1.15,
                    threshold=self._threshold * 0.75,
                    live=True,
                )
                self.on_partial("")
                if command_audio is not None:
                    command = self._command_stt.transcribe(command_audio, vad_filter=True)
                    if command:
                        self.on_transcript(command)
                self.on_state("idle")
            except Exception as exc:
                log.exception("Listener loop error")
                self._failures += 1
                if self._failures <= 2:
                    self.on_error(f"Listening stopped: {exc}")
                self._close()
                self._stop.wait(min(60, 5 * self._failures))

    # ----------------------------------------------------------------- stream

    def _open(self) -> None:
        self._close()
        device = resolve_device(self.config.get("input_device", ""), "input")
        last_error: Exception | None = None
        for rate in (16000, 48000, 44100, 32000):
            try:
                stream = sd.InputStream(
                    samplerate=rate,
                    channels=1,
                    dtype="float32",
                    blocksize=int(rate * 0.03),
                    device=device,
                )
                stream.start()
                self._stream = stream
                self._samplerate = rate
                self._block = int(rate * 0.03)
                return
            except Exception as exc:
                last_error = exc
        raise RuntimeError(str(last_error or "no input device"))

    def _close(self) -> None:
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception:
                pass
            self._stream = None

    def _read(self) -> np.ndarray:
        if self._stream is None:
            raise RuntimeError("microphone is closed")
        block, _overflow = self._stream.read(self._block)
        return np.asarray(block[:, 0], dtype=np.float32)

    def _drain(self, seconds: float) -> None:
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            self._read()

    def _calibrate(self) -> float:
        levels = []
        for _ in range(14):
            block = self._read()
            levels.append(float(np.sqrt(np.mean(np.square(block, dtype=np.float64)))))
        noise = float(np.median(levels)) if levels else 0.005
        return min(0.05, max(0.008, noise * 3.2))

    def _capture(
        self,
        *,
        start_timeout: float,
        max_seconds: float,
        silence_seconds: float,
        threshold: float,
        live: bool = False,
    ) -> np.ndarray | None:
        frames: list[np.ndarray] = []
        pre_roll: deque[np.ndarray] = deque(maxlen=6)
        started = self._clock()
        speech_at = 0.0
        speech = False
        silent_blocks = 0
        block_seconds = self._block / self._samplerate
        partial_thread: threading.Thread | None = None
        next_partial = 1.1
        last_level_at = 0.0

        def emit_partial(snapshot: np.ndarray) -> None:
            try:
                text = self._command_stt.transcribe(snapshot, vad_filter=True)
                if text and not self._stop.is_set():
                    self.on_partial(text)
            except Exception:
                log.debug("Live transcription failed", exc_info=True)

        while True:
            if self._stop.is_set():
                if live:
                    self.on_level(0.0)
                return None
            block = self._read()
            level = rms(block)
            elapsed = self._clock() - started
            if live and elapsed - last_level_at >= 0.08:
                self.on_level(min(1.0, level / max(0.025, threshold * 3.0)))
                last_level_at = elapsed

            if not speech:
                pre_roll.append(block)
                if level >= threshold:
                    speech = True
                    speech_at = elapsed
                    frames.extend(pre_roll)
                    silent_blocks = 0
                elif elapsed >= start_timeout:
                    if live:
                        self.on_level(0.0)
                    return None
            else:
                frames.append(block)
                if level < threshold * 0.6:
                    silent_blocks += 1
                else:
                    silent_blocks = 0

                # A small local transcription appears while the person is still
                # talking. It runs off the audio thread so the microphone keeps
                # reading; the final pass always re-transcribes the full phrase.
                if (
                    live
                    and self._live_transcription
                    and elapsed - speech_at >= next_partial
                    and len(frames) * block_seconds >= 0.9
                ):
                    next_partial = elapsed + 1.7
                    if partial_thread is None or not partial_thread.is_alive():
                        snapshot = prepare_audio(
                            np.concatenate(frames),
                            self._samplerate,
                            denoise=self._noise_suppression,
                        )
                        partial_thread = threading.Thread(
                            target=emit_partial,
                            args=(snapshot,),
                            daemon=True,
                        )
                        partial_thread.start()

                if (
                    silent_blocks * block_seconds >= silence_seconds
                    and elapsed - speech_at > 0.4
                ):
                    break
                if elapsed - speech_at >= max_seconds:
                    break
                if self.speaker.speaking.is_set():
                    if live:
                        self.on_level(0.0)
                    return None

        if live:
            self.on_level(0.0)
        if partial_thread is not None:
            partial_thread.join(timeout=2.5)
        if not frames:
            return None
        audio = np.concatenate(frames).astype(np.float32)
        return prepare_audio(
            audio,
            self._samplerate,
            denoise=self._noise_suppression,
        )
