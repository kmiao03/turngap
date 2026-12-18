# Turngap

**Where did the pause go?** Compare voice turns in a local timeline, from the end of speech or a chat request to the last event your app actually measured.

[**Download turngap.html**](https://github.com/kmiao03/turngap/raw/refs/heads/main/turngap.html) and open it in a browser. If GitHub shows the [source](turngap.html), use **Download raw file**. The file works offline without an install, microphone, API key or server.

![Turngap replaying three Amadeus turns, then showing two equal synthetic delays with different causes](docs/demo.gif)

## Try it in 20 seconds

1. Press **Replay**. In the [public Amadeus benchmark](examples/amadeus-fish.json), Turn 01 waited **527 ms** after the sentence was ready before starting TTS. The other turns waited about **4 ms**. Select the orange segment to compare.
2. Open **Delay lab** and uncheck **Show network events**. Both simulated turns take **360 ms**.
3. Check it again. The extra **200 ms** appears during connection in A and after text submission in B. Move the slider to change the delay.

The replay animates timestamps. It contains no audio. The benchmark ends at the call to write the first non-silent buffer. Actual audible onset and input ASR remain unknown.

## Launch your Python voice app

If you normally run `python app.py`, download [**turngap.pyz**](https://github.com/kmiao03/turngap/raw/refs/heads/main/turngap.pyz) and run this in the same Python environment.

```sh
python turngap.pyz --out turn.json app.py
```

Turngap feeds a synthetic **“Hello there”** into the app's PyAudio input, measures the first output block and the first block with signal, then stops the test process. Open `turn.json` in the viewer. No application edits, Turngap installation, virtual audio driver or recording needed.

This works for trusted single-process clients that start listening on launch and use blocking mono PyAudio for input and output. The default run uses a temporary working directory, a reduced environment and loopback-only Python networking. **Cloud clients need explicit opt-in.** `--live` gives the app its usual working directory, credentials and network access. It can send data and incur charges.

[Launch options and tested clients](docs/pyaudio.md) · [Amadeus traces](examples/pyaudio-amadeus.json) · [Gemini traces](examples/pyaudio-gemini.json)

## Inspect your own turn

Drop a file onto the window, or choose **Open trace** and paste this synthetic example.

```json
{
  "version": 1,
  "synthetic": true,
  "turns": [{
    "events": {
      "speech_end": 0,
      "asr_final": 170,
      "llm_request": 210,
      "first_token": 480,
      "tts_start": 755,
      "audio_ready": 1090,
      "playback_marker": 1140
    }
  }]
}
```

Use **elapsed milliseconds from a single clock**. Omit events you didn't observe. A gap covers all work between its endpoints. Turngap cannot separate hidden steps.

- **Copy report** gives you the selected turn in plain text for a bug report.
- **Export** saves numbered turns and timestamps, dropping source IDs and free text. Review timings before sharing.
- **Open trace** also accepts Amadeus Fish benchmark JSON and [first-sentence log markers](examples/amadeus-markers.txt).

[Record a trace and check event meanings](docs/traces.md) · [Amadeus, Pipecat and LiveKit examples](docs/integrations.md)

## Develop

Use Node.js 22+ for the viewer. The optional audio tests use Python 3.12 and its standard library. Run these from the repository root.

```sh
node tools/build.js
node --test "tests/*.test.js"
python -B -m unittest discover -s tests
node tools/experiment.js --delay 200 --out synthetic.json
```

Edit `src/` and regenerate the checked-in `turngap.html`. Rebuild the launcher with `python tools/build_probe.py` after editing its Python sources. The experiment runs on a virtual clock. Add `--coarse` to remove its intermediate observations. For the optional offline UI check, run `node tools/check-browser.js` with Playwright available and Chrome installed.

The [sample](examples/amadeus-fish.json) contains only the dated clock description and three timing rows extracted from [Code-Amadeus/Amadeus](https://github.com/Code-Amadeus/Amadeus/blob/e27f274ce9394cac4234335c5ec516ced0dcdbe0/docs/fish_audio_benchmark_2026-09-17.json#L354-L393). Turngap is an independent project.
