"""Run the pinned offline clients and check recovery of an injected delay."""
import argparse
import json
from pathlib import Path
from statistics import median
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from probe import run

# The applications share one audio backend. Only their offline service fixtures differ.
CASES = {
    "amadeus": ("amadeus", 512, 44100, "float32", {
        "control": [],
        "slow-connect": ["--case", "slow-connect"],
        "slow-response": ["--case", "slow-response"],
    }),
    "gemini": ("gemini/quickstarts", 1024, 24000, "int16", {
        "control": [],
        "slow-response": ["--delay-ms", "150"],
    }),
}


def measure(app, local, repeat, out):
    directory, frames, rate, fmt, cases = CASES[app]
    rows = {case: [] for case in cases}
    for i in range(repeat):
        # Interleave controls and delays, rotating which goes first.
        order = list(cases)
        shift = i % len(order)
        for case in order[shift:] + order[:shift]:
            turn = run(HERE / f"{app}_demo.py", local / directory, cases[case], debug=True)
            info, t = turn["virtual_audio"], turn["events"]
            expected = (16000, frames, rate, fmt, rate * 40 // 1000)
            actual = tuple(info[k] for k in ("input_hz", "last_read_frames", "output_hz",
                                              "output_format", "silent_frames"))
            if actual != expected or not 0 < t["virtual_write"] < t["virtual_signal"]:
                raise RuntimeError(f"{app} {case} unexpected audio boundaries {turn}")
            print(f"{app:8} {case:13} {i+1:2}  {t['virtual_write']:8.3f} ms  "
                  f"{t['virtual_signal']:8.3f} ms", flush=True)
            rows[case].append({"id": f"{case}-{i+1}", **turn})
            # Leave completed turns inspectable even if the next client times out.
            trace = {"version": 1, "synthetic": True,
                     "turns": [item for group in rows.values() for item in group]}
            out.write_text(json.dumps(trace, indent=2) + "\n", encoding="utf-8")
    medians = {case: median(t["events"]["virtual_signal"] for t in group)
               for case, group in rows.items()}
    passed = True
    for case, value in medians.items():
        if case != "control":
            delta = value - medians["control"]
            print(f"{app} {case} median shift {delta:+.1f} ms (injected +150 ms)")
            passed &= abs(delta - 150) <= 40
    return passed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--local", type=Path, default=HERE.parent / "local")
    parser.add_argument("--app", choices=CASES)
    parser.add_argument("--repeat", type=int, default=3)
    parser.add_argument("--out", type=Path, required=True, help="New directory for the traces")
    options = parser.parse_args()
    if not 1 <= options.repeat <= 100:
        parser.error("Use 1–100 repetitions")
    options.out.mkdir(exist_ok=False, parents=True)
    print("Client   Case           N   First write   First signal")
    passed = True
    for app in ([options.app] if options.app else CASES):
        passed &= measure(app, options.local, options.repeat, options.out / f"{app}.json")
    if not passed:
        raise SystemExit("Delay outside ±40 ms smoke-test tolerance. Inspect the individual runs.")


if __name__ == "__main__":
    main()
