"""Fetch the public model data once with integrity checking before the event."""
import argparse
import hashlib
import os
import ssl
import tempfile
from pathlib import Path
from urllib.request import urlopen

import certifi

ROOT = "https://huggingface.co/"
WHISPER = ROOT + "ggerganov/whisper.cpp/resolve/main/"
PIPER = ROOT + "rhasspy/piper-voices/resolve/main/en/en_US/lessac/medium/"
FILES = {
    "ggml-base.bin": (WHISPER, "60ed5bc3dd14eea856493d334349b405782ddcaf0028d4b5df4088345fba2efe", 147951465),
    "ggml-small.bin": (WHISPER, "1be3a9b2063867b937e64e2ec7483364a79917e157fa98c5d94b5c1fffea987b", 487601967),
    "ggml-small-q5_1.bin": (WHISPER, "ae85e4a935d7a567bd102fe55afc16bb595bdb618e11b2fc7591bc08120411bb", 190085487),
    "ggml-medium-q5_0.bin": (WHISPER, "19fea4b380c3a618ec4723c3eef2eb785ffba0d0538cf43f8f235e7b3b34220f", 539212467),
    "ggml-large-v3-q5_0.bin": (WHISPER, "d75795ecff3f83b5faa89d1900604ad8c780abd5739fae406de19f23ecd98ad1", 1081140203),
    "en_US-lessac-medium.onnx": (PIPER, "5efe09e69902187827af646e1a6e9d269dee769f9877d17b16b1b46eeaaf019f", 63201294),
    "en_US-lessac-medium.onnx.json": (PIPER, "c67cea2c9a7a6501d89f7b2cdff411bc49e54a28", 4885),
}


def matches(path, expected, size):
    if not path.is_file() or path.stat().st_size != size:
        return False
    if len(expected) == 40:
        raw = path.read_bytes()
        return hashlib.sha1(f"blob {len(raw)}\0".encode() + raw).hexdigest() == expected
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest() == expected


def fetch(dest, names, offline):
    dest.mkdir(parents=True, exist_ok=True)
    tls = ssl.create_default_context(cafile=certifi.where())
    for name in names:
        root, expected, size = FILES[name]
        path = dest / name
        if matches(path, expected, size):
            continue
        if offline:
            raise RuntimeError(f"Missing or damaged asset: {name}. Run Preparar first.")
        print(f"Downloading {name} ({size//1000000} MB)", flush=True)
        tmp = None
        try:
            with tempfile.NamedTemporaryFile(dir=dest, delete=False) as out:
                tmp = Path(out.name)
                with urlopen(root + name, timeout=45, context=tls) as response:
                    count = 0
                    while block := response.read(1024 * 1024):
                        count += len(block)
                        if count > size:
                            raise ValueError(f"Invalid size for {name}")
                        out.write(block)
            if not matches(tmp, expected, size):
                raise ValueError(f"Checksum mismatch for {name}")
            os.replace(tmp, path)
        finally:
            if tmp:
                tmp.unlink(missing_ok=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    parser.add_argument("--base-only", action="store_true")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--with-small", action="store_true")
    parser.add_argument("--with-medium", action="store_true")
    parser.add_argument("--with-large", action="store_true")
    args = parser.parse_args()
    names = ["ggml-base.bin", "en_US-lessac-medium.onnx", "en_US-lessac-medium.onnx.json"]
    if not args.base_only:
        names.append("ggml-small-q5_1.bin")
    if args.with_small:
        names.append("ggml-small.bin")
    if args.with_medium:
        names.append("ggml-medium-q5_0.bin")
    if args.with_large:
        names.append("ggml-large-v3-q5_0.bin")
    fetch(args.directory, names, args.check)
