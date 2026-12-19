"""Pack the launcher, virtual audio, demo client and synthetic test utterance."""
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile, ZipInfo

HERE = Path(__file__).resolve().parent


def build():
    blob = BytesIO()
    with ZipFile(blob, "w") as bundle:
        for source, name in (("probe.py", "__main__.py"), ("virtual_audio.py", "virtual_audio.py"),
                             ("demo_client.py", "demo_client.py"), ("../examples/hello.wav", "hello.wav")):
            entry = ZipInfo(name)
            entry.create_system = 3
            entry.external_attr = 0o644 << 16
            path = HERE / source
            data = path.read_bytes() if name.endswith(".wav") else path.read_text(encoding="utf-8").encode("utf-8")
            bundle.writestr(entry, data)
    return blob.getvalue()


if __name__ == "__main__":
    (HERE.parent / "turngap.pyz").write_bytes(build())
