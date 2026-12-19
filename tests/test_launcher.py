"""Black-box tests of the downloadable archive. Never touch host audio or online services."""
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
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
        self.launch("--wait-exit", "--here", "--out", "test.json", "voice.py")
        self.assertTrue((self.root / "finished").exists())
        result = self.launch("--out", "test.json", "voice.py", success=False)
        self.assertIn("already exists", result.stderr)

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
