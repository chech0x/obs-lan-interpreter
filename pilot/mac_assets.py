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
# The upstream tree is used to review candidates, never queried by a running plugin.
# All ggml assets below have pinned sizes and SHA-256 values from upstream.
WHISPER = ROOT + "ggerganov/whisper.cpp/resolve/5359861c739e955e79d9a303bcbc70fb988958b1/"
PIPER = ROOT + "rhasspy/piper-voices/resolve/main/en/en_US/lessac/medium/"
WHISPER_CATALOG = {
    "tiny": ("be07e048e1e599ad46341c8d2a135645097a538221678b7acdd1b1919c6e1b21", 77691713),
    "base": ("60ed5bc3dd14eea856493d334349b405782ddcaf0028d4b5df4088345fba2efe", 147951465),
    "small": ("1be3a9b2063867b937e64e2ec7483364a79917e157fa98c5d94b5c1fffea987b", 487601967),
    "medium": ("6c14d5adee5f86394037b4e4e8b59f1673b6cee10e3cf0b11bbdbee79c156208", 1533763059),
    "large-v1": ("7d99f41a10525d0206bddadd86760181fa920438b6b33237e3118ff6c83bb53d", 3094623691),
    "large-v2": ("9a423fe4d40c82774b6af34115b8b935f34152246eb19e80e376071d3f999487", 3094623691),
    "large-v3": ("64d182b440b98d5203c4f9bd541544d84c605196c4f7b845dfa11fb23594d1e2", 3095033483),
    "large-v3-turbo": ("1fc70f774d38eb169993ac391eea357ef47c88757ef72ee5943879b7e8e2bc69", 1624555275),
    "tiny.en": ("921e4cf8686fdd993dcd081a5da5b6c365bfde1162e72b08d75ac75289920b1f", 77704715),
    "base.en": ("a03779c86df3323075f5e796cb2ce5029f00ec8869eee3fdfb897afe36c6d002", 147964211),
    "small.en": ("c6138d6d58ecc8322097e0f987c32f1be8bb0a18532a3f88f734d1bbf9c41e5d", 487614201),
    "medium.en": ("cc37e93478338ec7700281a7ac30a10128929eb8f427dda2e865faa8f6da4356", 1533774781),
    "small-q5_1": ("ae85e4a935d7a567bd102fe55afc16bb595bdb618e11b2fc7591bc08120411bb", 190085487),
    "medium-q5_0": ("19fea4b380c3a618ec4723c3eef2eb785ffba0d0538cf43f8f235e7b3b34220f", 539212467),
    "large-v3-q5_0": ("d75795ecff3f83b5faa89d1900604ad8c780abd5739fae406de19f23ecd98ad1", 1081140203),
}
FILES = {
    **{f"ggml-{name}.bin": (WHISPER, sha, size) for name, (sha, size) in WHISPER_CATALOG.items()},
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


class Cancelled(Exception):
    """The latest selection changed; ignore this obsolete request."""


def fetch_one(dest, name, entry, offline=False, progress=None, current=lambda: True):
    if not progress:
        progress = lambda *_: None
    dest.mkdir(parents=True, exist_ok=True)
    root, expected, size = entry
    path = dest / name
    progress("validating", 0, size)
    if matches(path, expected, size):
        if not current():
            raise Cancelled()
        return path
    if offline:
        raise RuntimeError(f"Missing or damaged asset: {name}. Run Preparar first.")
    if not current():
        raise Cancelled()
    tls = ssl.create_default_context(cafile=certifi.where())
    tmp = None
    try:
        progress("downloading", 0, size)
        with tempfile.NamedTemporaryFile(dir=dest, delete=False) as out:
            tmp = Path(out.name)
            with urlopen(root + name, timeout=15, context=tls) as response:
                count = 0
                while block := response.read(256 * 1024):
                    if not current():
                        raise Cancelled()
                    count += len(block)
                    if count > size:
                        raise ValueError(f"Invalid size for {name}")
                    out.write(block)
                    progress("downloading", count, size)
        progress("validating", count, size)
        if not matches(tmp, expected, size):
            raise ValueError(f"Checksum mismatch for {name}")
        if not current():
            raise Cancelled()
        os.replace(tmp, path)
        return path
    finally:
        if tmp:
            tmp.unlink(missing_ok=True)


def fetch(dest, names, offline):
    for name in names:
        def log(phase, count, total):
            if phase == "downloading" and count == 0:
                print(f"Downloading {name} ({total//1000000} MB)", flush=True)
        fetch_one(dest, name, FILES[name], offline, log)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    parser.add_argument("--voice-only", action="store_true")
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
    fetch(args.directory, names[1:3] if args.voice_only else names, args.check)
