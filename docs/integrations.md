# Integrations

Turngap accepts [JSON traces](traces.md) with two or more timestamps on a common clock. Open `turngap.html` and select **Open trace**. For an offline example, load [first-signal.json](../examples/first-signal.json).

| Audio path | Integration | Scope |
| --- | --- | --- |
| Python with blocking mono PyAudio | [CLI launcher](pyaudio.md) | Synthetic input and virtual output in one process |
| Custom application | [Record a turn](traces.md#minimal-python-example) | Existing timestamps or application instrumentation |
| Pipecat | [Latency observer](#pipecat) | Convert a speaking event to JSON |
| LiveKit Agents | [Session metrics](#livekit-agents) | Convert a reply duration to JSON |
| Gemini Live | [Offline test](validation.md#gemini-live-with-the-google-sdk) | Original client and SDK with a simulated service |
| Amadeus | [Benchmark and logs](amadeus.md) · [Offline test](validation.md#amadeus-with-local-service-fixtures) | Import existing traces or use a controlled scenario |

## Converting a reply duration

Use this helper to convert a measured duration in seconds to a single Turngap trace. The sample runs offline. Neither SDK is bundled.

```python
import json
import math

def print_reply(seconds, *, synthetic=False):
    if seconds is None or not math.isfinite(seconds) or seconds < 0:
        return  # Skip missing measurements and overlapping speech.
    events = {"speech_end": 0, "playback_marker": round(seconds * 1000, 3)}
    print(json.dumps({"version": 1, "synthetic": synthetic, "turns": [{"events": events}]}))

print_reply(0.825, synthetic=True)  # Synthetic example. Save this one line as reply.json.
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
