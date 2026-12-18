"""Optional offline integration test of the unmodified Gemini Live client and SDK.

Run python -I -B tests/check_gemini.py after obtaining the pinned sample and
installing its test dependencies. Only this test knows the provider protocol.
"""
import asyncio
import base64
from datetime import datetime, timedelta, timezone
from ipaddress import ip_address
import json
import logging
import math
import os
from pathlib import Path
import ssl
import struct
import sys
from tempfile import NamedTemporaryFile, TemporaryDirectory

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from websockets.asyncio.server import serve

HOST = "127.0.0.1"
DUMMY = "turngap-local-test-only"


def local_tls(cert_path):
    # google-genai 2.6.0 forces wss for API-key sessions. Only this child trusts
    # the temporary leaf. The private key file closes before the child starts.
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, HOST)])
    now = datetime.now(timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(minutes=1))
            .not_valid_after(now + timedelta(minutes=5))
            .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ip_address(HOST))]), False)
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), True)
            .sign(key, hashes.SHA256()))
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    with NamedTemporaryFile(dir=cert_path.parent, delete_on_close=False) as f:
        f.write(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                  serialization.NoEncryption()))
        f.close()
        context.load_cert_chain(cert_path, f.name)
    return context


async def reply(ws):
    if ws.request.headers.get("x-goog-api-key") != DUMMY:
        raise ValueError
    setup = json.loads(await ws.recv())["setup"]
    if not setup["model"] or "AUDIO" not in setup["generationConfig"]["responseModalities"]:
        raise ValueError
    await ws.send('{"setupComplete":{}}')
    quiet = None
    while quiet != 2:
        blob = json.loads(await ws.recv())["realtime_input"]["audio"]
        pcm = base64.b64decode(blob["data"], altchars=b"-_", validate=True)
        if not pcm or not blob["mimeType"].startswith("audio/pcm"):
            raise ValueError
        if any(abs(x) > 327.68 for x, in struct.iter_unpack("<h", pcm)):
            quiet = 0
        elif quiet is not None:
            quiet += 1
    # Three 20 ms blocks of mono PCM16. Leave the turn open to avoid the
    # quickstart clearing its playback queue before the signal gets written.
    tone = struct.pack("<480h", *(round(5000 * math.sin(math.tau * i / 120)) for i in range(480)))
    for frame in (bytes(960), bytes(960), tone):
        part = {"inlineData": {"mimeType": "audio/pcm;rate=24000",
                               "data": base64.b64encode(frame).decode("ascii")}}
        await ws.send(json.dumps({"serverContent": {"modelTurn": {"parts": [part]}}}))
        if frame is not tone:
            await asyncio.sleep(0.020)


async def run(home):
    root = Path(__file__).resolve().parents[1]
    client = root / "local/gemini/quickstarts/Get_started_LiveAPI_NativeAudio.py"
    command = [sys.executable, "-I", "-B", str(root / "turngap.pyz"),
               "--pass-env", "GEMINI_API_KEY", "--pass-env", "GOOGLE_GEMINI_BASE_URL",
               "--pass-env", "SSL_CERT_FILE", str(client)]
    sent = asyncio.Event()

    async def handle(ws):
        try:
            await reply(ws)
            sent.set()
            await ws.wait_closed()
        except Exception:
            await ws.close(1008, "Local fixture rejected the exchange")

    cert = Path(home) / "peer.pem"
    logger = logging.getLogger("turngap.fixture")
    logger.disabled = True
    async with serve(handle, HOST, 0, ssl=local_tls(cert), logger=logger, close_timeout=1) as server:
        port = server.sockets[0].getsockname()[1]
        env = {k: v for k, v in os.environ.items() if k.upper() in {"SYSTEMROOT", "WINDIR", "PATH"}}
        env.update(GEMINI_API_KEY=DUMMY, GOOGLE_GEMINI_BASE_URL=f"https://{HOST}:{port}",
                   SSL_CERT_FILE=str(cert), HOME=home, USERPROFILE=home, TEMP=home, TMP=home,
                   NO_PROXY="*", NETRC=os.devnull, PYTHON_DOTENV_DISABLED="1")
        proc = await asyncio.create_subprocess_exec(
            *command, env=env, stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE)
        output, _ = await proc.communicate()
        if proc.returncode:
            raise SystemExit(proc.returncode)
        if not sent.is_set():
            raise SystemExit("Missing setup, active input, two quiet blocks or synthetic reply")
        turn = json.loads(output)["turns"][0]
        audio = turn["virtual_audio"]
        if (audio["input_hz"], audio["output_hz"], audio["silent_frames"],
            audio["offset_in_signal_block"]) != (16000, 24000, 960, 2):
            raise SystemExit("Unexpected input or output format / reply timing")
        print(json.dumps(json.loads(output), indent=2))


if __name__ == "__main__":
    with TemporaryDirectory(prefix="turngap-peer-") as home:
        asyncio.run(run(home))
