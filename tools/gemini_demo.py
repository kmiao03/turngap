"""Exercise Google's unmodified Gemini Live native audio quickstart offline.

Run through Turngap in a fresh process with the upstream quickstarts directory
on sys.path. The application owns its input, queues and playback. This fixture
stands in for the Gemini service and never imports its SDK.
"""
import argparse
import asyncio
import math
import struct
import sys
from contextlib import asynccontextmanager
from types import ModuleType, SimpleNamespace


def voiced_frame():
    """20 ms of synthetic voiced PCM16 at 24 kHz, with a 200 Hz fundamental."""
    phase = 2 * math.pi * 200 / 24000
    samples = (int(5000 * math.sin(i * phase) + 2000 * math.sin(3 * i * phase))
               for i in range(480))
    return struct.pack("<480h", *samples)


class OfflinePeer:
    def __init__(self, delay):
        self.delay = delay
        self.quiet_blocks = None
        self.endpoint = asyncio.Event()
        self.sent = asyncio.Event()

    @asynccontextmanager
    async def connect(self, **kwargs):
        yield self

    async def send_realtime_input(self, *, audio):
        if self.endpoint.is_set():
            return
        pcm = audio["data"]
        energy = sum(sample ** 2 for (sample,) in struct.iter_unpack("<h", pcm))
        if energy > (0.01 * 32768) ** 2 * (len(pcm) // 2):
            self.quiet_blocks = 0
        elif self.quiet_blocks is not None:
            self.quiet_blocks += 1
            if self.quiet_blocks == 2:
                self.endpoint.set()

    async def receive(self):
        await self.endpoint.wait()
        await asyncio.sleep(self.delay)
        silence, signal = bytes(960), voiced_frame()
        for frame in (silence, silence, signal, signal, signal):
            yield SimpleNamespace(data=frame, text=None)
            await asyncio.sleep(0.020)
        self.sent.set()
        # The quickstart discards unplayed frames when an iterator ends.
        await asyncio.Event().wait()


async def run(delay, written):
    peer = OfflinePeer(delay)
    # The quickstart constructs genai.Client at import time. Resolve that
    # import to an in-memory provider before any upstream code executes.
    google = ModuleType("google")
    google.genai = SimpleNamespace(
        Client=lambda **kwargs: SimpleNamespace(aio=SimpleNamespace(live=peer))
    )
    sys.modules["google"] = google
    from Get_started_LiveAPI_NativeAudio import AudioLoop

    app = asyncio.create_task(AudioLoop().run())
    try:
        async with asyncio.timeout(8 + delay):
            while not (peer.sent.is_set() and written.is_set()):
                if app.done():
                    await app
                    raise RuntimeError("AudioLoop exited before the virtual reply was written")
                await asyncio.sleep(0.010)
    finally:
        app.cancel()
        await asyncio.gather(app, return_exceptions=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--delay-ms", type=int, default=0,
                        help="Extra peer delay after two quiet input blocks")
    args = parser.parse_args()
    if args.delay_ms < 0:
        parser.error("--delay-ms must be nonnegative")
    audio = sys.modules.get("pyaudio")
    if not getattr(audio, "TURNGAP_VIRTUAL", False):
        raise SystemExit("Virtual PyAudio is required. Refusing to open physical audio devices.")
    asyncio.run(run(args.delay_ms / 1000, audio.TURNGAP_SIGNAL))


if __name__ == "__main__":
    main()
