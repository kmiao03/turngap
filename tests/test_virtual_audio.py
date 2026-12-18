"""Exercise the blocking virtual endpoints without hardware or wall-clock waits."""
from array import array
from pathlib import Path
import struct
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import wave

from tools import virtual_audio as va


class Clock:
    ns = 0

    def sleep(self, seconds):
        self.ns += round(seconds * 1_000_000_000)


class VirtualAudioTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.probe = va.Probe(clock=lambda: self.clock.ns, sleep=self.clock.sleep)
        self.enterContext(patch.dict(sys.modules))
        self.probe.install()
        import pyaudio

        self.assertTrue(pyaudio.TURNGAP_VIRTUAL)
        self.owner = pyaudio.PyAudio()
        self.addCleanup(self.owner.terminate)

    def reader(self):
        return self.owner.open(rate=self.probe.rate, channels=1, format=va.paInt16, input=True)

    def writer(self, fmt=va.paInt16):
        return self.owner.open(rate=24000, channels=1, format=fmt, output=True)

    def finish_input(self):
        reader = self.reader()
        reader.read(len(self.probe.fixture) // 2)
        return reader

    def test_read_completion_and_write_acceptance_are_distinct(self):
        # A separate calibration stream consumes only the initial quiet prefix.
        self.assertEqual(self.reader().read(160), bytes(320))
        self.assertEqual(self.clock.ns, 10_000_000)
        reader = self.finish_input()
        self.assertEqual(self.clock.ns, 1_210_000_000)
        self.assertEqual(reader.read(160), bytes(320))  # trailing silence
        writer = self.writer()
        writer.write(bytes(480))  # 10 ms at 24 kHz
        self.assertFalse(self.probe.signal.is_set())
        writer.write(array("h", [0, 0, -2000] + [0] * 237))
        self.assertTrue(self.probe.signal.is_set())
        self.assertEqual(self.clock.ns, 1_240_000_000)
        row = self.probe.result()
        self.assertEqual(row["events"], {
            "last_active_read": 0, "virtual_write": 10, "virtual_signal": 20,
        })
        self.assertEqual(row["virtual_audio"]["silent_frames"], 240)
        self.assertEqual(row["virtual_audio"]["offset_in_signal_block"], 2)
        self.assertEqual(row["virtual_audio"]["output_format"], "int16")

    def test_float_signal_in_first_block_has_an_offset_but_no_extra_wait(self):
        self.finish_input()
        self.writer(va.paFloat32).write(array("f", [0.001, -0.25]))
        row = self.probe.result()
        self.assertEqual(row["events"]["virtual_signal"], 0)
        self.assertEqual(row["virtual_audio"]["offset_in_signal_block"], 1)
        self.assertEqual(row["virtual_audio"]["output_format"], "float32")

    def test_corrupt_frames_are_rejected_before_acceptance(self):
        self.finish_input()
        writer = self.writer(va.paFloat32)
        for invalid in (float("nan"), float("inf"), -float("inf")):
            with self.assertRaises(ValueError):
                writer.write(array("f", [0.25, invalid]))
        with self.assertRaises(ValueError):
            writer.write(b"\0")
        self.assertFalse(self.probe.signal.is_set())

    def test_no_active_input_or_silent_only_response_is_incomplete(self):
        with self.assertRaises(RuntimeError):
            self.probe.result()
        self.finish_input()
        self.writer().write(bytes(480))
        with self.assertRaises(RuntimeError):
            self.probe.result()

    def test_overlapping_response_is_ambiguous(self):
        reader = self.reader()
        reader.read(self.probe.rate * 3 // 4)
        self.writer().write(array("h", [1000]))
        reader.read(self.probe.rate)
        with self.assertRaises(RuntimeError):
            self.probe.result()

    def test_mixed_output_streams_are_ambiguous(self):
        self.finish_input()
        self.writer().write(bytes(480))
        self.writer().write(array("h", [1000]))
        with self.assertRaises(RuntimeError):
            self.probe.result()

    def test_install_does_not_replace_existing_audio_modules(self):
        for name in ("pyaudio", "_portaudio", "pyaudio._portaudio"):
            with self.subTest(name=name), patch.dict(sys.modules):
                sys.modules.pop("pyaudio")
                sys.modules[name] = sentinel = object()
                with self.assertRaises(RuntimeError):
                    self.probe.install()
                self.assertIs(sys.modules[name], sentinel)

    def test_unsupported_streams_do_not_fall_back_to_a_real_device(self):
        valid = dict(rate=self.probe.rate, channels=1, format=va.paInt16, input=True)
        for settings in (dict(channels=2), dict(output=True), dict(stream_callback=object()),
                         dict(rate=44100), dict(format=va.paFloat32), dict(input_device_index=3)):
            with self.subTest(settings=settings), self.assertRaises((ValueError, OSError)):
                self.owner.open(**(valid | settings))

    def test_custom_wave_requires_mono_signal(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "test.wav"
            for channels, value in [(1, 1200), (1, 0), (2, 1200)]:
                with wave.open(str(path), "wb") as wav:
                    wav.setparams((channels, 2, 8000, 0, "NONE", ""))
                    wav.writeframes(struct.pack("<hh", 0, value))
                if channels == 1 and value:
                    rate, pcm = va.stimulus(path)
                    self.assertEqual(rate, 8000)
                    self.assertEqual(va.first_signal(pcm, va.paInt16), 4001)
                else:
                    with self.assertRaises(ValueError):
                        va.stimulus(path)
