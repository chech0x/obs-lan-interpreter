"""Install and verify the pinned public Argos es->en package for the Mac pilot."""
import argparse
import hashlib
import json
import shutil
import ssl
import tempfile
from pathlib import Path
from urllib.request import urlopen
from zipfile import ZipFile

import certifi

VERSION = "1.9"
ARCHIVE = "translate-es_en-1_9.argosmodel"
URLS = ("https://data.argosopentech.com/argospm/v1/" + ARCHIVE,
        "https://argos-net.com/v1/" + ARCHIVE)
SHA256 = "c54df2b62fceaf54a3ce5d97db6bf56efd7940063329f6778f4212d2acb370d4"
SIZE = 285208831
PREFIX = "translate-es_en-1_9/"
FILES = {"bpe.model": 362679, "metadata.json": 161, "model/shared_vocabulary.json": 864016,
         "model/model.bin": 314139617, "model/config.json": 221}
MANIFEST = "archive.sha256"


def verify_archive(archive):
    if archive.is_symlink() or not archive.is_file() or archive.stat().st_size != SIZE:
        return False
    with archive.open("rb") as src:
        return hashlib.file_digest(src, "sha256").hexdigest() == SHA256


def ready(path):
    if not all((path / name).is_file() and (path / name).stat().st_size == n for name, n in FILES.items()):
        return False
    try:
        metadata = json.loads((path / "metadata.json").read_text(encoding="utf-8"))
        return ((path / MANIFEST).read_text(encoding="ascii").strip() == SHA256 and
                (metadata.get("from_code"), metadata.get("to_code"), metadata.get("package_version"))
                == ("es", "en", VERSION))
    except (OSError, ValueError):
        return False


def install(root, cache, *, progress=lambda *_: None):
    root.mkdir(parents=True, exist_ok=True)
    if cache.is_symlink():
        raise ValueError("Refusing a symbolic-link archive cache")
    cache.mkdir(parents=True, exist_ok=True, mode=0o700)
    dest = root / "argos-es-en-1.9"
    if ready(dest):
        return dest
    archive = cache / ARCHIVE
    progress("cache")
    if not verify_archive(archive):
        tls = ssl.create_default_context(cafile=certifi.where())
        print(f"Downloading Argos es-en ({SIZE//1_000_000} MB)", flush=True)
        with tempfile.TemporaryDirectory(dir=cache) as tmp:
            pending = Path(tmp) / "download"
            for attempt, url in enumerate(URLS, 1):
                try:
                    progress(f"download-{attempt}", 0)
                    with pending.open("wb") as out, urlopen(url, timeout=60, context=tls) as response:
                        count = last = 0
                        while block := response.read1(256 * 1024):
                            count += len(block)
                            if count > SIZE:
                                raise ValueError("Invalid Argos download size")
                            out.write(block)
                            if count - last >= 1024 * 1024 or count == SIZE:
                                progress(f"download-{attempt}", count)
                                last = count
                    progress("checksum")
                    if not verify_archive(pending):
                        raise ValueError("Invalid Argos model checksum")
                    pending.replace(archive)
                    break
                except (OSError, ValueError) as exc:
                    print(f"Argos mirror {url.split('/')[2]} failed: {exc}", flush=True)
            else:
                raise RuntimeError("No official Argos mirror supplied the verified model")
    progress("extracting")
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        staging = Path(tmp) / dest.name
        with ZipFile(archive) as package:
            for name, size in FILES.items():
                entry = package.getinfo(PREFIX + name)
                if entry.file_size != size:
                    raise ValueError("Invalid Argos model member")
                out = staging / name
                out.parent.mkdir(parents=True, exist_ok=True)
                with package.open(entry) as src, out.open("wb") as target:
                    shutil.copyfileobj(src, target)
        (staging / MANIFEST).write_text(SHA256 + "\n", encoding="ascii")
        if not ready(staging):
            raise ValueError("Invalid Argos model metadata")
        # Repair only our own known files, without removing unrelated files.
        dest.mkdir(exist_ok=True)
        for name in (*FILES, MANIFEST):
            path = dest / name
            path.parent.mkdir(parents=True, exist_ok=True)
            (staging / name).replace(path)
    return dest


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    model_root = args.directory / "argos-es-en-1.9"
    if args.check:
        if not ready(model_root):
            parser.exit(1, "Argos assets missing or unreadable\n")
    else:
        model_root = install(args.directory, args.cache or args.directory)
    print(model_root)
