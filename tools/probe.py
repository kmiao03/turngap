"""Run one trusted Python audio scenario with synthetic input in a fresh process."""
import argparse
from contextlib import redirect_stderr, redirect_stdout
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import sysconfig
from tempfile import TemporaryDirectory


def offline_guard(event, args):
    # Detect common mistakes in a trusted fixture. Python hooks cannot sandbox native code.
    if event in {"socket.connect", "socket.bind", "socket.sendto", "socket.getaddrinfo"}:
        host = args[0] if event == "socket.getaddrinfo" else args[1][0]
        if host not in ("127.0.0.1", "::1"):
            raise PermissionError("Use a numeric loopback address for the offline peer")
    if event in {"subprocess.Popen", "os.system", "os.startfile", "os.exec", "os.posix_spawn"}:
        raise PermissionError("The offline probe does not launch child programs")
    if event == "import" and args[0].split(".")[0] in {
        "sounddevice", "soundcard", "_portaudio", "winsound", "pyaudiowpatch",
    }:
        raise ImportError("Only synthetic PyAudio is supported")


def child():
    # The parent gives us a clean working directory and isolated module search path.
    purelib, platlib, root, wav, script, *args = sys.argv[2:]
    sys.path.extend(dict.fromkeys((purelib, platlib)))
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from virtual_audio import Probe

    probe = Probe(wav or None)
    probe.install()
    sys.addaudithook(offline_guard)
    sys.path[:0] = [str(Path(script).parent), root]
    sys.argv = [script, *args]
    destination = Path.cwd() / "measurement.json"
    # Do not mix application logs, prompts or transcripts into the trace.
    with open(os.devnull, "w") as sink, redirect_stdout(sink), redirect_stderr(sink):
        try:
            runpy.run_path(script, run_name="__main__")
        except SystemExit as exc:
            if exc.code:
                raise RuntimeError("Scenario exited unsuccessfully") from None
        result = probe.result()
    with destination.open("x", encoding="utf-8") as f:
        json.dump(result, f)


def run(script, root, args=(), wav=None, *, debug=False):
    script = Path(script).resolve(strict=True)
    root = Path(root).resolve(strict=True)
    source = str(Path(wav).resolve(strict=True)) if wav else ""
    with TemporaryDirectory(prefix="turngap-") as home:
        env = {k: v for k, v in os.environ.items()
               if k.upper() in {"SYSTEMROOT", "WINDIR", "PATH"}}
        env.update(HOME=home, USERPROFILE=home, LOCALAPPDATA=home, APPDATA=home,
                   TMPDIR=home, TEMP=home, TMP=home, NO_PROXY="*", NETRC=os.devnull,
                   PYTHON_DOTENV_DISABLED="1")
        # A Windows venv launcher spawns another Python and may orphan it on timeout.
        # Start the actual interpreter without site hooks, using only this env's packages.
        python = getattr(sys, "_base_executable", sys.executable) if os.name == "nt" else sys.executable
        cmd = [python, "-I", "-B", "-S", str(Path(__file__).resolve()), "--child",
               sysconfig.get_path("purelib"), sysconfig.get_path("platlib"),
               str(root), source, str(script), *args]
        result = subprocess.run(cmd, cwd=home, env=env, timeout=90, stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL, stderr=None if debug else subprocess.DEVNULL)
        path = Path(home) / "measurement.json"
        if result.returncode or not path.is_file():
            raise RuntimeError("No valid turn. Use --debug locally to inspect the failure.")
        return json.loads(path.read_text(encoding="utf-8"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", help="Application import directory, defaults to the script directory")
    parser.add_argument("--wav", help="One synthetic utterance as a mono PCM16 WAV")
    parser.add_argument("--out", help="New trace path. Defaults to stdout.")
    parser.add_argument("--debug", action="store_true", help="Show child traceback locally on failure")
    parser.add_argument("script", type=Path, help="Trusted script that performs one blocking PyAudio turn")
    parser.add_argument("args", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    try:
        turn = run(args.script, args.root or args.script.parent, args.args, args.wav, debug=args.debug)
        trace = json.dumps({"version": 1, "synthetic": True, "turns": [turn]}, indent=2)
        if args.out:
            with open(args.out, "x", encoding="utf-8") as f:
                print(trace, file=f)
        else:
            print(trace)
    except (RuntimeError, OSError, subprocess.TimeoutExpired) as exc:
        parser.error("Scenario timed out" if isinstance(exc, subprocess.TimeoutExpired) else str(exc))


if __name__ == "__main__":
    if sys.argv[1:2] == ["--child"] and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode:
        child()
    else:
        main()
