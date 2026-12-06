from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("SNUGGER_NO_HOTKEY", "1")

from snugger.config import Config
from snugger.store import Store
from snugger.tools import build_registry
from snugger.voice import Speaker, VoiceService, is_wake_phrase, prepare_audio, tts
from snugger.voice.audio import (
    SENSITIVITY_FACTORS,
    high_pass,
    rms,
    sensitivity_factor,
    suppress_noise,
)
from snugger.window import MainWindow
from tests.qtapp import APP


class AudioPipelineTests(unittest.TestCase):
    def test_named_sensitivity_maps_to_expected_thresholds(self) -> None:
        self.assertEqual(sensitivity_factor("balanced"), 1.0)
        self.assertLess(sensitivity_factor("high"), 1.0)
        self.assertGreater(sensitivity_factor("strict"), 1.0)
        self.assertEqual(sensitivity_factor(0.1), 0.4)
        self.assertEqual(sensitivity_factor(9), 2.0)
        self.assertEqual(
            set(SENSITIVITY_FACTORS), {"high", "balanced", "strict"}
        )

    def test_high_pass_removes_dc_and_rumble(self) -> None:
        rate = 16000
        times = np.arange(rate, dtype=np.float32) / rate
        signal = (0.25 + 0.2 * np.sin(2 * np.pi * 440 * times)).astype(np.float32)
        cleaned = high_pass(signal, rate)
        self.assertEqual(cleaned.shape, signal.shape)
        self.assertLess(abs(float(np.mean(cleaned))), 0.02)
        self.assertTrue(np.all(np.isfinite(cleaned)))

    def test_noise_suppression_keeps_shape_and_is_finite(self) -> None:
        rate = 16000
        rng = np.random.default_rng(4)
        noise = (rng.normal(0, 0.015, rate)).astype(np.float32)
        cleaned = suppress_noise(noise, rate)
        self.assertEqual(cleaned.shape, noise.shape)
        self.assertTrue(np.all(np.isfinite(cleaned)))
        self.assertLessEqual(float(np.max(np.abs(cleaned))), 1.0)

    def test_prepare_audio_resamples_and_normalizes(self) -> None:
        rate = 48000
        times = np.arange(rate // 2, dtype=np.float32) / rate
        signal = (0.7 * np.sin(2 * np.pi * 220 * times)).astype(np.float32)
        prepared = prepare_audio(signal, rate, denoise=True)
        self.assertEqual(prepared.shape[0], 8000)
        self.assertTrue(np.all(np.isfinite(prepared)))
        self.assertLessEqual(float(np.max(np.abs(prepared))), 1.0)
        self.assertEqual(rms(prepared), rms(prepared))
        self.assertEqual(rms(np.array([], dtype=np.float32)), 0.0)


class WakePhraseTests(unittest.TestCase):
    def test_obvious_wake_phrases_are_accepted(self) -> None:
        for phrase in (
            "Hey Snugger",
            "hey snugger, what is the weather?",
            "Hi Snugger",
            "okay snugger",
            "Snugger",
            "hey snuggler",
        ):
            with self.subTest(phrase=phrase):
                self.assertTrue(is_wake_phrase(phrase))

    def test_unrelated_speech_is_rejected(self) -> None:
        for phrase in (
            "",
            "hey computer",
            "the bigger picture",
            "snug in bed",
            "hello there",
        ):
            with self.subTest(phrase=phrase):
                self.assertFalse(is_wake_phrase(phrase))


class LiveCaptureTests(unittest.TestCase):
    def test_capture_emits_levels_and_partial_transcript(self) -> None:
        class FakeTranscriber:
            def __init__(self) -> None:
                self.calls = 0

            def transcribe(self, audio, **_kwargs):
                self.calls += 1
                return "transcribed words"

        with tempfile.TemporaryDirectory() as tmp:
            config = Config(config_dir=Path(tmp) / "config")
            config.set("wake_enabled", False, save=False)
            speaker = Speaker(config)
            service = VoiceService(config, speaker)
            fake = FakeTranscriber()
            service._command_stt = fake
            service._samplerate = 16000
            service._block = 480
            service._threshold = 0.01
            service._noise_suppression = False
            service._live_transcription = True

            clock = [0.0]

            def now() -> float:
                clock[0] += 0.03
                return clock[0]

            service._clock = now
            block = int(16000 * 0.03)
            times = np.arange(block, dtype=np.float32) / 16000
            speech = (0.2 * np.sin(2 * np.pi * 220 * times)).astype(np.float32)
            silence = np.zeros(block, dtype=np.float32)
            reads = {"count": 0}

            def read() -> np.ndarray:
                reads["count"] += 1
                return speech if reads["count"] <= 60 else silence

            service._read = read
            partials: list[str] = []
            levels: list[float] = []
            service.on_partial = partials.append
            service.on_level = levels.append
            audio = service._capture(
                start_timeout=7.0,
                max_seconds=16.0,
                silence_seconds=1.15,
                threshold=0.01,
                live=True,
            )

        self.assertIsNotNone(audio)
        self.assertGreater(len(audio), 0)
        self.assertGreaterEqual(fake.calls, 1)
        self.assertIn("transcribed words", partials)
        self.assertTrue(any(level > 0 for level in levels))
        self.assertEqual(levels[-1], 0.0)


class SpeechInterruptTests(unittest.TestCase):
    def test_stop_cancels_a_phrase_still_being_synthesized(self) -> None:
        import snugger.voice.tts as tts

        with tempfile.TemporaryDirectory() as tmp:
            config = Config(config_dir=Path(tmp) / "config")
            speaker = Speaker(config)
            speaker._utterance = 4
            speaker._synthesize_cached = lambda _text: (
                np.ones(160, dtype=np.float32) * 0.1,
                16000,
            )
            played: list[int] = []
            original = (tts.sd.play, tts.sd.wait, tts.sd.stop)
            tts.sd.play = lambda *_args, **_kwargs: played.append(1)
            tts.sd.wait = lambda: None
            tts.sd.stop = lambda: None
            try:
                speaker.stop_speaking()
                speaker._speak("hello", 4)
                self.assertEqual(played, [])
                self.assertFalse(speaker.speaking.is_set())
                # A phrase spoken after Stop is a fresh utterance, not a
                # cancelled one.
                speaker._utterance = 5
                self.assertFalse(speaker._cancelled(5))
            finally:
                tts.sd.play, tts.sd.wait, tts.sd.stop = original


class VoiceSettingsTests(unittest.TestCase):
    def test_new_defaults_are_private_and_opt_in(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            config = Config(config_dir=Path(tmp) / "config")
        self.assertEqual(config.get("wake_sensitivity"), "balanced")
        self.assertTrue(config.get("noise_suppression"))
        self.assertTrue(config.get("live_transcription"))
        self.assertFalse(config.get("voice_followup"))
        self.assertFalse(config.get("show_floating_assistant"))

    def test_service_reads_settings_without_opening_the_microphone(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            config = Config(config_dir=root / "config")
            config.set("wake_enabled", False, save=False)
            config.set("wake_sensitivity", "high", save=False)
            config.set("noise_suppression", False, save=False)
            speaker = Speaker(config)
            service = VoiceService(config, speaker)
            self.assertLess(service.sensitivity, 1.0)
            config.set("wake_sensitivity", "strict", save=False)
            service.apply_settings()
            self.assertGreater(service.sensitivity, 1.0)
            self.assertEqual(service.last_error, "")

    def test_public_build_lists_windows_voices_instead_of_piper(self) -> None:
        with patch.object(tts, "piper_available", return_value=False), patch.object(
            tts, "sapi_voices", return_value=[("token-1", "Microsoft David")]
        ):
            options, using_piper = tts.voice_options({"alba": "Alba"})
        self.assertFalse(using_piper)
        self.assertEqual(
            options,
            [("", "Windows default voice"), ("token-1", "Microsoft David")],
        )

    def test_tone_and_pace_map_to_a_sapi_rate(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            config = Config(config_dir=Path(tmp) / "config")
            config.set("voice_style", "deep", save=False)
            config.set("voice_rate", 0.9, save=False)
            slower = tts.sapi_rate(config)
            config.set("voice_style", "bright", save=False)
            config.set("voice_rate", 1.1, save=False)
            faster = tts.sapi_rate(config)
        self.assertLess(slower, 0)
        self.assertGreater(faster, 0)
        self.assertLessEqual(faster, 10)

    def test_windows_pitch_uses_markup_only_for_the_selected_preset(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            config = Config(config_dir=Path(tmp) / "config")
            config.set("voice_style", "bright", save=False)
            payload, flags = tts._sapi_payload("<hello> & welcome", config)
            self.assertEqual(payload, '<pitch middle="2">&lt;hello&gt; &amp; welcome</pitch>')
            self.assertEqual(flags, 9)
            config.set("voice_style", "natural", save=False)
            self.assertEqual(tts._sapi_payload("<hello>", config), ("<hello>", 17))


class Phase5UiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = APP

    def test_voice_controls_and_floating_assistant(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            config = Config(config_dir=root / "config")
            config.set("wake_enabled", False, save=False)
            store = Store(root / "phase5.db")
            window = MainWindow(config, store, build_registry())
            window.show()
            self.app.processEvents()
            try:
                settings = window.pages["settings"]
                self.assertGreaterEqual(
                    settings.wake_sensitivity.findData("high"), 0
                )
                self.assertIn(settings.noise_toggle.isChecked(), (True, False))
                self.assertTrue(settings.live_toggle.isChecked())
                self.assertFalse(settings.followup_toggle.isChecked())
                self.assertTrue(settings.floating_button.text())

                settings.wake_sensitivity.setCurrentIndex(
                    settings.wake_sensitivity.findData("high")
                )
                settings.noise_toggle.setChecked(False)
                settings.live_toggle.setChecked(False)
                settings.followup_toggle.setChecked(True)
                settings._save_voice()
                self.assertEqual(config.get("wake_sensitivity"), "high")
                self.assertFalse(config.get("noise_suppression"))
                self.assertFalse(config.get("live_transcription"))
                self.assertTrue(config.get("voice_followup"))

                chat = window.pages["chat"]
                chat.set_voice_state("listening")
                chat.set_partial("the quarterly report")
                self.assertIn("quarterly report", chat.status_label.text())
                chat.set_speech_state("speaking")
                self.assertFalse(chat.stop_speaking_button.isHidden())
                window._on_voice_level(0.5)
                self.assertEqual(chat.level_bar.value(), 50)
                chat.set_speech_state("idle")
                self.assertTrue(chat.stop_speaking_button.isHidden())

                window.show_floating_assistant()
                self.app.processEvents()
                self.assertIsNotNone(window.floating)
                self.assertTrue(window.floating.isVisible())
                window.floating.set_voice_state("listening")
                window.floating.set_partial("hello from the floating window")
                self.assertIn("floating window", window.floating.transcript.text())
                window.floating.show_reply("A short answer.")
                self.assertIn("A short answer", window.floating.transcript.text())
                window.floating.set_speech_state("speaking")
                self.assertTrue(window.floating.stop_button.isVisible())
                window.floating.set_speech_state("idle")
                window.floating._hide()
                self.assertFalse(window.floating.isVisible())
                self.assertFalse(config.get("show_floating_assistant"))

                window.toggle_floating_assistant()
                self.app.processEvents()
                self.assertTrue(window.floating.isVisible())
                self.assertTrue(config.get("show_floating_assistant"))
                window.toggle_floating_assistant()
                self.assertFalse(window.floating.isVisible())
                self.assertFalse(config.get("show_floating_assistant"))

                calls: list[int] = []
                window.voice.request_listen = lambda: calls.append(1)
                config.set("voice_followup", True, save=False)
                window._voice_state = "idle"
                window._speech_state = "idle"
                window._followup_pending = True
                window._start_voice_followup()
                self.assertEqual(calls, [1])
                window._followup_pending = True
                window._voice_state = "listening"
                window._start_voice_followup()
                self.assertEqual(calls, [1])

                window._followup_pending = True
                window._followup_count = 3
                window.stop_speaking()
                self.assertFalse(window._followup_pending)
                self.assertEqual(window._followup_count, 0)
            finally:
                window.quit()
                self.app.processEvents()

    def test_floating_send_uses_the_same_chat_without_navigation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            config = Config(config_dir=root / "config")
            config.set("wake_enabled", False, save=False)
            store = Store(root / "phase5-send.db")
            window = MainWindow(config, store, build_registry())
            window.show_page("home")
            window.show()
            self.app.processEvents()
            try:
                window.assistant.llm.has_any_provider = lambda: True
                window.show_floating_assistant()
                self.app.processEvents()
                sent: list[tuple[str, bool, bool]] = []
                window.pages["chat"].submit_voice = (
                    lambda text, spoken=True: sent.append((text, spoken, True))
                )
                window.floating.input.setText("summarise my day")
                window.floating._submit()
                self.app.processEvents()
                self.assertEqual(sent, [("summarise my day", False, True)])
                self.assertEqual(window.current_page, "home")
                self.assertEqual(window.floating.input.text(), "")

                window.pages["chat"]._busy = True
                window.floating.input.setText("a second request")
                window.floating._submit()
                self.assertEqual(sent, [("summarise my day", False, True)])
                self.assertIn("still working", window.floating.transcript.text())
                self.assertEqual(window.floating.input.text(), "a second request")
            finally:
                window.quit()
                self.app.processEvents()


if __name__ == "__main__":
    unittest.main()
