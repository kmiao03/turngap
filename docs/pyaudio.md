# Launch a Python client with Turngap

Download [turngap.pyz](../turngap.pyz) and use the same Python interpreter you normally use for the app. Tested on Windows with Python 3.12. The archive includes the [launcher](../tools/probe.py), [virtual audio backend](../tools/virtual_audio.py), [demo client](../tools/demo_client.py) and [synthetic speech](../examples/hello.wav). It has no third-party dependencies. Your application's own dependencies still apply.

Run `python turngap.pyz --demo --out demo.json` to measure the bundled client first. It reads the phrase and its quiet prefix in one block. Turn 01 waits 400 ms, then writes 40 ms of silence. Turn 02 waits 80 ms, then writes 360 ms of silence. Both write the same short signal next. The [viewer sample](../examples/first-signal.json) records one run of this experiment. The clock starts at the return of the active read, so the phrase and quiet prefix are outside the reported gap.

| Usual command | Measure one turn |
| --- | --- |
| `python app.py` | `python turngap.pyz app.py` |
| `python app.py --voice demo` | `python turngap.pyz --out turn.json app.py --voice demo` |
| `python -m client.voice` | `python turngap.pyz -m client.voice` |

Turngap options go **before** the script or module. The rest of the command goes to the app unchanged. Without `--out`, the launcher prints JSON. With `--out`, choose a new filename in an existing directory. The launcher prints a summary and creates a file you can open in [turngap.html](../turngap.html).

## Choose how the app runs

Start offline with a trusted test copy of the client. By default it gets a temporary home and working directory, a reduced environment, closed stdin and a 90-second deadline. The child blocks common alternative audio libraries, subprocesses and ordinary Python network calls outside numeric loopback addresses. It suppresses application output. Python hooks cannot contain arbitrary native code, prevent all file access or guarantee what an unfamiliar application does.

- `--here` lets the client use the current directory for relative files. The app can write there.
- `--pass-env NAME` forwards a named variable. Repeat for local service configuration. `--root DIR` adds an application import directory.
- **`--live` passes the current directory and environment, including credentials, and allows network access.** Use this only if you intend to run a configured app against its normal services. The application can send synthetic audio and other data, execute actions and incur charges. Turngap does not supply a provider or sign you in.
- `--timeout 120` changes the deadline in seconds. `--debug` shows unhandled tracebacks locally. They can contain sensitive details.
- The default attempts to interrupt the launched process 150 ms after detecting the first output signal. If it stays open for another two seconds the launcher ends that test process. Use `--wait-exit` for a program that should finish its own work before the deadline. Turngap never attaches to a running app.

## What counts as a turn

Each input stream gets 500 ms of silence, a synthetic “Hello there” generated with [eSpeak NG](https://github.com/espeak-ng/espeak-ng) using its US English voice, then silence. The generator is unnecessary at runtime. Use `--wav custom.wav` for a different synthetic mono PCM16 utterance up to ten seconds, or `--tone` for the controlled activity test. Use synthetic input only.

The client must start listening on its own and use **blocking mono PyAudio** for input and output within one Python process. PCM16 input adapts to the requested rate by linear interpolation. Match rates when fidelity matters. Output supports PCM16 and float32. Supported rates are 8–96 kHz. Callbacks, stereo, combined duplex streams, browser capture and native desktop launchers are outside this implementation.

The clock starts when the last input block containing a sample above 1% of full scale in magnitude returns. The next events mark acceptance of the first nonempty output block after that input and the first block above the same threshold. If signal starts halfway through the first block, the timestamps coincide. The sample offset is stored separately. Reads and writes wait for the duration of their blocks to simulate pacing. These measurements describe software activity, with no physical playback.

**Leading quiet audio** measures samples separately. For example, a single 16 kHz block with 4,000 quiet frames followed by a tone has 250 ms of quiet audio even when the two write timestamps coincide. The viewer computes `1000 * (silent_frames + offset_in_signal_block) / output_hz` from the original trace. Adding that duration to the elapsed time can double-count the same delay.

Silent warmup writes are ignored. A greeting during input, missing activity or ambiguous stream changes can invalidate a turn. A sound effect **after** input can still look like a reply. The trace cannot prove recognition, identify the speaker or explain a slow internal stage. It contains elapsed times, sample rates, format and frame counts. **Copy report** includes the quiet duration when available. **Export** keeps just numbered timestamps and the synthetic flag.

## Direct launch checks

| Unmodified entry point | What ran | What the test supplied |
| --- | --- | --- |
| [Jarvis record and play](https://github.com/Kshitij993/Jarvis/blob/f0754ba755cb0e1909edf0926ef0bf26e373c1a7/audio/record_and_play.py) | Script, 44.1 kHz record, WAV round trip, playback | Its own `--duration 2` argument |
| [EMX audio utility](https://github.com/kevinjosethomas/EMX/blob/4c51db01cc703c40f07de773b82154991fe1a856/scripts/test_audio.py) | Module, 44.1 kHz record and playback | Its import directory |
| [Google Gemini native audio](https://github.com/google-gemini/cookbook/blob/4236ed1d47fba0f47971193eeaf76c24cf31543e/quickstarts/Get_started_LiveAPI_NativeAudio.py) | Original script, installed Google SDK, WebSocket, 16 kHz input and 24 kHz output | Local protocol fixture in place of Google's service |

The first two checks cover audio utilities only. The Gemini check used the actual client and SDK with a simulated service. The [test server](../tests/check_gemini.py) is separate from the downloadable launcher. To repeat it after fetching the Gemini checkout below, run these commands in a test environment.

```sh
python -m pip install google-genai==2.6.0 websockets==16.0 cryptography==51.0.1
python -I -B tests/check_gemini.py
```

The server creates a temporary loopback TLS certificate and a dummy API key. It expects activity and two quiet input blocks before returning 40 ms of silence followed by signal. The test checks the received frame counts. It never contacts Google and does not change the system trust store.

**Amadeus still needs a trigger.** Its [recognition handler](https://github.com/Code-Amadeus/Amadeus/blob/e27f274ce9394cac4234335c5ec516ced0dcdbe0/server/handlers/asr_handler.py#L114-L123) handles a client start request. A [wake flow](https://github.com/Code-Amadeus/Amadeus/blob/e27f274ce9394cac4234335c5ec516ced0dcdbe0/server/app.py#L1484-L1545) can also route recognition to chat when configured. Turngap cannot infer these actions from audio I/O. Our controlled Amadeus test below uses a separate scenario.

## Controlled delay experiments

We added 150 ms to local service fixtures and timed each unmodified client's path from its last active virtual input read to its first virtual output block with signal. Each cell is the median of three fresh processes on Windows with Python 3.12.14. Open either JSON file in Turngap to inspect the individual runs.

| Client and injection point | Control | With delay | Change |
| --- | ---: | ---: | ---: |
| [Amadeus](../examples/pyaudio-amadeus.json) · Fish handshake | 601.0 ms | 773.5 ms | +172.5 ms |
| Amadeus · Fish reply | 601.0 ms | 771.1 ms | +170.1 ms |
| [Gemini Live](../examples/pyaudio-gemini.json) · peer reply | 173.7 ms | 329.9 ms | +156.2 ms |

In the saved Amadeus trace, turns 01–03 are controls, 04–06 delay the handshake and 07–09 delay the reply. The table uses medians calculated separately for each condition. The viewer compares the selected turn with all other matching turns across conditions.

Both clients passed through the 40 ms silent lead-in. Amadeus submitted 1,764 silent frames at 44.1 kHz in float32. Gemini submitted 960 at 24 kHz in PCM16. Input reads spanned 32 ms and 64 ms respectively. The fixtures use different endpoint rules, so comparing absolute client speeds would be misleading.

Two Amadeus delayed turns took 2,178 and 1,415 ms. Both remain in the sample. The excess preceded the first write. Its cause is unknown. Two earlier batches ended at harness timeouts and are excluded from this completed run. This small test establishes that the backend detects a delay at either boundary. It cannot estimate production latency or distinguish the two Fish delays.

### Gemini Live with a replacement SDK client

Use Python 3.12 and Git from the Turngap root. This example needs no Python packages. The checkout needs internet access once. The test runs offline.

```sh
git clone --filter=blob:none --no-checkout https://github.com/google-gemini/cookbook.git local/gemini
git -C local/gemini sparse-checkout set --no-cone /quickstarts/Get_started_LiveAPI_NativeAudio.py
git -C local/gemini checkout --detach 4236ed1d47fba0f47971193eeaf76c24cf31543e
python -I -B tools/check_audio.py --app gemini --repeat 1 --out local/first-check
```

Drop `local/first-check/gemini.json` on [turngap.html](../turngap.html). The second turn has an extra 150 ms before the simulated service responds. Compare the blue intervals. Both replies start with 40 ms of digital silence. The pink interval shows how long the client took to submit a block with signal after its first write.

The [upstream AudioLoop](https://github.com/google-gemini/cookbook/blob/4236ed1d47fba0f47971193eeaf76c24cf31543e/quickstarts/Get_started_LiveAPI_NativeAudio.py#L87-L179) runs its own capture, send, receive, queue and playback tasks. [The test peer](../tools/gemini_demo.py) replaces the Gemini SDK client, waits for two quiet blocks after activity and returns synthetic frames. No Google account or API key is involved.

### Amadeus with local service fixtures

For a quick look, open [the saved Amadeus turns](../examples/pyaudio-amadeus.json) from the extracted Turngap folder in the viewer. To generate new turns, use the scenario below. Starting `main.py` or `server.app` through the generic launcher won't trigger a conversation.

Start in the Turngap root with Git and a fresh Python 3.12 virtual environment. The checkout and dependency install need internet access. The test itself uses only loopback connections. Choose unused checkout and output paths. If you already have Amadeus elsewhere, leave that installation alone.

```sh
git clone --filter=blob:none --no-checkout https://github.com/Code-Amadeus/Amadeus.git local/amadeus
git -C local/amadeus sparse-checkout set asr characters config core llm schemas server tools tts vendor vts
git -C local/amadeus checkout --detach e27f274ce9394cac4234335c5ec516ced0dcdbe0
python -m pip install --only-binary=:all: -r tools/amadeus-requirements.txt
python -I -B tools/check_audio.py --app amadeus --repeat 3 --out local/second-check
```

[The Amadeus scenario](../tools/amadeus_demo.py) calls the original [microphone service](https://github.com/Code-Amadeus/Amadeus/blob/e27f274ce9394cac4234335c5ec516ced0dcdbe0/asr/mic_input_service.py), energy endpoint detector, streaming chat path, sentence queue, Fish client and [playback worker](https://github.com/Code-Amadeus/Amadeus/blob/e27f274ce9394cac4234335c5ec516ced0dcdbe0/tts/playback.py). Recognition returns a fixed transcript. Two loopback peers respond to Ollama HTTP and Fish WebSocket requests. The desktop UI and live providers are outside this test.

- **control** runs with no injected delay.
- **slow-connect** adds 150 ms to the WebSocket handshake.
- **slow-response** adds 150 ms after the client sends its request.

The three audio timestamps alone cannot tell the last two causes apart. The scenario controls where the delay occurs. Use separate client events to diagnose an unknown regression.

Open `local/second-check/amadeus.json` in the viewer. Omit `--app` to run both checkouts. Use a fresh output directory. Each turn runs in a new process. The checker rotates run order, stores individual turns grouped by condition, validates audio formats and silence lengths, then compares the medians against the control. Its ±40 ms tolerance is a smoke test. Scheduling and cold imports can produce outliers.
