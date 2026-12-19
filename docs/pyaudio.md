# CLI reference

Follow the [Quickstart](../README.md#quickstart) to clone Turngap. Run the commands below from `turngap/` with the Python interpreter you use for the app.

## Compatibility

- The client listens on startup and handles a turn in one Python process.
- Input and output use separate blocking mono PyAudio streams at 8–96 kHz.
- Input is PCM16. Output can be PCM16 or float32.

The launcher cannot operate a GUI, press a talk button or start a remote session. For callbacks, stereo, duplex streams or other audio backends, use [existing timing data](integrations.md).

## Usage

Choose one entry point. In these examples the app lives in `../my-app/`.

### Script

```sh
python turngap.pyz --out turn.json ../my-app/app.py
```

### Module

```sh
python turngap.pyz --root ../my-app --out turn.json -m client.voice
```

Place Turngap options before the entry point. Arguments after it go to the app unchanged. `--root` adds an import directory. The child still starts in a temporary working directory.

### Output

With `--out`, choose a new filename in an existing directory. Without it, the launcher writes JSON to stdout. Open `turngap.html` and drop the JSON file into the viewer.

## Runtime options

Use a trusted test client. By default the child gets a temporary home and working directory, a reduced environment, closed stdin and a 90-second deadline. Turngap suppresses application output and blocks common alternate audio libraries, subprocesses and ordinary Python network calls outside numeric loopback addresses. These guards cannot contain arbitrary native code.

- `--here` lets the client use the current directory for relative files. The app can write there.
- `--pass-env NAME` forwards a named variable. Repeat for local service configuration. `--root DIR` adds an application import directory.
- **`--live` passes the current directory and environment, including credentials, and allows network access.** Use this only if you intend to run a configured app against its normal services. The application can send synthetic audio and other data, execute actions and incur charges. Turngap does not supply a provider or sign you in.
- `--timeout 120` changes the deadline in seconds. `--debug` shows unhandled tracebacks locally. They can contain sensitive details.

By default, Turngap interrupts the launched process 150 ms after detecting the first output signal. If it stays open for another two seconds the launcher ends that test process. Use `--wait-exit` for a program that should finish its own work before the deadline. Turngap never attaches to a running app.

## Synthetic input

Each input stream gets 500 ms of silence, a synthetic “Hello there” generated with [eSpeak NG](https://github.com/espeak-ng/espeak-ng) using its US English voice, then silence. The generator is unnecessary at runtime. Use `--wav custom.wav` for a different synthetic mono PCM16 utterance up to ten seconds, or `--tone` for the controlled activity test. Use synthetic input only. PCM16 input adapts to the requested rate by linear interpolation.

## Measurements

The clock starts when the last active input read returns. A block is active if any sample exceeds 1% of full scale in magnitude.

| Event | Timestamp |
| --- | --- |
| `last_active_read` | Last active input read, set to 0 ms |
| `virtual_write` | First nonempty block accepted by the virtual output after input |
| `virtual_signal` | First accepted block above the activity threshold |

The virtual streams pace reads and writes by block duration. They measure software activity. Speaker playback, recognition and individual model timings remain unknown.

**Leading quiet audio** measures samples separately. For example, a single 16 kHz block with 4,000 quiet frames followed by a tone has 250 ms of quiet audio even when the two write timestamps coincide. The viewer computes `1000 * (silent_frames + offset_in_signal_block) / output_hz` from the original trace. Adding that duration to the elapsed time can double-count the same delay.

## Troubleshooting

| Observation | Next check |
| --- | --- |
| No active input | Confirm the app starts listening on launch. |
| Input stopped early | Check whether the recording window includes the whole phrase. |
| No signal | Check offline dependencies and output volume. |
| Long time to first write | Inspect endpoint detection, recognition, model and synthesis timestamps. |
| Long wait after first write | Compare quiet samples with the spacing between writes. |
| Short intervals but a late reply | Check quiet samples inside the first block, then the playback path. |

Silent warmup writes are ignored. A greeting during input can invalidate a turn. A chime after input can count as signal.

**Copy report** includes the quiet duration when available. **Export** retains numbered event times and the synthetic flag. See [trace format](traces.md) for the schema.
