"""A synthetic blocking client used by turngap.pyz --demo."""
import sys
import time


def main():
    # Never import a system PyAudio installation, even if run directly.
    audio = sys.modules.get("pyaudio")
    if not getattr(audio, "TURNGAP_VIRTUAL", False):
        raise SystemExit("Run this client with turngap.pyz --demo.")

    wait_ms, silence_ms = map(int, sys.argv[1:])
    pa = audio.PyAudio()
    try:
        mic = pa.open(rate=16000, channels=1, format=audio.paInt16, input=True)
        speaker = pa.open(rate=16000, channels=1, format=audio.paInt16, output=True)
        # The bundled phrase plus the quiet prefix lasts 1.215 s. Read it in
        # one block and echo a short voiced section starting at 550 ms.
        samples = mic.read(16 * 1220)
        reply = samples[2 * 16 * 550 : 2 * 16 * 630]
        time.sleep(wait_ms / 1000)
        speaker.write(bytes(2 * 16 * silence_ms))
        speaker.write(reply)
    finally:
        pa.terminate()


if __name__ == "__main__":
    main()
