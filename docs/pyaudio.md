# Check a voice turn without a microphone

Turngap can run a trusted Python script against a synthetic microphone and an in-memory output. This is useful for testing a latency change in a client you can launch. It never attaches to an existing process.

## What we measured

We added 150 ms to local service fixtures and timed each unmodified client's path from its last active virtual input read to its first virtual output block with signal. Each cell is the median of three fresh processes on Windows with Python 3.12.14. Open either JSON file in Turngap to inspect the individual runs.

| Client and injection point | Control | With delay | Change |
| --- | ---: | ---: | ---: |
| [Amadeus](../examples/pyaudio-amadeus.json) · Fish handshake | 601.0 ms | 773.5 ms | +172.5 ms |
| Amadeus · Fish reply | 601.0 ms | 771.1 ms | +170.1 ms |
| [Gemini Live](../examples/pyaudio-gemini.json) · peer reply | 173.7 ms | 329.9 ms | +156.2 ms |

Both clients passed through the 40 ms silent lead-in. Amadeus submitted 1,764 silent frames at 44.1 kHz in float32. Gemini submitted 960 at 24 kHz in PCM16. Input reads spanned 32 ms and 64 ms respectively. The fixtures use different endpoint rules, so comparing absolute client speeds would be misleading.

Two Amadeus delayed turns took 2,178 and 1,415 ms. Both remain in the sample. The excess preceded the first write. Its cause is unknown. Two earlier batches ended at harness timeouts and are excluded from this completed run. This small test establishes that the backend detects a delay at either boundary. It cannot estimate production latency or distinguish the two Fish delays.

## Quick check with the Gemini Live client

Use Python 3.12 and Git from the Turngap root. This example needs no Python packages. The checkout needs internet access once. The test runs offline.

```sh
git clone --filter=blob:none --no-checkout https://github.com/google-gemini/cookbook.git local/gemini
git -C local/gemini sparse-checkout set --no-cone /quickstarts/Get_started_LiveAPI_NativeAudio.py
git -C local/gemini checkout --detach 4236ed1d47fba0f47971193eeaf76c24cf31543e
python -I -B tools/check_audio.py --app gemini --repeat 1 --out local/first-check
```

Drop `local/first-check/gemini.json` on [turngap.html](../turngap.html). The second turn has an extra 150 ms before the simulated service responds. Compare the blue intervals. Both replies start with 40 ms of digital silence. The pink interval shows how long the client took to submit a block with signal after its first write.

The [upstream AudioLoop](https://github.com/google-gemini/cookbook/blob/4236ed1d47fba0f47971193eeaf76c24cf31543e/quickstarts/Get_started_LiveAPI_NativeAudio.py#L87-L179) runs its own capture, send, receive, queue and playback tasks. [The test peer](../tools/gemini_demo.py) replaces the Gemini SDK client, waits for two quiet blocks after activity and returns synthetic frames. No Google account or API key is involved.

## Repeat with Amadeus

Use a fresh Python 3.12 virtual environment for Amadeus. Run the commands below with that environment's Python. Only the test environment needs the listed dependencies.

```sh
git clone --filter=blob:none --no-checkout https://github.com/Code-Amadeus/Amadeus.git local/amadeus
git -C local/amadeus sparse-checkout set asr characters config core llm schemas server tts vendor vts
git -C local/amadeus checkout --detach e27f274ce9394cac4234335c5ec516ced0dcdbe0
python -m pip install --only-binary=:all: -r tools/amadeus-requirements.txt
python -I -B tools/check_audio.py --app amadeus --repeat 3 --out local/second-check
```

[The Amadeus scenario](../tools/amadeus_demo.py) calls the original [microphone service](https://github.com/Code-Amadeus/Amadeus/blob/e27f274ce9394cac4234335c5ec516ced0dcdbe0/asr/mic_input_service.py), energy endpoint detector, streaming chat path, sentence queue, Fish client and [playback worker](https://github.com/Code-Amadeus/Amadeus/blob/e27f274ce9394cac4234335c5ec516ced0dcdbe0/tts/playback.py). Recognition returns a fixed transcript. Two loopback peers respond to Ollama HTTP and Fish WebSocket requests. The desktop UI and live providers are outside this test.

- **control** runs with no injected delay.
- **slow-connect** adds 150 ms to the WebSocket handshake.
- **slow-response** adds 150 ms after the client sends its request.

The three audio timestamps alone cannot tell the last two causes apart. The scenario controls where the delay occurs. Use separate client events to diagnose an unknown regression.

Omit `--app` to run both checkouts. Use a fresh output directory. Each turn runs in a new process. The checker rotates run order, stores individual turns grouped by condition, validates audio formats and silence lengths, then compares the medians against the control. Its ±40 ms tolerance is a smoke test. Scheduling and cold imports can produce outliers. The viewer compares a selected interval against all matching other turns, which is a different calculation.

## Try a different script

```sh
python -I -B tools/probe.py --root path/to/imports --out local/turn.json path/to/scenario.py
```

Use a trusted, noninteractive script that completes one turn and exits. Its arguments go after the script name. If it already runs offline, no provider fixture is needed. Online services, initialization, authentication and shutdown conventions vary by application. Each example here has a separate scenario for those concerns. [The backend](../tools/virtual_audio.py) has no application-specific imports.

- The default input is 500 ms of silence, 700 ms of harmonics at 16 kHz and trailing zeros. It exercises activity detection. For speech, put `--wav local/synthetic.wav` before the script name and use one synthetic mono PCM16 utterance at the client's input rate, up to ten seconds. Every new input stream starts at the quiet prefix.
- Supported calls use **blocking mono streams**, PCM16 input and PCM16 or float32 output, 8–96 kHz. Separate input and output streams may run concurrently. Callback mode, stereo, full-duplex streams and resampling are unsupported.
- PyAudio resolves to a module in the child process. Reads wait for the requested audio duration. Writes accept a validated block and wait for its duration before returning. This simple timing model supplies backpressure without simulating a particular sound card.
- The clock starts when the last input block with any sample above 1% of full scale in magnitude returns. The next two events mark acceptance of the first nonempty output block and the first block above the same threshold. If signal starts halfway through the first block, the timestamps coincide. The sample offset is stored separately in `virtual_audio`. It is never added to elapsed time.
- The probe rejects missing input or output activity, a response before the end of the input, and ambiguous stream changes before signal. It cannot tell speech from noise or a notification. Use one known input and one reply without other sound effects. Speech recognition, model timings, hardware writes and actual audible onset remain unknown.

### Privacy boundary

Use a clean checkout and a dedicated test environment. The launcher gives the child a temporary home and working directory, a reduced environment, no stdin and a 90-second deadline. Ordinary Python network calls are restricted to numeric loopback addresses. Common alternative audio imports and child process creation are blocked. The two scenarios need no credentials, audio installation, speaker or microphone.

These are safeguards for trusted test code. Python hooks cannot contain arbitrary native code or prevent every filesystem access. Review any new script for other audio libraries, network clients and configuration files before running it. A supplied WAV goes to the target application. Use synthetic input only.

By default the probe suppresses app output and exports elapsed times, sample rates, format and frame counts. `--debug` can expose traceback details locally on error. The checker enables it for the two fixtures. The viewer's export keeps just numbered timestamps and the synthetic flag. No audio is embedded.
