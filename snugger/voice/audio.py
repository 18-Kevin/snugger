"""Microphone helpers shared by push-to-talk and wake detection."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

import numpy as np
import sounddevice as sd

SAMPLE_RATE = 16000
BLOCK_SECONDS = 0.03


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


def record_utterance(
    *,
    device: Any = None,
    samplerate: int = SAMPLE_RATE,
    max_seconds: float = 14.0,
    start_timeout: float = 8.0,
    silence_seconds: float = 1.0,
    threshold: float | None = None,
) -> np.ndarray:
    """Record one spoken phrase and return float32 mono audio.

    Returns an empty array when nothing was said before the timeout.
    """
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
                            threshold = min(0.05, max(0.008, noise * 3.0))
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
    peak = float(np.max(np.abs(audio))) if audio.size else 0.0
    if peak > 0:
        audio = audio / max(1.0, peak)
    return audio
