# Amadeus traces

Turngap can open benchmark JSON and existing latency markers directly. To generate a new test trace, use the [offline scenario](validation.md#amadeus-with-local-service-fixtures). The desktop client requires a separate trigger.

## Try the published benchmark

Open `turngap.html` and choose **Benchmark**. Turn 01 waited 526.7 ms between the
first sentence and the start of Fish. Click the **Turn 02** label to see the
same interval take 4.3 ms. The trace does not time text submission to the provider.

To import the full source file, save the [published Fish JSON](https://raw.githubusercontent.com/Code-Amadeus/Amadeus/e27f274ce9394cac4234335c5ec516ced0dcdbe0/docs/fish_audio_benchmark_2026-09-17.json)
and choose **Open trace**. Only `e2e.trials` measures from `chat.send`
to the call to write the first non-silent PortAudio buffer. The [standalone synthesis trials and ASR quality checks](https://github.com/Code-Amadeus/Amadeus/blob/e27f274ce9394cac4234335c5ec516ced0dcdbe0/docs/fish_audio_websocket.md#L109-L149)
use different clocks or inputs. Input recognition, write completion and audible onset are unknown. These samples cannot establish a warmup benefit.

The Amadeus Fish benchmark records PortAudio **calls**. Turngap preserves the `_call` keys on export so those turns stay separate from successful returns. If the first block carries signal, both calls can precede the first return. Reimport the original benchmark to regenerate older exports that used `device_write` and `signal_write` for calls.

## Inspect one turn from your own installation

If you already have a local [runtime snapshot](https://github.com/Code-Amadeus/Amadeus/blob/e27f274ce9394cac4234335c5ec516ced0dcdbe0/server/runtime_status.py#L186),
keep the raw snapshot private. Look in `turn_decision_shadow.recent` for **one** turn
whose [timing](https://github.com/Code-Amadeus/Amadeus/blob/e27f274ce9394cac4234335c5ec516ced0dcdbe0/server/turn_decision_shadow.py#L1296-L1307)
uses `process_monotonic`. In its `timing.elapsed_ms`, subtract `first_sentence_enqueued`
from `first_audio_write_completed`. Skip missing, reversed or cross-turn values.
This measures enqueue to the first completed write, which can contain silence.

For example, 950 ms minus 600 ms gives 350 ms. Paste this synthetic example into
**Open trace**. For your own data, replace 350 with the difference and remove
`"synthetic":true,`. Keep the original snapshot out of the viewer.

```json
{"version":1,"synthetic":true,"turns":[{"events":{"enqueued":0,"device_write":350}}]}
```

## Import existing latency markers

For partial traces, extract first-sentence `[LATENCY]` lines with matching
`id` values from one run. Try the [synthetic log](../examples/amadeus-markers.txt)
first. It should end at a playback marker at 1,012.1 ms. The
[clock](https://github.com/Code-Amadeus/Amadeus/blob/e27f274ce9394cac4234335c5ec516ced0dcdbe0/tts/latency_clock.py#L12-L47)
starts at the LLM request and emits nothing without an anchor. A
[`first_play` marker](https://github.com/Code-Amadeus/Amadeus/blob/e27f274ce9394cac4234335c5ec516ced0dcdbe0/tts/playback.py#L999-L1034)
can precede a [failed write](https://github.com/Code-Amadeus/Amadeus/blob/e27f274ce9394cac4234335c5ec516ced0dcdbe0/tts/playback.py#L201-L218).
Keep successful signal delivery and acoustic playback unknown in this case.
The parser reads existing markers. It cannot turn tracing on. At the pinned
revision, source search found the clock setter only at its definition.
Confirm that your build emits markers before depending on this path.

| Amadeus stage | Turngap key |
| --- | --- |
| `first_sentence_enqueued` | `enqueued` |
| `first_sentence_dequeued` | `tts_dispatch` (can include checks and grouping after leaving the queue) |
| `first_tts_enter` | `tts_start` (local entry, before request preparation) |
| `first_chunk_generated` | `audio_ready` (possibly cached) |
| `first_play` | `playback_marker` |

The [existing report](https://github.com/Code-Amadeus/Amadeus/blob/e27f274ce9394cac4234335c5ec516ced0dcdbe0/tools/e2e_chain_report.py#L112-L158)
uses a round delimiter. Turngap groups by sentence ID and skips ambiguous
groups. It also keeps the LLM request origin separate from the benchmark's
`chat.send` origin. An ID reused across sessions can produce a false match,
so import one run at a time.

In Amadeus logs, `first_sentence_dequeued` maps to `tts_dispatch` because scheduling checks and grouping can occur after the queue take. Measuring queue wait alone requires a separate `dequeued` timestamp.
