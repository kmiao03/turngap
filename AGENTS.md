# Use Turngap for a voice app

Help the user locate the pause between a synthetic input and a reply. Start with the offline demo. Measure the user's app only if they asked for that and the client passes the checks below. Report demo and app results separately.

## 1. Get a clean copy

If you already have a Turngap checkout, use it. Otherwise run these commands from a workspace **outside** the user's project. Choose an unused destination and leave existing directories intact.

```sh
git clone --depth 1 https://github.com/kmiao03/turngap.git
cd turngap
```

Run the remaining commands from the Turngap root. Use Python 3.12 if available. The launcher is already built and needs only the standard library. No package installation, GitHub login, real microphone or audio configuration is needed for the demo.

## 2. Check the demo

```sh
python turngap.pyz --demo --out demo.json
```

Read the JSON. Each turn should have `last_active_read`, `virtual_write` and `virtual_signal` in its `events` object. Expect the first write near 400 ms in Turn 01 and 80 ms in Turn 02. The first signal should be near 440 ms in both. Scheduling varies. A few milliseconds of difference here is weak evidence of a speedup.

The launcher refuses to overwrite files. Use a new filename in an existing directory for each run or omit `--out` to read JSON from stdout. If Python is unavailable, you can inspect [the saved demo](examples/first-signal.json). Say that you reviewed an existing trace.

## 3. Check the user's client

Find the normal launch command, interpreter and audio path in the user's project. Avoid reading secrets. Check all of the following before running a test.

- The user requested a test of a trusted, disposable client. The launcher stops its child after the first signal and can forcibly end it. Leave existing sessions alone.
- One Python process starts listening automatically and uses separate **blocking mono PyAudio** input and output streams. Input is PCM16. Output is PCM16 or float32. See [supported rates and modes](docs/pyaudio.md#what-counts-as-a-turn).
- The client can reply offline, without personal recordings, credentials, billable calls, external actions or hardware access through another audio library. Python guards are best effort. Turngap is unsuitable for running untrusted code.

If the client needs a button press, a separate control message, callbacks or a live provider, explain the missing requirement. Offer to inspect existing [timing data](docs/traces.md) if available. Leave the app and system audio settings unchanged. Do not enable `--live`, forward credentials or switch to physical audio as a workaround.

**Amadeus** requires a trigger. Avoid launching its desktop app or server. Use the [published benchmark](docs/integrations.md#amadeus) for a walkthrough. The [separate controlled experiment](docs/pyaudio.md#amadeus-with-local-service-fixtures) needs a pinned checkout, dependencies and simulated services. Neither measures the user's running installation.

## 4. Measure one turn

Use the app's Python interpreter in place of `python`. Choose the matching command and replace the example paths. Keep generated traces outside the app's repository.

```sh
python turngap.pyz --out turn.json ../my-app/app.py
```

For an app normally launched as `python -m client.voice` from `my-app`, use

```sh
python turngap.pyz --root ../my-app --out turn.json -m client.voice
```

Put Turngap options before the entry point and the app's own arguments after it. The child gets a temporary home and working directory, closed stdin, a reduced environment and a 90-second deadline. A client that depends on files in its current directory may need a dedicated test copy. See [launch options](docs/pyaudio.md#choose-how-the-app-runs).

If the command fails, report the error category and the first unmet condition you could verify. A timeout, missing signal or overlapping greeting is **no measurement**. Never use a demo time to fill the gap.

## 5. Give the user the result

Read `turns[0].events` in the new trace. Compute these durations in milliseconds before rounding.

| Report | Calculation |
| --- | --- |
| Wait for the first write | `virtual_write - last_active_read` |
| Additional wait for signal | `virtual_signal - virtual_write` |
| Total wait for signal | `virtual_signal - last_active_read` |

If `turns[0].virtual_audio` is present, report leading quiet audio separately. Compute `1000 * (silent_frames + offset_in_signal_block) / output_hz` in ms. Even a zero wait between writes can hide quiet samples inside a single block. Never add sample duration to elapsed time. Use the original launcher JSON for this check. The viewer's **Export** drops sample metadata.

Base the next check on the actual client. For a long first interval, check a fixed recording window or look for an existing synthesis timestamp. For a long second interval, compare the quiet samples with the time between writes. An echo client can replay the synthetic input's quiet prefix. The launcher's `synthetic` flag refers to the test input.

Include the test target, how many turns ran, the three durations, one next check and links to the local JSON and `turngap.html`. Keep files local and omit raw logs, tokens and personal paths from shared reports. An output signal could be a chime. Audio events alone cannot prove recognition, isolate model latency or tell when a listener heard the reply.

### Example report for the bundled demo

> Turn 02 first wrote audio after 81 ms. It took another 360 ms to write a block with signal, for a total of 441 ms. That is about the same total as Turn 01. The first thing to inspect is the silent audio at the start of Turn 02. Actual speaker playback was unmeasured.
