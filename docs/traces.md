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

Times are elapsed milliseconds, starting at zero, in the following order. Omit a key or set it to null when unknown. Equal timestamps are allowed. A playback marker can occur on either side of the first virtual or device write.

| Key | Record when |
| --- | --- |
| `last_active_read` | The last virtual input read containing a sample above 1% of full scale in magnitude returns |
| `speech_end` | User speech ends according to the input's chosen endpoint detector |
| `asr_final` | The final transcript is available to the application |
| `chat_send` | The application is about to send the chat request |
| `llm_request` | A model request starts |
| `first_token` | First response token reaches the application |
| `first_text` | The first nonempty text delta arrives from the model. It can contain several tokens |
| `sentence_ready` | The first speakable sentence is available |
| `enqueued`, `dequeued` | The sentence enters the queue and the scheduler takes it |
| `tts_dispatch` | The scheduler dispatches the sentence after any gating or grouping |
| `tts_start` | The local TTS invocation begins |
| `provider_start` | The application invokes the provider stream, such as the synchronous Fish adapter |
| `connect_start`, `connect_open` | A new client connection starts and opens |
| `text_sent` | The client finishes submitting the text |
| `audio_ready` | The first decoded audio chunk is available to the caller |
| `virtual_write` | The virtual output accepts the first block, possibly silent |
| `device_write_call` | The application calls the device write function for the first block, possibly silent |
| `device_write` | The first device write returns successfully, possibly with silent data |
| `playback_marker` | Software signals playback or speaking start. Amadeus can emit this before writing a voiced window |
| `virtual_signal` | The virtual output first accepts a block containing a sample above 1% of full scale in magnitude |
| `signal_write_call` | The application calls the device write function with the first non-silent block |
| `signal_write` | The first device write containing non-silent samples returns successfully |
| `write_failed` | The first voiced write raises an exception. End this path here and omit `signal_write` and `audible` |
| `audible` | An independent acoustic measurement observes onset |

The Amadeus Fish benchmark records PortAudio **calls**. Turngap preserves the `_call` keys on export so those turns stay separate from successful returns. If the first block carries signal, both calls can precede the first return. Reimport the original benchmark to regenerate older exports that used `device_write` and `signal_write` for calls.

In Amadeus logs, `first_sentence_dequeued` maps to `tts_dispatch` because scheduling checks and grouping can occur after the queue take. Measuring queue wait alone requires a separate `dequeued` timestamp.

### Virtual audio example

```json
{
  "version": 1,
  "synthetic": true,
  "turns": [{
    "id": "control-1",
    "events": {
      "last_active_read": 0,
      "virtual_write": 260,
      "virtual_signal": 300
    }
  }]
}
```

Here the virtual stream accepted its first output block after 260 ms. Another 40 ms elapsed before it accepted a block above the activity threshold. These illustrative times describe software reads and writes. The input threshold identifies an active block, without measuring the speaker's actual end of speech. The trace leaves recognition, physical device writes and acoustic onset unknown. A virtual signal, a playback marker or a driver estimate cannot establish `audible`.

## Reading the result

- The headline shows the selected turn's first and last recorded events. It covers only that range. The unknown list flags missing input, TTS, signal and acoustic measurements.
- An interval's comparison uses the median of **other** turns with matching outer endpoints and the same adjacent pair. Small samples describe these observations only. Different measurement conventions can still make two traces incomparable.
- Each turn describes one ordered response path. Do not subtract independent clock readings across machines or stack overlapping component durations. For speculative synthesis or a prewarmed socket, keep only the ordered events on the measured path.
- The viewer accepts up to 4 MiB, 1,000 turns and 24 hours per turn. Times are stored to a microsecond. The viewer displays up to three decimal places below 1 ms and one decimal place otherwise. Hover over a breakdown row or copy its report for the stored precision.

## Sharing a reproduction

For a latency regression, collect a slow turn and a control using the same clock, software version and endpoint definitions. Include those conditions separately. **Export** deliberately strips arbitrary metadata, source IDs, logs and text. It keeps the synthetic flag for labeled JSON. Review a report before sharing it, since precise timings can still be sensitive. Keep private files in the ignored `local/` directory if you work inside this checkout.
