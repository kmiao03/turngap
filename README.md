# Turngap

**Is your voice app slow to reply, or is it sending silence first?**

Turngap is a local latency debugger for [Python voice apps that use PyAudio](#test-your-app). It feeds your app synthetic speech and times **the first audio block** and **the first block with sound**. No microphone, driver installation or code changes required.

| I want to… | Start here |
| --- | --- |
| See the demo | [Download the ZIP](https://github.com/kmiao03/turngap/archive/refs/heads/main.zip), extract it and open **`turngap.html`**. No install. |
| Test my PyAudio app | [Launch your app](#test-your-app) with `python turngap.pyz --out turn.json app.py`. |
| Inspect Amadeus | Select **Benchmark** in the viewer or [run the offline experiment](docs/pyaudio.md#amadeus-with-local-service-fixtures). |
| Have my coding agent do it | [Copy this prompt](#ask-your-coding-agent) or give it [AGENTS.md](AGENTS.md). |

## Why measure twice?

The demo app wrote its first block **321 ms earlier** on the second turn. But it sent 360 ms of silence first. The first block with sound arrived only **2 ms earlier**. Run the same test before and after a change to see how much waiting you actually removed.

![Turngap compares two replies. The first waits 402 ms before writing audio. The second writes after 81 ms but sends silence first.](docs/demo.gif)

Click **Replay**, then select the pink bar in Turn 02. The viewer replays timing only. You won’t hear sound.

| What you see | What to check next |
| --- | --- |
| Long wait before the first write (blue) | Time speech recognition, model response and text-to-speech separately. |
| Long wait for signal after the first write (pink) | Check for leading silence, buffering or gaps between writes. |
| Both bars are short, but the reply sounds late | Check **Leading quiet audio** inside the first block, then the playback device. Turngap can’t tell when you heard the reply. |

## Run it yourself

From the extracted folder, use Python 3.12 to run the bundled demo. It needs no packages, API key or voice app.

```sh
python turngap.pyz --demo --out demo.json
```

Drop `demo.json` into `turngap.html` to see your own timings. Use a fresh filename for each run.

### Test your app

Put [`turngap.pyz`](https://github.com/kmiao03/turngap/raw/refs/heads/main/turngap.pyz) beside `app.py`. In your app’s usual Python environment, change `python app.py` to

```sh
python turngap.pyz --out turn.json app.py
```

Open `turn.json` in the viewer. Turngap supplies a synthetic “Hello there” and stops the test process after the first output signal. A chime can count as signal, so check that the app actually replied.

**Supported apps** run in one Python process, start listening on launch and use blocking mono PyAudio for input and output. Your app still needs its own dependencies and a way to reply. For apps that need a trigger, such as Amadeus, [inspect a trace](#already-have-a-trace) or use a [controlled test](docs/pyaudio.md#amadeus-with-local-service-fixtures).

The clock starts at the last active input read. The first output block with a sample above 1% of full scale counts as signal. A single block can start with quiet samples, so check **Leading quiet audio** even when the pink bar is zero. [How the launcher works](docs/pyaudio.md#what-counts-as-a-turn).

**Use trusted test apps.** The default run uses a temporary working directory, a reduced environment and Python network guards that allow loopback. These guards cannot sandbox arbitrary code. The optional `--live` flag lets the app use your working directory, credentials and network. It can send data and incur charges.

## Ask your coding agent

Open your voice app’s project in your coding agent and paste this prompt.

```text
Use an existing Turngap checkout or clone https://github.com/kmiao03/turngap
into a separate folder. Read Turngap's AGENTS.md.
Run the offline demo. Check whether my app can run through Turngap safely.
If it can, test one turn offline. Leave my code and audio settings unchanged.
Do not use credentials, paid services, personal recordings or a real microphone.
Report how long it took to write audio, how much longer it took to write a
non-silent block, and what to check next. Keep the trace local.
```

[Agent instructions](AGENTS.md) cover setup, compatibility checks, failure cases and how to report a result.

## Already have a trace?

**Open trace** accepts [Turngap JSON](docs/traces.md), Amadeus Fish benchmark files and Amadeus latency markers ([synthetic example](examples/amadeus-markers.txt)). **Copy report** summarizes one turn. **Export** strips source IDs, audio metadata and free text.

Try **Benchmark** to see a real [Amadeus example](examples/amadeus-fish.json). One turn waited 527 ms between sentence readiness and starting text-to-speech. The other two waited about 4 ms. [See how to bring in timings from Amadeus, Pipecat or LiveKit](docs/integrations.md).

<details>
<summary>Build and test Turngap</summary>

Rebuild and test the two standalone files with Node.js 22+ and Python 3.12.

```sh
node tools/build.js
python tools/build_probe.py
node --test "tests/*.test.js"
python -B -m unittest discover -s tests
```

The optional `node tools/check-browser.js` uses Playwright and Chrome. `node tools/record-demo.js` also uses Sharp to record the README GIF.

</details>

## License and credits

Turngap is [MIT licensed](LICENSE). The [synthetic phrase](examples/hello.wav) was generated with [eSpeak NG](https://github.com/espeak-ng/espeak-ng). The benchmark uses three published timing rows from [Code-Amadeus/Amadeus](https://github.com/Code-Amadeus/Amadeus/blob/e27f274ce9394cac4234335c5ec516ced0dcdbe0/docs/fish_audio_benchmark_2026-09-17.json#L354-L393). Turngap is an independent project.
