"""Microphone helpers shared by push-to-talk and wake detection."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

import numpy as np
import sounddevice as sd

SAMPLE_RATE = 16000
BLOCK_SECONDS = 0.03

SENSITIVITY_FACTORS = {
    "high": 0.65,
    "balanced": 1.0,
    "strict": 1.45,
}


def sensitivity_factor(value: object) -> float:
    """Map a named or numeric wake sensitivity to a threshold multiplier.

    A lower factor makes the microphone more sensitive because it lowers the
    level that counts as speech. The named values keep the Settings choice
    readable while still allowing a caller to pass a fine-grained number.
    """
    if isinstance(value, (int, float)):
        return max(0.4, min(2.0, float(value)))
    text = str(value or "balanced").strip().lower()
    return SENSITIVITY_FACTORS.get(text, 1.0)


@dataclass
class Device:
    index: int
    name: str
    channels: int
    default: bool


def _devices(kind: str) -> list[Device]:
    result: list[Device] = []
    try:
        default_index = (
            sd.default.device[0] if kind == "input" else sd.default.device[1]
        )
    except Exception:
        default_index = -1
    for index, info in enumerate(sd.query_devices()):
        channels = (
            int(info.get("max_input_channels", 0))
            if kind == "input"
            else int(info.get("max_output_channels", 0))
        )
        if channels <= 0:
            continue
        result.append(
            Device(
                index=index,
                name=str(info.get("name", f"Device {index}")),
                channels=channels,
                default=index == default_index,
            )
        )
    return result


def input_devices() -> list[Device]:
    return _devices("input")


def output_devices() -> list[Device]:
    return _devices("output")


def resolve_device(value: Any, kind: str = "input") -> int | None:
    if value is None or value == "" or value == "default":
        return None
    if isinstance(value, int):
        return value
    text = str(value).strip()
    if not text:
        return None
    if text.isdigit():
        return int(text)
    lowered = text.lower()
    for device in _devices(kind):
        if lowered in device.name.lower() or device.name.lower() in lowered:
            return device.index
    return None


def _rms(block: np.ndarray) -> float:
    if block.size == 0:
        return 0.0
    return float(np.sqrt(np.mean(np.square(block, dtype=np.float64))))


def rms(block: np.ndarray) -> float:
    """Public RMS helper used by the live input meter."""
    return _rms(block)


def high_pass(audio: np.ndarray, samplerate: int, cutoff: float = 80.0) -> np.ndarray:
    """Remove low rumble and DC offset with a moving-average high-pass.

    A 80 Hz cutoff removes desk thumps, fan hum and mains buzz without touching
    the speech band. It uses only numpy, so no optional DSP package is needed.
    """
    audio = np.asarray(audio, dtype=np.float32)
    if audio.size < 8 or samplerate <= 0:
        return audio
    # A moving average of N samples passes roughly 0.443 * rate / N at its
    # -3 dB point, so size the window from the requested cutoff.
    width = max(3, int(round(0.443 * samplerate / max(20.0, cutoff))))
    if width >= len(audio):
        return (audio - float(np.mean(audio))).astype(np.float32)
    kernel = np.ones(width, dtype=np.float32) / width
    low = np.convolve(audio, kernel, mode="same")
    return (audio - low).astype(np.float32)


def suppress_noise(
    audio: np.ndarray,
    samplerate: int,
    strength: float = 0.65,
) -> np.ndarray:
    """Apply a light local spectral gate to steady background noise.

    The noise floor is estimated per frequency from the quietest frames. Bins
    close to that floor are attenuated; speech harmonics stay. The operation is
    deliberately conservative so it does not hollow out quiet speech.
    """
    audio = np.asarray(audio, dtype=np.float32)
    if audio.size < 512 or samplerate <= 0:
        return audio
    strength = max(0.0, min(1.0, float(strength)))
    if strength <= 0:
        return audio

    frame_size = 512
    hop = 256
    padded = np.pad(audio, (0, frame_size), mode="constant")
    frames = np.lib.stride_tricks.sliding_window_view(padded, frame_size)[::hop]
    if frames.size == 0:
        return audio
    window = np.hanning(frame_size).astype(np.float32)
    spectrum = np.fft.rfft(frames * window, axis=1)
    magnitude = np.abs(spectrum).astype(np.float32)
    floor = np.percentile(magnitude, 15, axis=0)
    # Keep a small amount of each bin so the result sounds natural instead of
    # watery. The blend controls how much of the estimated noise is removed.
    residual = np.clip((magnitude - floor * 1.35) / np.maximum(magnitude, 1e-8), 0.0, 1.0)
    gain = 1.0 - strength * (1.0 - residual)
    cleaned = np.fft.irfft(spectrum * gain, n=frame_size, axis=1)

    output = np.zeros_like(padded)
    weights = np.zeros_like(padded)
    for index, start in enumerate(range(0, len(cleaned) * hop, hop)):
        if index >= len(cleaned):
            break
        end = min(start + frame_size, len(output))
        if end <= start:
            break
        chunk = cleaned[index][: end - start]
        window_chunk = window[: end - start]
        output[start:end] += chunk * window_chunk
        weights[start:end] += window_chunk * window_chunk
    output = output / np.maximum(weights, 1e-8)
    output = output[: len(audio)].astype(np.float32)
    peak = float(np.max(np.abs(output))) if output.size else 0.0
    if peak > 1.0:
        output = output / peak
    return output


def prepare_audio(
    audio: np.ndarray,
    samplerate: int,
    *,
    denoise: bool = True,
    target_rate: int = SAMPLE_RATE,
) -> np.ndarray:
    """Resample, filter and normalize one captured phrase for Whisper."""
    audio = np.asarray(audio, dtype=np.float32).reshape(-1)
    if audio.size == 0:
        return audio
    if samplerate != target_rate:
        target = max(1, int(len(audio) * target_rate / samplerate))
        source = np.arange(len(audio), dtype=np.float64)
        audio = np.interp(
            np.linspace(0, len(audio) - 1, target, dtype=np.float64),
            source,
            audio,
        ).astype(np.float32)
    audio = high_pass(audio, target_rate)
    if denoise:
        audio = suppress_noise(audio, target_rate)
    peak = float(np.max(np.abs(audio))) if audio.size else 0.0
    if peak > 0:
        audio = audio / max(1.0, peak)
    return audio.astype(np.float32)


def record_utterance(
    *,
    device: Any = None,
    samplerate: int = SAMPLE_RATE,
    max_seconds: float = 14.0,
    start_timeout: float = 8.0,
    silence_seconds: float = 1.0,
    threshold: float | None = None,
    sensitivity: float = 1.0,
    denoise: bool = False,
) -> np.ndarray:
    """Record one spoken phrase and return float32 mono audio.

    Returns an empty array when nothing was said before the timeout.
    """
    threshold = None if threshold is None else threshold * sensitivity
    block_size = max(160, int(samplerate * BLOCK_SECONDS))
    frames: list[np.ndarray] = []
    pre_roll: list[np.ndarray] = []
    speech_started = False
    silent_blocks = 0
    started_at = time.monotonic()
    speech_at = 0.0
    noise_samples: list[float] = []
    stream = sd.InputStream(
        samplerate=samplerate,
        channels=1,
        dtype="float32",
        blocksize=block_size,
        device=resolve_device(device, "input"),
    )
    try:
        with stream:
            while True:
                block, overflowed = stream.read(block_size)
                mono = np.asarray(block[:, 0], dtype=np.float32)
                level = _rms(mono)
                elapsed = time.monotonic() - started_at

                if threshold is None:
                    if len(noise_samples) < 12:
                        noise_samples.append(level)
                        if len(noise_samples) == 12:
                            noise = float(np.median(noise_samples))
                            threshold = min(0.05, max(0.008, noise * 3.0)) * sensitivity
                        continue

                if not speech_started:
                    pre_roll.append(mono)
                    if len(pre_roll) > 8:
                        pre_roll.pop(0)
                    if level >= (threshold or 0.015):
                        speech_started = True
                        speech_at = elapsed
                        frames.extend(pre_roll)
                        silent_blocks = 0
                    elif elapsed >= start_timeout:
                        return np.array([], dtype=np.float32)
                else:
                    frames.append(mono)
                    if level < (threshold or 0.015) * 0.65:
                        silent_blocks += 1
                    else:
                        silent_blocks = 0
                    if (
                        silent_blocks * BLOCK_SECONDS >= silence_seconds
                        and elapsed - speech_at > 0.35
                    ):
                        break
                    if elapsed - speech_at >= max_seconds:
                        break
    finally:
        try:
            stream.close()
        except Exception:
            pass
    if not frames:
        return np.array([], dtype=np.float32)
    audio = np.concatenate(frames).astype(np.float32)
    if denoise:
        audio = high_pass(audio, samplerate)
        audio = suppress_noise(audio, samplerate)
    peak = float(np.max(np.abs(audio))) if audio.size else 0.0
    if peak > 0:
        audio = audio / max(1.0, peak)
    return audio
