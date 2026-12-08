"""Piper speech with a few deliberately different voice characters.

The voice is local: text is synthesized on this laptop and played through the
speakers. Nothing is sent to a speech service.
"""

from __future__ import annotations

import hashlib
import math
import os
import queue
import re
import subprocess
import sys
import threading
import time
import wave
from pathlib import Path
from typing import Callable
from xml.sax.saxutils import escape

import numpy as np
import sounddevice as sd

from ..config import Config
from ..logging_setup import get_logger
from ..paths import VOICE_CACHE_DIR, VOICE_DIR
from .audio import resolve_device

log = get_logger("snugger.voice.tts")

VOICE_CHOICES = {
    "Alba": "en_GB-alba-medium",
    "Lessac": "en_US-lessac-medium",
    "Amy": "en_US-amy-medium",
    "Ryan": "en_US-ryan-high",
}

STYLE_PRESETS = {
    # The deliberate default: warm, low, measured and clear. It is a tone, not
    # a claim that the private reference recording has been cloned.
    "signature": {"pitch": 0.945, "rate": 0.975, "noise": 0.56, "noise_w": 0.68, "lowpass": 0.20, "room": 0.085},
    "warm": {"pitch": 0.97, "rate": 0.98, "noise": 0.55, "noise_w": 0.68, "lowpass": 0.22, "room": 0.10},
    "natural": {"pitch": 1.0, "rate": 1.0, "noise": 0.6, "noise_w": 0.75, "lowpass": 0.32, "room": 0.05},
    "bright": {"pitch": 1.035, "rate": 1.03, "noise": 0.65, "noise_w": 0.8, "lowpass": 0.45, "room": 0.04},
    "deep": {"pitch": 0.93, "rate": 0.96, "noise": 0.5, "noise_w": 0.62, "lowpass": 0.18, "room": 0.13},
}

DEFAULT_STYLE = "signature"

CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0

_PIPER: bool | None = None
_SAPI_VOICES: list[tuple[str, str]] | None = None
_SAPI_PITCH = {"signature": -2, "warm": -1, "natural": 0, "bright": 2, "deep": -3}
_SAPI_ASYNC = 1
_SAPI_PURGE = 2
_SAPI_XML = 8
_SAPI_PLAIN = 16


class PiperUnavailable(RuntimeError):
    """Raised when the optional GPL voice engine is not installed."""


def piper_available() -> bool:
    """Report whether the optional Piper engine can be imported.

    Piper is GPL-3.0-or-later. It is deliberately optional so a proprietary
    public build can ship without it and fall back to the Windows SAPI voice.
    """
    global _PIPER
    if _PIPER is None:
        try:
            from piper import PiperVoice  # noqa: F401

            _PIPER = True
        except Exception:
            _PIPER = False
    return _PIPER


def sapi_voices() -> list[tuple[str, str]]:
    """Return ``(token, description)`` for the installed Windows voices.

    Empty on a machine where SAPI cannot be queried; the caller then shows a
    single "System default" entry instead of pretending a choice exists.
    """
    global _SAPI_VOICES
    if _SAPI_VOICES is not None:
        return list(_SAPI_VOICES)
    found: list[tuple[str, str]] = []
    try:
        import win32com.client

        voice = win32com.client.Dispatch("SAPI.SpVoice")
        for token in voice.GetVoices():
            try:
                found.append((str(token.Id), str(token.GetDescription())))
            except Exception:
                continue
    except Exception:
        found = []
    _SAPI_VOICES = found
    return list(found)


def voice_options(
    piper_notes: dict[str, str],
) -> tuple[list[tuple[str, str]], bool]:
    """Choose the real voice list for this build.

    With Piper installed, keep the character presets. Without it, list the
    Windows voices that will actually be used, so no visible choice is inert.
    """
    if piper_available():
        return list(piper_notes.items()), True
    windows = [("", "Windows default voice")]
    windows.extend(sapi_voices())
    return windows, False


def sapi_rate(config: Config) -> int:
    """Map pace and tone onto SAPI's -10..10 rate."""
    style = STYLE_PRESETS.get(
        str(config.get("voice_style", DEFAULT_STYLE)).lower(), STYLE_PRESETS[DEFAULT_STYLE]
    )
    try:
        pace = float(config.get("voice_rate", 1.0) or 1.0)
    except (TypeError, ValueError):
        pace = 1.0
    if not math.isfinite(pace):
        pace = 1.0
    factor = max(0.5, pace) * float(style.get("rate", 1.0))
    return max(-10, min(10, int(round((factor - 1.0) * 20))))


def _apply_sapi_settings(voice, config: Config) -> None:
    token_id = str(config.get("sapi_voice", "") or "")
    if token_id:
        try:
            for token in voice.GetVoices():
                if str(token.Id) == token_id:
                    voice.Voice = token
                    break
        except Exception:
            log.debug("The saved Windows voice is unavailable", exc_info=True)
    voice.Rate = sapi_rate(config)


def _sapi_payload(text: str, config: Config) -> tuple[str, int]:
    style = str(config.get("voice_style", DEFAULT_STYLE)).lower()
    pitch = _SAPI_PITCH.get(style, _SAPI_PITCH[DEFAULT_STYLE])
    if pitch == 0:
        return text, _SAPI_ASYNC | _SAPI_PLAIN
    payload = f'<pitch middle="{pitch}">{escape(text)}</pitch>'
    return payload, _SAPI_ASYNC | _SAPI_XML


def _clean_for_speech(text: str) -> str:
    text = re.sub(r"```.*?```", " ", text, flags=re.S)
    text = re.sub(r"`([^`]*)`", r"\1", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"https?://\S+", "link", text)
    text = re.sub(r"[*_#>]+", " ", text)
    text = re.sub(r"^\s*[-•]\s*", "", text, flags=re.M)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def _resample(audio: np.ndarray, factor: float) -> np.ndarray:
    if abs(factor - 1.0) < 0.005 or audio.size == 0:
        return audio
    target = max(1, int(len(audio) / factor))
    source_x = np.arange(len(audio), dtype=np.float64)
    target_x = np.linspace(0, len(audio) - 1, target, dtype=np.float64)
    return np.interp(target_x, source_x, audio).astype(np.float32)


def _warm_filter(audio: np.ndarray, alpha: float) -> np.ndarray:
    if audio.size == 0 or alpha >= 0.99:
        return audio
    out = np.empty_like(audio)
    out[0] = audio[0]
    for index in range(1, len(audio)):
        out[index] = out[index - 1] + alpha * (audio[index] - out[index - 1])
    return out


def _room(audio: np.ndarray, samplerate: int, amount: float) -> np.ndarray:
    if audio.size == 0 or amount <= 0:
        return audio
    delay = int(samplerate * 0.032)
    if delay <= 0 or delay >= len(audio):
        return audio
    echo = np.zeros_like(audio)
    echo[delay:] = audio[:-delay] * amount
    second = int(samplerate * 0.071)
    if second < len(audio):
        echo[second:] += audio[:-second] * amount * 0.4
    return audio + echo


class Speaker:
    def __init__(
        self,
        config: Config,
        on_state: Callable[[str], None] | None = None,
        on_status: Callable[[str], None] | None = None,
    ) -> None:
        self.config = config
        self.on_state = on_state
        self.on_status = on_status
        self.speaking = threading.Event()
        self._queue: queue.Queue[tuple[str, bool, int] | None] = queue.Queue()
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._speech_lock = threading.Lock()
        self._utterance = 0
        self._cancel_through = 0
        self._voice = None
        self._voice_id = ""
        self._lock = threading.Lock()
        self._load_error = ""

    # ------------------------------------------------------------------ public

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(
            target=self._run, name="snugger-voice", daemon=True
        )
        self._thread.start()

    def say(self, text: str, blocking: bool = False) -> None:
        text = _clean_for_speech(text)
        if not text:
            return
        self.start()
        with self._speech_lock:
            self._utterance += 1
            token = self._utterance
        self._queue.put((text[:1200], blocking, token))

    def stop_speaking(self) -> None:
        # Also cancels a phrase that is still being synthesized, not just one
        # already playing through the speakers. Words said after this call get
        # a new token and are unaffected.
        with self._speech_lock:
            self._cancel_through = self._utterance
        while not self._queue.empty():
            try:
                self._queue.get_nowait()
                self._queue.task_done()
            except queue.Empty:
                break
        try:
            sd.stop()
        except Exception:
            pass
        self.speaking.clear()

    def shutdown(self) -> None:
        self._stop.set()
        # Purge queued speech first, then wake the worker so Stop cannot drain
        # the sentinel and leave an idle worker blocked on queue.get().
        self.stop_speaking()
        self._queue.put(None)

    def ensure_voice(self) -> tuple[bool, str]:
        if not piper_available():
            return True, "Piper is not installed; the Windows voice will be used."
        try:
            self._load_voice()
            return True, f"Voice {self._voice_id} is ready."
        except Exception as exc:
            return False, f"Voice download failed: {exc}"

    # ------------------------------------------------------------------ worker

    def _run(self) -> None:
        while not self._stop.is_set():
            item = self._queue.get()
            if item is None:
                break
            text, blocking, token = item
            try:
                self._speak(text, token)
            except PiperUnavailable:
                log.info("Piper is not installed; using the Windows voice")
                try:
                    self._speak_sapi(text, token)
                except Exception:
                    log.exception("Windows voice also failed")
            except Exception:
                log.exception("Piper speech failed; using the Windows voice")
                try:
                    self._speak_sapi(text, token)
                except Exception:
                    log.exception("Windows voice also failed")
            finally:
                self.speaking.clear()
                if self.on_state:
                    try:
                        self.on_state("idle")
                    except Exception:
                        pass
                self._queue.task_done()

    def _cancelled(self, token: int) -> bool:
        with self._speech_lock:
            return token <= self._cancel_through

    def _speak(self, text: str, token: int = 0) -> None:
        audio, samplerate = self._synthesize_cached(text)
        if self._cancelled(token) or self._stop.is_set() or audio.size == 0:
            return
        self.speaking.set()
        if self.on_state:
            self.on_state("speaking")
        sd.play(
            audio,
            samplerate,
            device=resolve_device(self.config.get("output_device", ""), "output"),
        )
        if self._cancelled(token):
            sd.stop()
        sd.wait()

    def _speak_sapi(self, text: str, token: int = 0) -> None:
        if self._cancelled(token) or self._stop.is_set():
            return
        import pythoncom
        import win32com.client

        self.speaking.set()
        if self.on_state:
            self.on_state("speaking")
        pythoncom.CoInitialize()
        voice = None
        try:
            if self._cancelled(token):
                return
            voice = win32com.client.Dispatch("SAPI.SpVoice")
            _apply_sapi_settings(voice, self.config)
            payload, flags = _sapi_payload(text, self.config)
            try:
                voice.Speak(payload, flags)
            except pythoncom.com_error:
                if flags & _SAPI_PLAIN:
                    raise
                # Older voice engines can reject pitch markup.
                voice.Speak(text, _SAPI_ASYNC | _SAPI_PLAIN)
            while not voice.WaitUntilDone(50):
                if self._stop.is_set() or self._cancelled(token):
                    voice.Speak("", _SAPI_ASYNC | _SAPI_PURGE | _SAPI_PLAIN)
                    break
        finally:
            voice = None
            pythoncom.CoUninitialize()
            self.speaking.clear()
        if self.on_state:
            self.on_state("idle")

    # ---------------------------------------------------------------- synthesis

    def _model_paths(self) -> tuple[Path, Path]:
        voice_id = str(self.config.get("voice", VOICE_CHOICES["Alba"]))
        if voice_id not in VOICE_CHOICES.values():
            voice_id = VOICE_CHOICES["Alba"]
        return VOICE_DIR / f"{voice_id}.onnx", VOICE_DIR / f"{voice_id}.onnx.json"

    def _load_voice(self):
        model_path, config_path = self._model_paths()
        voice_id = model_path.stem
        with self._lock:
            if self._voice is not None and self._voice_id == voice_id:
                return self._voice
            if not piper_available():
                raise PiperUnavailable("piper-tts is not installed")
            if not model_path.exists() or not config_path.exists():
                self._download(voice_id)
            if not model_path.exists():
                raise RuntimeError("voice files are missing after download")
            try:
                from piper import PiperVoice
            except Exception as exc:
                raise PiperUnavailable(str(exc)) from exc

            if self.on_status:
                self.on_status(f"Preparing voice {voice_id}")
            self._voice = PiperVoice.load(str(model_path), str(config_path))
            self._voice_id = voice_id
            return self._voice

    def _download(self, voice_id: str) -> None:
        VOICE_DIR.mkdir(parents=True, exist_ok=True)
        if self.on_status:
            self.on_status(f"Downloading voice {voice_id}")
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "piper.download_voices",
                voice_id,
                "--download-dir",
                str(VOICE_DIR),
            ],
            capture_output=True,
            text=True,
            timeout=900,
            creationflags=CREATE_NO_WINDOW,
        )
        if result.returncode != 0:
            raise RuntimeError((result.stderr or result.stdout or "download failed")[-400:])
        if self.on_status:
            self.on_status("Voice ready")

    def _style(self) -> dict:
        name = str(self.config.get("voice_style", DEFAULT_STYLE)).lower()
        return STYLE_PRESETS.get(name, STYLE_PRESETS[DEFAULT_STYLE])

    def _synthesize_cached(self, text: str) -> tuple[np.ndarray, int]:
        style = self._style()
        voice_id = str(self.config.get("voice", VOICE_CHOICES["Alba"]))
        rate = float(self.config.get("voice_rate", 1.0) or 1.0)
        key = f"{voice_id}|{self.config.get('voice_style')}|{rate:.2f}|{text}"
        digest = hashlib.sha256(key.encode("utf-8")).hexdigest()[:24]
        cache = VOICE_CACHE_DIR / f"{digest}.wav"
        if cache.exists() and text[:1] != " ":
            try:
                with wave.open(str(cache), "rb") as handle:
                    samplerate = handle.getframerate()
                    frames = handle.readframes(handle.getnframes())
                audio = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0
                return audio, samplerate
            except Exception:
                pass

        voice = self._load_voice()
        pitch = float(style["pitch"])
        length_scale = (1.0 / max(0.5, rate)) * pitch
        from piper import SynthesisConfig

        synth = SynthesisConfig(
            length_scale=length_scale,
            noise_scale=float(style["noise"]),
            noise_w_scale=float(style["noise_w"]),
            normalize_audio=True,
        )
        chunks = []
        samplerate = int(getattr(voice.config, "sample_rate", 22050))
        for chunk in voice.synthesize(text, syn_config=synth):
            audio = getattr(chunk, "audio_float_array", None)
            if audio is None:
                continue
            chunks.append(np.asarray(audio, dtype=np.float32))
            samplerate = int(getattr(chunk, "sample_rate", samplerate))
        if not chunks:
            return np.array([], dtype=np.float32), samplerate

        audio = np.concatenate(chunks).astype(np.float32)
        audio = _resample(audio, pitch)
        audio = _warm_filter(audio, float(style["lowpass"]))
        audio = _room(audio, samplerate, float(style["room"]))
        peak = float(np.max(np.abs(audio))) if audio.size else 0.0
        if peak > 0:
            audio = np.clip(audio / peak * 0.9, -1.0, 1.0)

        try:
            VOICE_CACHE_DIR.mkdir(parents=True, exist_ok=True)
            with wave.open(str(cache), "wb") as handle:
                handle.setnchannels(1)
                handle.setsampwidth(2)
                handle.setframerate(samplerate)
                handle.writeframes((audio * 32767).astype(np.int16).tobytes())
        except OSError:
            pass
        return audio, samplerate
