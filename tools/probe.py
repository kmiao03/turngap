"""Launch a trusted Python voice app with virtual PyAudio and measure one turn."""
import _thread
import argparse
from contextlib import redirect_stderr, redirect_stdout
from importlib.util import find_spec
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import sysconfig
from tempfile import TemporaryDirectory
from threading import Event, Thread
import time
import wave


def audio_guard(event, args):
    # Python hooks catch common mistakes in trusted apps. They cannot sandbox native code.
    if event in {"subprocess.Popen", "os.system", "os.startfile", "os.exec", "os.posix_spawn"}:
        raise PermissionError("Turngap only supports a single Python process")
    if event == "import" and args[0].split(".")[0] in {
        "sounddevice", "soundcard", "_portaudio", "winsound", "pyaudiowpatch",
    }:
        raise ImportError("Only synthetic PyAudio is supported")


def offline_guard(event, args):
    if event in {"socket.connect", "socket.bind", "socket.sendto", "socket.getaddrinfo"}:
        host = args[0] if event == "socket.getaddrinfo" else args[1][0]
        if host not in ("127.0.0.1", "::1"):
            raise PermissionError("Use a numeric loopback address for the offline peer")


def save(probe, destination):
    # Atomic handoff. Never include program output, exceptions or arguments.
    partial = destination.with_suffix(".part")
    partial.write_text(json.dumps(probe.result()), encoding="utf-8")
    partial.replace(destination)


def has_module_entry(target):
    if target.startswith("."):
        return False
    try:
        spec = find_spec(target)
        if spec and spec.submodule_search_locations is not None:
            spec = find_spec(target + ".__main__")
        return spec is not None
    except ModuleNotFoundError as exc:
        # A missing parent package differs from a missing dependency in its __init__.
        if exc.name and (target == exc.name or target.startswith(exc.name + ".")):
            return False
        raise


def child():
    directory, target, *args = sys.argv[2:]
    folder = Path(directory)
    cfg = json.loads((folder / "launch.json").read_text(encoding="utf-8"))
    sys.path.extend(cfg["packages"])
    sys.path.insert(0, str(Path(__file__).parent))
    from virtual_audio import Probe

    try:
        probe = Probe(cfg["wav"])
    except (OSError, EOFError, ValueError, RuntimeError, wave.Error):
        (folder / "invalid-wav").touch()
        return
    probe.install()
    sys.addaudithook(audio_guard)
    if not cfg["live"]:
        sys.addaudithook(offline_guard)
    sys.path[:0] = list(dict.fromkeys([cfg["root"]] if cfg["module"] else
                                      [str(Path(target).parent), cfg["root"]]))
    sys.argv = [target, *args]
    destination = folder / "measurement.json"
    finished = Event()

    def on_signal():
        probe.signal.wait()
        if finished.wait(0.15):
            return  # Let short programs finish normally.
        try:
            save(probe, destination)
        except RuntimeError:
            (folder / "ambiguous").touch()
        # Give asyncio and normal KeyboardInterrupt handlers time to unwind.
        if not finished.is_set():
            _thread.interrupt_main()

    watcher = Thread(target=on_signal, daemon=True)
    if cfg["first"]:
        watcher.start()
    with open(os.devnull, "w") as sink, redirect_stdout(sink), redirect_stderr(sink):
        try:
            if cfg["module"]:
                if not has_module_entry(target):
                    (folder / "missing-module").touch()
                    return
                runpy.run_module(target, run_name="__main__", alter_sys=True)
            else:
                runpy.run_path(target, run_name="__main__")
        except KeyboardInterrupt:
            if not (destination.exists() or (folder / "ambiguous").exists()):
                raise
        except SystemExit as exc:
            if exc.code:
                raise RuntimeError("Application exited unsuccessfully") from None
        finally:
            finished.set()
    if cfg["first"] and probe.signal.is_set():
        watcher.join()
    if not destination.exists():
        if probe.invalid:
            (folder / "ambiguous").touch()
        elif probe.read_ns is None:
            (folder / "no-input").touch()
        elif probe.reader.cursor < probe.reader.active_end:
            (folder / "partial-input").touch()
        elif probe.signal_ns is None:
            (folder / "no-output").touch()
        else:
            try:
                save(probe, destination)
            except RuntimeError:
                (folder / "ambiguous").touch()
                raise


def wait_for_turn(process, folder, timeout, first):
    """Return True only if we had to stop the child after its shutdown grace period."""
    deadline = time.monotonic() + timeout
    while process.poll() is None:
        if first and ((folder / "measurement.json").exists() or (folder / "ambiguous").exists()):
            try:
                process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                # Only this disposable child. Never attach to a running application.
                process.kill()
                process.wait()
                print("Turngap stopped the test process after the shutdown grace period.", file=sys.stderr)
                return True
            break
        if time.monotonic() >= deadline:
            raise RuntimeError("No complete turn before timeout. Check that the app starts listening.")
        time.sleep(0.05)
    return False


def run(script, root, args=(), wav=None, *, debug=False, module=False, first=False,
        timeout=90, live=False, pass_env=(), here=False, hello=False):
    target = str(script) if module else str(Path(script).resolve(strict=True))
    root = Path(root).resolve(strict=True)
    source = str(Path(wav).absolute()) if wav is not None else None
    with TemporaryDirectory(prefix="turngap-") as directory:
        folder = Path(directory)
        home = folder / "work"
        home.mkdir()
        launcher = Path(__file__).resolve()
        if launcher.name == "__main__.py":  # self-contained turngap.pyz
            launcher = launcher.parent
            if hello:
                from zipfile import ZipFile
                with ZipFile(launcher) as bundle:
                    (folder / "hello.wav").write_bytes(bundle.read("hello.wav"))
                source = str(folder / "hello.wav")
        elif hello:
            source = str(launcher.parents[1] / "examples" / "hello.wav")
        if live:
            env = os.environ.copy()
        else:
            env = {k: v for k, v in os.environ.items() if k.upper() in {"SYSTEMROOT", "WINDIR", "PATH"}}
            for key in pass_env:
                if key not in os.environ:
                    raise RuntimeError("An environment variable requested via --pass-env is missing")
                env[key] = os.environ[key]
            env.update(HOME=str(home), USERPROFILE=str(home), LOCALAPPDATA=str(home), APPDATA=str(home),
                       TMPDIR=str(home), TEMP=str(home), TMP=str(home), NO_PROXY="*", NETRC=os.devnull,
                       PYTHON_DOTENV_DISABLED="1")
        cfg = dict(root=str(root), wav=source, module=module, first=first, live=live,
                   packages=list(dict.fromkeys(sysconfig.get_path(k) for k in ("purelib", "platlib"))))
        (folder / "launch.json").write_text(json.dumps(cfg), encoding="utf-8")
        # Start the interpreter directly. A Windows venv launcher can orphan its worker on timeout.
        python = getattr(sys, "_base_executable", sys.executable) if os.name == "nt" else sys.executable
        cmd = [python, "-I", "-B", "-S", "-X", "utf8", str(launcher), "--child", directory, target, *args]
        with subprocess.Popen(cmd, cwd=None if live or here else home, env=env, stdin=subprocess.DEVNULL,
                              stdout=subprocess.DEVNULL, stderr=None if debug else subprocess.DEVNULL) as proc:
            try:
                forced_stop = wait_for_turn(proc, folder, timeout, first)
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()
        path = folder / "measurement.json"
        if not path.is_file():
            for marker, reason in (("invalid-wav", "Invalid WAV. Check the path and use synthetic mono PCM16 at 8-96 kHz "
                                                   "with signal above 1% and at most 10 seconds."),
                                   ("missing-module", "Entry module not found. Check -m and --root."),
                                   ("no-input", "No active virtual microphone read."),
                                   ("partial-input", "Input stopped before the synthetic utterance finished."),
                                   ("no-output", "No output block with signal."),
                                   ("ambiguous", "Incomplete, mixed or overlapping audio.")):
                if (folder / marker).exists():
                    raise RuntimeError("No valid turn. " + reason)
            raise RuntimeError("No valid turn. Use --debug locally to inspect the application failure.")
        if proc.returncode and not forced_stop:
            raise RuntimeError("No valid turn. The application exited unsuccessfully after the first signal.")
        return json.loads(path.read_text(encoding="utf-8"))


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--demo", action="store_true", help="Measure two offline turns with different silent lead-ins")
    parser.add_argument("--root", help="Extra application import directory")
    stimulus = parser.add_mutually_exclusive_group()
    stimulus.add_argument("--wav", help="Replace the bundled 'Hello there' with a synthetic mono PCM16 WAV")
    stimulus.add_argument("--tone", action="store_true", help="Play the activity test tone instead of speech")
    parser.add_argument("--out", help="New trace path. Defaults to stdout.")
    parser.add_argument("--debug", action="store_true", help="Show child tracebacks locally")
    parser.add_argument("--timeout", type=int, default=90, help="Deadline in seconds (default 90)")
    parser.add_argument("--wait-exit", action="store_true", help="Let the script finish after the signal")
    parser.add_argument("--here", action="store_true", help="Use current working directory instead of temporary storage")
    parser.add_argument("--pass-env", action="append", default=[], metavar="NAME",
                        help="Forward one named environment variable to an offline client")
    parser.add_argument("--live", action="store_true",
                        help="Use current directory, environment and network. The app may send data and incur charges.")
    parser.add_argument("-m", "--module", action="store_true", help="Launch a module as in python -m")
    # Keep the target in REMAINDER so argparse preserves a literal '--' after it.
    parser.add_argument("app", nargs=argparse.REMAINDER, metavar="target [args ...]",
                        help="Python script or module name and its arguments")
    args = parser.parse_args()
    if args.app[:1] == ["--"]:
        args.app.pop(0)  # Only a separator before the target belongs to Turngap.
    if args.demo:
        if (args.app or args.module or args.live or args.pass_env or args.here
                or args.wav is not None or args.tone or args.root is not None or args.wait_exit):
            parser.error("--demo uses a bundled offline client. Only --out, --timeout and --debug are supported.")
    elif not args.app or not args.app[0]:
        parser.error("Provide a Python script, a module with -m, or --demo.")
    elif not args.module and not Path(args.app[0]).is_file():
        parser.error("Entry script not found. Check the path from the current directory.")
    elif args.root is not None and (not args.root or not Path(args.root).is_dir()):
        parser.error("Choose an existing directory for --root.")
    if args.timeout <= 0:
        parser.error("Use a positive deadline")
    if args.out is not None:
        if not args.out or not Path(args.out).parent.is_dir():
            parser.error("Choose an output file in an existing directory.")
        if os.path.lexists(args.out):
            parser.error("Output already exists. Choose a new file.")
    if args.live:
        print("Live mode uses the app's normal environment and network. The app may send data and incur charges.",
              file=sys.stderr)
    try:
        if args.demo:
            turns = []
            for name, wait, silence in (("late-output", 400, 40), ("early-silence", 80, 360)):
                turn = run("demo_client", Path(__file__).resolve().parent, [str(wait), str(silence)],
                           module=True, hello=True, first=True, timeout=args.timeout, debug=args.debug)
                turns.append({"id": name, **turn})
        else:
            target, *app_args = args.app
            root = args.root or (Path.cwd() if args.module else Path(target).parent)
            turns = [run(target, root, app_args, args.wav, debug=args.debug, module=args.module,
                         first=not args.wait_exit, timeout=args.timeout, live=args.live, pass_env=args.pass_env,
                         here=args.here, hello=not args.tone and args.wav is None)]
        trace = json.dumps({"version": 1, "synthetic": True, "turns": turns}, indent=2)
        if args.out:
            with open(args.out, "x", encoding="utf-8") as f:
                print(trace, file=f)
            for i, turn in enumerate(turns, 1):
                label = f"Turn {i:02d}   " if args.demo else ""
                print(f"{label}First output {turn['events']['virtual_write']:.1f} ms   "
                      f"First signal {turn['events']['virtual_signal']:.1f} ms")
            print("Saved trace.")
        else:
            print(trace)
    except OSError:
        parser.error("Could not launch the client or save the trace. Check file paths and permissions.")
    except RuntimeError as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    if sys.argv[1:2] == ["--child"] and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode:
        child()
    else:
        main()
