# Turngap

Turngap is a local latency debugger for voice apps. It measures **when your app first writes audio** and **when it first writes a non-silent block**. Compare the two in an offline viewer or open a timing trace you already have.

[**Download Turngap (.zip)**](https://github.com/kmiao03/turngap/archive/refs/heads/main.zip) · [Python launcher only](https://github.com/kmiao03/turngap/raw/refs/heads/main/turngap.pyz) · [Compatibility](docs/pyaudio.md)

![Turngap replays two replies. Turn 01 waits 402 ms before its first write. Turn 02 writes after 81 ms, then takes another 360 ms to send a block with signal.](docs/demo.gif)

In this demo, Turn 02 writes its first block **321 ms earlier** than Turn 01. Its first non-silent block arrives just **2 ms earlier**. If your dashboard stops the clock at the first write, it misses the silence.

## Try it in 10 seconds

Extract the [ZIP](https://github.com/kmiao03/turngap/archive/refs/heads/main.zip) and double-click **`turngap.html`**. No installation or server needed. For just the viewer, right-click [this file](https://github.com/kmiao03/turngap/raw/refs/heads/main/turngap.html) and choose **Save link as**.

1. Click **Replay** to watch the two turns line up.
2. Select the pink segment in **Turn 02** to compare time spent waiting for signal.
3. Open **Benchmark** for an example from a real app. In the [Amadeus trace](examples/amadeus-fish.json), one turn waited 527 ms between sentence readiness and starting text-to-speech. The others waited about 4 ms.

The viewer replays timing data only. It runs offline, makes no network requests and plays no sound.

## Measure a turn

Use [`turngap.pyz`](https://github.com/kmiao03/turngap/raw/refs/heads/main/turngap.pyz) with Python 3.12. The launcher needs no extra packages. Try the bundled client first, even if you don't have a voice app.

```sh
python turngap.pyz --demo --out demo.json
```

Drop `demo.json` into the viewer. The command runs two synthetic turns on your machine, so the numbers will vary slightly.

To test your own app, add Turngap to its usual launch command. For example, `python app.py` becomes

```sh
python turngap.pyz --out turn.json app.py
```

Turngap supplies a synthetic “Hello there” through a virtual microphone inside the test process. It measures output in memory and stops the process after the first signal. Open `turn.json` to inspect it. No app edits or virtual audio drivers are needed.

**Works with** trusted, single-process Python clients that start listening on launch and use blocking mono PyAudio for input and output. The app still needs its own dependencies and a working way to generate a reply. Clients that wait for a button press or a separate server command need a trigger.

**Privacy** · By default, the launcher uses a temporary working directory, a reduced environment and Python network guards that allow numeric loopback addresses. These safeguards cannot sandbox untrusted code. The optional `--live` flag gives the app its normal environment, working directory and network access. It can use credentials, send data and incur charges.

## What the timing tells you

| Observation | Where to look next |
| --- | --- |
| Long wait before the first write | Add timestamps around speech recognition, model response and synthesis. |
| Early write, late signal | Inspect leading silence, buffering and gaps between writes. |
| Both writes are early, but the reply sounds late | Check the playback path. Turngap has no acoustic measurement. |

The launcher measures from the last active input block to the first output block with a sample above 1% of full scale. A chime can count as signal. The launcher cannot identify speech or infer internal stages from audio alone.

Already have timestamps? **Open trace** accepts [Turngap JSON](docs/traces.md), the Amadeus Fish benchmark and [Amadeus latency markers](examples/amadeus-markers.txt). **Copy report** gives you a short summary for a bug report. **Export** keeps numbered turns and timings, dropping source IDs and free text.

- [Launcher options, tested clients and delay experiments](docs/pyaudio.md)
- [Trace format and event definitions](docs/traces.md)
- [Amadeus, Pipecat and LiveKit examples](docs/integrations.md)

## Development

Run the tests from the repository root with Node.js 22+ and Python 3.12.

```sh
node --test "tests/*.test.js"
python -B -m unittest discover -s tests
```

After editing the sources, rebuild the checked-in viewer with `node tools/build.js` and the launcher with `python tools/build_probe.py`. The optional `node tools/check-browser.js` uses Playwright and Chrome. `node tools/record-demo.js` also uses Sharp to record the README GIF.

## License and credits

Turngap is [MIT licensed](LICENSE). The [synthetic phrase](examples/hello.wav) was generated with [eSpeak NG](https://github.com/espeak-ng/espeak-ng). The benchmark uses three published timing rows from [Code-Amadeus/Amadeus](https://github.com/Code-Amadeus/Amadeus/blob/e27f274ce9394cac4234335c5ec516ced0dcdbe0/docs/fish_audio_benchmark_2026-09-17.json#L354-L393). Turngap is an independent project.
