"""Drive one Amadeus voice turn with virtual PyAudio and loopback model peers.

Run in a fresh process with the Amadeus checkout on sys.path and virtual
PyAudio already installed in sys.modules. All audio and text are synthetic.
"""
import argparse
import asyncio
import json
import math
import os
import struct
import sys
from concurrent.futures import ThreadPoolExecutor


def configure():
    """Use the probe's clean environment and select only the local peers."""
    os.environ.update(
        AMADEUS_PRE_TRANSLATION_ENABLED="0", FIRST_SENTENCE_AUDIO_CACHE_ENABLED="0",
        AEC_DEBUG_CAPTURE="0", AEC_REALTIME_ENABLED="0", USE_EXPERIMENTAL_TTS_STREAM="1",
        LLM_PROVIDER="local", LOCAL_LLM_TYPE="ollama", TTS_BACKEND="fish_audio",
    )


async def ollama(request):
    from aiohttp import web

    await request.read()
    response = web.StreamResponse(headers={"Content-Type": "application/x-ndjson"})
    await response.prepare(request)
    for text, done in [("Hel", False), ("lo.", True)]:
        await asyncio.sleep(0.015)
        event = {"message": {"role": "assistant", "content": text}, "done": done}
        await response.write((json.dumps(event) + "\n").encode())
    await response.write_eof()
    return response


def capture_transcript(mic):
    """Use Amadeus energy endpointing, then substitute a fixed ASR result."""
    from config import settings

    audio = mic.capture_utterance(
        vad_model=None, timeout_s=4, threshold=settings.ASR_VAD_THRESHOLD,
        min_silence_ms=settings.ASR_VAD_SILENCE_MS, speech_pad_ms=settings.ASR_SPEECH_PAD_MS,
        min_speech_ms=settings.ASR_MIN_SPEECH_MS, max_speech_sec=settings.ASR_MAX_SPEECH_SECONDS,
        preroll_ms=settings.ASR_PREROLL_MS, energy_start_rms=settings.ASR_ENERGY_START_RMS,
        energy_end_rms=settings.ASR_ENERGY_END_RMS, energy_end_ms=settings.ASR_ENERGY_END_MS,
    )
    if audio is None or not audio.size:
        raise RuntimeError("No synthetic utterance detected")
    return "Hello."


async def run_case(case):
    import msgpack
    from websockets.asyncio.server import serve
    from asr.mic_input_service import MicInputService
    from core.chat_runtime import ChatRuntime
    from llm import client
    from server.cooperative_delivery import query_role_messages
    from tts import pipeline
    from tts.backend import TTSRuntimeAdapter
    from tts.backends.fish_audio import FishAudioTTSBackend
    from tts.mouth_signal import MouthSignalRouter
    from tts.playback import PlaybackManager, StreamPlayerWithBuffer
    from tts.sentence_state import sentence_state_manager

    async def handshake(connection, request):
        if case == "slow-connect":
            await asyncio.sleep(0.150)

    async def fish(ws):
        for expected in ("start", "text", "flush", "stop"):
            if msgpack.unpackb(await ws.recv(), raw=False)["event"] != expected:
                raise RuntimeError("Unexpected Fish request sequence")
        if case == "slow-response":
            await asyncio.sleep(0.150)
        # Mono PCM16LE at 44.1 kHz. Four silent windows and six signal windows.
        signal = (int(5000 * math.sin(math.tau * 200 * i / 44100)) for i in range(441 * 6))
        pcm = bytes(2 * 441 * 4) + struct.pack("<2646h", *signal)
        await ws.send(msgpack.packb({"event": "audio", "audio": pcm}, use_bin_type=True))
        await ws.send(msgpack.packb({"event": "finish", "reason": "stop"}, use_bin_type=True))

    async with serve(fish, "127.0.0.1", 0, process_request=handshake) as server:
        backend = FishAudioTTSBackend(
            ws_url=f"ws://127.0.0.1:{server.sockets[0].getsockname()[1]}/v1/tts/live",
            api_key="loopback-only", model="synthetic", reference_id="test", timeout_seconds=3,
        )
        mic = MicInputService()
        player = StreamPlayerWithBuffer(MouthSignalRouter())
        playback = PlaybackManager(player)
        finished = asyncio.Event()
        playback.on_turn_playback_complete = finished.set
        sentence_state_manager.begin_turn()
        queue = asyncio.Queue()
        chat = ChatRuntime()
        chat.configure(pending_sentence_items=queue, playback_manager=playback)
        stream = chat.begin_role_text_stream(turn_id=case)
        with ThreadPoolExecutor(max_workers=2) as pool:
            pipeline.configure(
                tts_runtime=TTSRuntimeAdapter(backend), tts_executor=pool, player=player,
                playback_manager=playback, pending_sentence_items=queue,
                exp_tts_semaphore=asyncio.Semaphore(1),
            )
            workers = [asyncio.create_task(pipeline.play_sentence_worker()),
                       asyncio.create_task(playback.run())]
            try:
                transcript = await asyncio.to_thread(capture_transcript, mic)
                await stream.prepare()
                messages = [{"role": "system", "content": "Reply briefly."},
                            {"role": "user", "content": transcript}]
                await query_role_messages(client.remote_llm_messages_query, messages,
                                          on_text=stream.feed, turn_id=case,
                                          json_output=False, timeout=3)
                receipt = await stream.finish()
                if receipt.get("sentence_count") != 1:
                    raise RuntimeError("Expected one queued sentence")
                await finished.wait()
                await playback.player_is_ready.wait()
                if pipeline._synthesis_tasks:
                    await asyncio.gather(*tuple(pipeline._synthesis_tasks))
            finally:
                stream.abort()
                for worker in workers:
                    worker.cancel()
                await asyncio.gather(*workers, return_exceptions=True)
                mic.close()
                player.cleanup()
                backend.close()


async def run(case):
    from aiohttp import web

    app = web.Application()
    app.router.add_post("/api/chat", ollama)
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    try:
        await web.TCPSite(runner, "127.0.0.1", 0).start()
        url = f"http://127.0.0.1:{runner.addresses[0][1]}"
        os.environ["LOCAL_LLM_OLLAMA_URL"] = url
        from llm import client

        client.configure(llm_provider="local", local_llm_type="ollama")
        if client.LOCAL_LLM_OLLAMA_URL != url:
            raise RuntimeError("Amadeus did not select the local Ollama peer")
        # The launcher bounds the entire child, including cold application imports.
        await run_case(case)
        print(f"Completed {case}")
    finally:
        await runner.cleanup()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=("control", "slow-connect", "slow-response"), default="control")
    args = parser.parse_args()
    if not getattr(sys.modules.get("pyaudio"), "TURNGAP_VIRTUAL", False):
        raise SystemExit("Virtual PyAudio is required. Refusing to open physical audio devices.")
    configure()
    asyncio.run(run(args.case))


if __name__ == "__main__":
    main()
