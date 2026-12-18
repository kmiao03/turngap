"""The generic entry point takes a script, with no imports of either demo."""
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from tools.probe import run


class LauncherTests(unittest.TestCase):
    def test_trusted_script_is_scoped_to_one_child(self):
        fixture = """
import os, sys, pyaudio
from pathlib import Path

assert pyaudio.TURNGAP_VIRTUAL
assert sys.flags.isolated and sys.dont_write_bytecode
assert 'PROBE_TEST_SECRET' not in os.environ
assert Path.home() == Path.cwd() != Path(__file__).parent
assert sys.argv[1:] == ['test']
try:
    sys.audit('socket.connect', None, ('192.0.2.1', 1234))
except PermissionError:
    pass
else:
    raise AssertionError('Missing offline guard')
print('example-transcript')
os.chdir(Path(__file__).parent)
pa = pyaudio.PyAudio()
reader = pa.open(16000, 1, pyaudio.paInt16, input=True)
for i in range(20):
    reader.read(1024)
pa.open(8000, 1, pyaudio.paInt16, output=True).write(bytes([0, 32]))
pa.terminate()
"""
        before = sys.modules.get("pyaudio")
        with TemporaryDirectory() as root, patch.dict(os.environ, PROBE_TEST_SECRET="private"):
            path = Path(root) / "client.py"
            path.write_text(fixture, encoding="utf-8")
            row = run(path, root, ["test"])
            self.assertEqual(list(Path(root).iterdir()), [path])
            self.assertEqual(path.read_text(encoding="utf-8"), fixture)
        self.assertIs(sys.modules.get("pyaudio"), before)
        self.assertNotIn("example-transcript", json.dumps(row))
        self.assertNotIn("private", json.dumps(row))
        self.assertEqual(row["events"]["virtual_write"], row["events"]["virtual_signal"])
        self.assertEqual(row["virtual_audio"]["output_hz"], 8000)

    def test_no_trace_for_script_that_exits_before_signal(self):
        with TemporaryDirectory() as root:
            path = Path(root) / "incomplete.py"
            path.write_text("print('discard me')", encoding="utf-8")
            with self.assertRaisesRegex(RuntimeError, "No valid turn"):
                run(path, root)
