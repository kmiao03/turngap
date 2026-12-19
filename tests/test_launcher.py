"""Black-box tests of the downloadable archive. Never touch host audio or online services."""
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
import wave
from zipfile import ZipFile

from tools.build_probe import build

BUNDLE = Path(__file__).resolve().parents[1] / "turngap.pyz"
CLIENT = """
import os, sys, time, importlib.util
assert importlib.util.find_spec('pyaudio') is not None
import pyaudio
if not getattr(pyaudio, 'TURNGAP_VIRTUAL', False):
    raise RuntimeError('Missing virtual devices')
pa = pyaudio.PyAudio()
speaker = pa.open(24000, 1, pyaudio.paInt16, output=True)
"""
TURN = """
speaker.write(bytes(480))  # Silent output during warmup.
mic = pa.open(16000, 1, pyaudio.paInt16, input=True)
audio = mic.read(24000)
assert any(audio)
speaker.write(bytes(960))
speaker.write(bytes([0, 64]))
"""


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def launch(self, *args, success=True):
        env = {k: v for k, v in os.environ.items() if k.upper() in {"SYSTEMROOT", "WINDIR", "PATH"}}
        env.update(HOME=str(self.root), USERPROFILE=str(self.root), DEMO_PEER="stub", EXCLUDED="private")
        result = subprocess.run([sys.executable, "-I", "-B", str(BUNDLE), *args], cwd=self.root,
                                env=env, timeout=18, capture_output=True, text=True)
        self.assertEqual(result.returncode == 0, success, result.stderr)
        self.assertNotIn("private", result.stdout + result.stderr)
        return result

    def test_bundle_contains_only_source_and_synthetic_speech(self):
        self.assertEqual(BUNDLE.read_bytes(), build(), "Run python tools/build_probe.py")
        with ZipFile(BUNDLE) as z:
            self.assertEqual(set(z.namelist()), {"__main__.py", "virtual_audio.py", "demo_client.py", "hello.wav"})

    def test_demo_measures_each_silent_block_through_the_virtual_device(self):
        result = self.launch("--demo", "--out", "demo.json")
        trace = json.loads((self.root / "demo.json").read_text())
        self.assertTrue(trace["synthetic"])
        self.assertEqual([row["id"] for row in trace["turns"]], ["late-output", "early-silence"])
        for turn, wait, silence in zip(trace["turns"], (400, 80), (40, 360)):
            events, info = turn["events"], turn["virtual_audio"]
            self.assertEqual(info["silent_frames"], silence * info["output_hz"] // 1000)
            self.assertEqual(events["last_active_read"], 0)
            # Scheduling can stretch a blocking call. Do not assert an upper bound.
            self.assertGreaterEqual(events["virtual_write"], wait - 1)
            self.assertGreaterEqual(events["virtual_signal"] - events["virtual_write"], silence - 1)
            self.assertIn(f"{events['virtual_signal']:.1f} ms", result.stdout)

    def test_demo_refuses_application_options_and_extra_targets(self):
        for flags in (["--live"], ["--pass-env", "DEMO_PEER"], ["--here"], ["--tone"], ["app.py"]):
            with self.subTest(flags=flags):
                result = self.launch("--demo", *flags, success=False)
                self.assertIn("bundled offline client", result.stderr)

    def test_live_mode_requires_explicit_option(self):
        result = self.launch("--liv", "app.py", success=False)
        self.assertNotIn("Live mode uses", result.stderr)
        self.assertIn("unrecognized arguments", result.stderr)

    def test_only_the_separator_before_the_target_belongs_to_turngap(self):
        client = CLIENT + """
assert sys.argv[1:] == ['--', '--here', '--timeout', 'voice name', '--']
assert not os.path.exists('voice.py')
""" + TURN
        (self.root / "voice.py").write_text(client)
        (self.root / "-voice.py").write_text(client)
        for target in (["voice.py"], ["-m", "voice"], ["--", "-voice.py"]):
            with self.subTest(target=target):
                self.launch("--timeout", "8", *target, "--", "--here", "--timeout", "voice name", "--")

    def test_direct_module_has_ordinary_arguments_and_stops_on_first_signal(self):
        package = self.root / "example"
        package.mkdir()
        (package / "__init__.py").write_text("VALUE = 42\n")
        (package / "__main__.py").write_text(CLIENT + """
from . import VALUE
assert __name__ == '__main__' and VALUE == 42
assert sys.argv[1:] == ['--voice', 'voice name']
assert os.environ['DEMO_PEER'] == 'stub' and 'EXCLUDED' not in os.environ
print('private')
""" + TURN + """
try:
    while True:
        time.sleep(0.01)
finally:
    pa.terminate()
""")
        result = self.launch("--pass-env", "DEMO_PEER", "--timeout", "8", "-m", "example",
                             "--voice", "voice name")
        turn = json.loads(result.stdout)["turns"][0]
        self.assertEqual(turn["virtual_audio"]["silent_frames"], 480)
        self.assertLess(turn["events"]["virtual_write"], turn["events"]["virtual_signal"])
        self.assertFalse((package / "__pycache__").exists())
        self.assertNotIn("stopped the test process", result.stderr)

    def test_live_flag_preserves_only_this_synthetic_test_environment(self):
        (self.root / "voice.py").write_text(CLIENT + """
assert os.environ['EXCLUDED'] == 'private'
assert os.path.isfile('voice.py')
""" + TURN)
        result = self.launch("--live", "--out", "test.json", "voice.py")
        self.assertIn("network", result.stderr)
        self.assertTrue(json.loads((self.root / "test.json").read_text())["synthetic"])

    def test_wait_exit_captures_cleanup_and_respects_output_collision(self):
        (self.root / "voice.py").write_text(CLIENT + TURN + """
time.sleep(0.3)
from pathlib import Path
Path('finished').touch()
""")
        result = self.launch("--wait-exit", "--here", "--out", "测试.json", "voice.py")
        self.assertTrue(result.stdout.isascii())  # Windows pipes may use cp1252.
        self.assertTrue(json.loads((self.root / "测试.json").read_text())["synthetic"])
        self.assertTrue((self.root / "finished").exists())
        result = self.launch("--out", "测试.json", "voice.py", success=False)
        self.assertIn("already exists", result.stderr)

    def test_bad_output_parent_prevents_client_start(self):
        (self.root / "voice.py").write_text("from pathlib import Path\nPath('started').touch()\n")
        for path in ("missing/trace.json", "voice.py/trace.json"):
            result = self.launch("--here", "--out", path, "voice.py", success=False)
            self.assertIn("existing directory", result.stderr)
            self.assertFalse((self.root / "started").exists())

    def test_invalid_launch_paths_are_private_and_prevent_start(self):
        (self.root / "voice.py").write_text("from pathlib import Path\nPath('started').touch()\n")
        for args, reason in [
            (["private.py"], "Entry script not found"),
            (["--root", "private", "-m", "voice"], "existing directory for --root"),
            (["--root", "voice.py", "voice.py"], "existing directory for --root"),
        ]:
            result = self.launch("--here", *args, success=False)
            self.assertIn(reason, result.stderr)
            self.assertNotIn(str(self.root), result.stderr)
            self.assertFalse((self.root / "started").exists())

    def test_invalid_stimulus_and_missing_module_do_not_expose_argument_values(self):
        (self.root / "voice.py").write_text("raise RuntimeError('private')\n")
        (self.root / "broken.wav").write_bytes(b"private")
        with wave.open(str(self.root / "silent.wav"), "wb") as wav:
            wav.setparams((1, 2, 16000, 0, "NONE", ""))
            wav.writeframes(bytes(320))
        for path in ("private.wav", "broken.wav", "silent.wav"):
            result = self.launch("--wav", path, "voice.py", success=False)
            self.assertIn("Invalid WAV", result.stderr)
        for module in ("private_missing", "private_missing.voice"):
            result = self.launch("-m", module, success=False)
            self.assertIn("Entry module not found", result.stderr)
            self.assertIn("--root", result.stderr)

    def test_partial_input_differs_from_silent_reply(self):
        for frames, reason in ((12000, "utterance finished"), (24000, "No output block with signal")):
            (self.root / "voice.py").write_text(CLIENT + f"""
mic = pa.open(16000, 1, pyaudio.paInt16, input=True)
mic.read({frames})
speaker.write(bytes(960))
""")
            result = self.launch("voice.py", success=False)
            self.assertIn(reason, result.stderr)

    def test_shutdown_failure_after_signal_discards_trace(self):
        (self.root / "voice.py").write_text(CLIENT + TURN + """
try:
    while True:
        time.sleep(0.01)
except KeyboardInterrupt:
    raise SystemExit('private')
""")
        result = self.launch("--out", "trace.json", "voice.py", success=False)
        self.assertIn("exited unsuccessfully after the first signal", result.stderr)
        self.assertFalse((self.root / "trace.json").exists())

    def test_forced_stop_after_grace_period_keeps_trace(self):
        (self.root / "voice.py").write_text(CLIENT + TURN + """
try:
    time.sleep(15)
except KeyboardInterrupt:
    time.sleep(15)
""")
        result = self.launch("--timeout", "8", "voice.py")
        self.assertIn("stopped the test process", result.stderr)
        self.assertTrue(json.loads(result.stdout)["turns"])

    def test_no_result_for_greeting_before_input(self):
        (self.root / "voice.py").write_text(CLIENT + "speaker.write(bytes([0, 64]))\n")
        result = self.launch("--out", "test.json", "voice.py", success=False)
        self.assertIn("overlapping", result.stderr)
        self.assertFalse((self.root / "test.json").exists())

    def test_timeout_does_not_invent_a_turn(self):
        (self.root / "voice.py").write_text("import time\ntime.sleep(15)\n")
        result = self.launch("--timeout", "1", "voice.py", success=False)
        self.assertIn("timeout", result.stderr)
        self.assertEqual(result.stdout, "")
