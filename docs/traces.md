# Recording a turn

Choose one question, such as “How long did the first audio take after I called TTS?” Record those two events first. To explain more of the wait, add observations between them.

## Minimal Python example

Create a new recorder for each turn. This standard-library example samples a monotonic clock. Pass it the same first-response path throughout. It does not record any text or audio.

```python
import json
from time import perf_counter_ns

def recorder():
    times = {}

    def mark(key):
        times.setdefault(key, perf_counter_ns())

    def export():
        start = min(times.values())
        events = {k: round((t - start) / 1_000_000, 3) for k, t in times.items()}
        return json.dumps({"version": 1, "turns": [{"events": events}]})

    return mark, export
```

For a streaming Python app, insert calls around the existing work. Here `sentence` and `provider` belong to your application.

```python
mark, export = recorder()
mark("sentence_ready")
# Include your normal queue or scheduling step here.
mark("tts_start")
async for pcm in provider.stream(sentence):
    if pcm is not None and len(pcm):
        mark("audio_ready")  # The recorder keeps only the first occurrence.
    # Continue your normal playback path here.
print(export())
```

Keep the first chunk that actually contains audio data, excluding metadata and empty keepalives. A stream can start with silence. If an error interrupts the turn, export only observed events. Turngap requires two or more.

## JSON v1

A file contains `version: 1` and a `turns` array. Each turn has an `events` object and an optional unique string `id` of up to 32 ASCII letters, digits, dots, hyphens or underscores, beginning with a letter or digit. Use the optional top-level `synthetic: true` for simulations.

Times are elapsed milliseconds, starting at zero, in the following order. Omit a key or set it to null when unknown. Equal timestamps are allowed. A playback marker can occur on either side of the first device write.

| Key | Record when |
| --- | --- |
| `speech_end` | User speech ends according to the input's chosen endpoint detector |
| `asr_final` | The final transcript is available to the application |
| `chat_send` | The application is about to send the chat request |
| `llm_request` | A model request starts |
| `first_token` | First response token reaches the application |
| `sentence_ready` | The first speakable sentence is available |
| `enqueued`, `dequeued` | That sentence enters and leaves the TTS queue |
| `tts_start` | The measured TTS invocation begins |
| `connect_start`, `connect_open` | A new client connection starts and opens |
| `text_sent` | The client finishes submitting the text |
| `audio_ready` | The first audio chunk is available to the caller |
| `device_write` | First device-buffer write, possibly silent |
| `playback_marker` | Software signals playback or speaking start |
| `signal_write` | The first device write containing non-silent samples is observed |
| `audible` | An independent acoustic measurement observes onset |

Define whether your device timestamps refer to a call or its successful return. Keep the same convention for each comparison. A pre-write marker, a driver estimate and a successful write answer different questions. Never infer a missing `audible` from them.

## Reading the result

- The headline shows the selected turn's first and last recorded events. It covers only that range. The unknown list flags missing input, TTS, signal and acoustic measurements.
- An interval's comparison uses the median of **other** turns with matching outer endpoints and the same adjacent pair. Small samples describe these observations only. Different measurement conventions can still make two traces incomparable.
- Each turn describes one ordered response path. Do not subtract independent clock readings across machines or stack overlapping component durations. For speculative synthesis or a prewarmed socket, keep only the ordered events on the measured path.
- The viewer accepts up to 4 MiB, 1,000 turns and 24 hours per turn. Times are stored to a microsecond and displayed to a tenth of a millisecond. A value below display precision is marked `<0.1`.

## Sharing a reproduction

For a latency regression, collect a slow turn and a control using the same clock, software version and endpoint definitions. Include those conditions separately. **Export** deliberately strips arbitrary metadata, source IDs, logs and text. It keeps the synthetic flag for labeled JSON. Review a report before sharing it, since precise timings can still be sensitive. Keep private files in the ignored `local/` directory if you work inside this checkout.
