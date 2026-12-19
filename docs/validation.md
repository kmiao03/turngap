# Validation

## Offline demo

The [Quickstart](../README.md#quickstart) runs two turns with the same input and output signal. The demo client reads the entire phrase in one block. The clock starts when that read returns.

| Turn | Wait before first write | Silent audio | Expected time to first signal |
| --- | ---: | ---: | ---: |
| 01 | 400 ms | 40 ms | ~440 ms |
| 02 | 80 ms | 360 ms | ~440 ms |

Scheduling adds a small delay. The [bundled trace](../examples/first-signal.json) records one run.

## Tested clients

| Unmodified entry point | What ran | What the test supplied |
| --- | --- | --- |
| [Jarvis record and play](https://github.com/Kshitij993/Jarvis/blob/f0754ba755cb0e1909edf0926ef0bf26e373c1a7/audio/record_and_play.py) | Script, 44.1 kHz record, WAV round trip, playback | Its own `--duration 2` argument |
| [EMX audio utility](https://github.com/kevinjosethomas/EMX/blob/4c51db01cc703c40f07de773b82154991fe1a856/scripts/test_audio.py) | Module, 44.1 kHz record and playback | Its import directory |
| [Google Gemini native audio](https://github.com/google-gemini/cookbook/blob/4236ed1d47fba0f47971193eeaf76c24cf31543e/quickstarts/Get_started_LiveAPI_NativeAudio.py) | Original script, installed Google SDK, WebSocket, 16 kHz input and 24 kHz output | Local protocol fixture in place of Google's service |

The first two checks cover record and playback utilities. The Gemini check runs the original client and SDK with a simulated service.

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

## Reproducing the experiments

Use a fresh output directory. Each turn runs in a new process. The checker rotates run order, stores turns grouped by condition, validates audio formats and silence lengths, then compares the medians against the control. Its ±40 ms tolerance is a smoke test.

### Gemini Live with a replacement SDK client

Use Python 3.12 and Git from the Turngap root. This example needs no Python packages. The checkout needs internet access once. The test runs offline.

```sh
git clone --filter=blob:none --no-checkout https://github.com/google-gemini/cookbook.git local/gemini
git -C local/gemini sparse-checkout set --no-cone /quickstarts/Get_started_LiveAPI_NativeAudio.py
git -C local/gemini checkout --detach 4236ed1d47fba0f47971193eeaf76c24cf31543e
python -I -B tools/check_audio.py --app gemini --repeat 1 --out local/first-check
```

Open `local/first-check/gemini.json` in the local viewer. The second turn has an extra 150 ms before the simulated service responds. Compare the blue intervals. Both replies start with 40 ms of digital silence. The pink interval shows how long the client took to submit a block with signal after its first write.

The [upstream AudioLoop](https://github.com/google-gemini/cookbook/blob/4236ed1d47fba0f47971193eeaf76c24cf31543e/quickstarts/Get_started_LiveAPI_NativeAudio.py#L87-L179) runs its own capture, send, receive, queue and playback tasks. [The test peer](../tools/gemini_demo.py) replaces the Gemini SDK client, waits for two quiet blocks after activity and returns synthetic frames. No Google account or API key is involved.

### Gemini Live with the Google SDK

After fetching the checkout above, run the [local test server](../tests/check_gemini.py) in a separate test environment.

```sh
python -m pip install google-genai==2.6.0 websockets==16.0 cryptography==51.0.1
python -I -B tests/check_gemini.py
```

The server creates a temporary loopback TLS certificate and a dummy API key. It expects activity and two quiet input blocks before returning 40 ms of silence followed by signal. The test checks the received frame counts. It never contacts Google and does not change the system trust store.

### Amadeus with local service fixtures

Amadeus requires a trigger. Its [recognition handler](https://github.com/Code-Amadeus/Amadeus/blob/e27f274ce9394cac4234335c5ec516ced0dcdbe0/server/handlers/asr_handler.py#L114-L123) handles a client start request. A [wake flow](https://github.com/Code-Amadeus/Amadeus/blob/e27f274ce9394cac4234335c5ec516ced0dcdbe0/server/app.py#L1484-L1545) can also route recognition to chat when configured. Turngap cannot infer these actions from audio I/O. Our controlled Amadeus test below uses a separate scenario.

For a quick look, open [the saved Amadeus turns](../examples/pyaudio-amadeus.json) from the Turngap checkout in the viewer. To generate new turns, use the scenario below. Starting `main.py` or `server.app` through the generic launcher won't trigger a conversation.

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

Open `local/second-check/amadeus.json` in the viewer. Omit `--app` to run both checkouts.

## Sample sources

- The [synthetic phrase](../examples/hello.wav) was generated with [eSpeak NG](https://github.com/espeak-ng/espeak-ng).
- The benchmark uses three published timing rows from [Code-Amadeus/Amadeus](https://github.com/Code-Amadeus/Amadeus/blob/e27f274ce9394cac4234335c5ec516ced0dcdbe0/docs/fish_audio_benchmark_2026-09-17.json#L354-L393).
