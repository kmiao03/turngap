# Bringing a trace into Turngap

For a reproducible bug report, keep the failing turn and a control with the same
start and end events. Record elapsed milliseconds on one clock. Use local turn
numbers and omit prompts, transcripts, audio and account identifiers.

To **generate** an offline trace with an unmodified Amadeus checkout or Google's
Gemini Live audio client, use the [virtual PyAudio probe](pyaudio.md).

## Amadeus · direct import

Download the [published Fish benchmark](https://github.com/Code-Amadeus/Amadeus/blob/e27f274ce9394cac4234335c5ec516ced0dcdbe0/docs/fish_audio_benchmark_2026-09-17.json#L354-L393)
and open the JSON file in Turngap. Only `e2e.trials` measures from `chat.send`
to the call to write the first non-silent PortAudio buffer. The [standalone synthesis trials and ASR quality checks](https://github.com/Code-Amadeus/Amadeus/blob/e27f274ce9394cac4234335c5ec516ced0dcdbe0/docs/fish_audio_websocket.md#L109-L149)
use different clocks or inputs. These samples cannot establish a warmup benefit.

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

**Possible upstream test.** Extend the [fake device tests](https://github.com/Code-Amadeus/Amadeus/blob/e27f274ce9394cac4234335c5ec516ced0dcdbe0/tests/test_playback_mouth_timing.py#L188-L269).
Accept silence, then fail the first voiced write. Compare with a successful run.
Both may detect voice, but only one should report a successful voiced write.
This keeps the [model-free test path](https://github.com/Code-Amadeus/Amadeus/blob/main/ROADMAP.md#source-alpha-setup-and-diagnosability)
intact. [Contribution guidance](https://github.com/Code-Amadeus/Amadeus/blob/main/CONTRIBUTING.md#choose-the-right-path)
allows a focused test or fix directly and requires an issue before changing a
public schema or API. [Issue #278](https://github.com/Code-Amadeus/Amadeus/issues/278#issuecomment-6666563201)
covers a separate Fish pool proposal with cold/warm and lifecycle tests.

## Pipecat and LiveKit Agents · manual conversion

Both frameworks already provide detailed diagnostics. To reproduce a single
delay outside the original session, convert one measured interval to Turngap
JSON. The Python example runs offline. Neither SDK is bundled.

```python
import json
import math

def print_reply(seconds):
    if seconds is None or not math.isfinite(seconds) or seconds < 0:
        return  # Skip missing measurements and overlapping speech.
    events = {"speech_end": 0, "playback_marker": round(seconds * 1000, 3)}
    print(json.dumps({"version": 1, "turns": [{"id": "1", "events": events}]}))

print_reply(0.825)  # Synthetic example. Save this one line as reply.json.
```

The example should show **825 ms** with no intermediate measurements. For an
existing Python application, replace the synthetic call with one of these
handlers. Save one output line per file. The handlers were checked with
synthetic events only. Both frameworks report software signals. Neither
establishes what reached the listener.

### Pipecat

Attach this to your [UserBotLatencyObserver](https://docs.pipecat.ai/api-reference/server/utilities/observers/user-bot-latency-observer).
It measures from VAD-adjusted speech end to [BotStartedSpeakingFrame](https://github.com/pipecat-ai/pipecat/blob/319672ba74ec6640ee5a0c8e53d9ca8ebed16270/src/pipecat/observers/user_bot_latency_observer.py#L963-L999).
Greeting latency has a separate event.

```python
@latency_observer.event_handler("on_latency_measured")
async def export_reply(observer, latency):
    print_reply(latency)
```

### LiveKit Agents

On an existing [AgentSession](https://docs.livekit.io/testing/observability/data/#per-turn-latency),
read the assistant's `e2e_latency` in seconds. The [Python pipeline](https://github.com/livekit/agents/blob/821c25c45f778d4f5acf7717469a0ecd8c96f4d6/livekit-agents/livekit/agents/voice/agent_activity.py#L4826-L4837)
subtracts user speech end from the agent's reported speaking start.

```python
from livekit.agents.llm import ChatMessage

@session.on("conversation_item_added")
def export_reply(event):
    item = event.item
    if isinstance(item, ChatMessage) and item.role == "assistant":
        print_reply(item.metrics.get("e2e_latency"))
```

Use Pipecat's `on_latency_breakdown` or [LiveKit session traces](https://docs.livekit.io/reference/agents/session-traces/)
to investigate further. Only add intermediate events with a shared time origin.
Adding independent service durations can double-count overlapping work.
