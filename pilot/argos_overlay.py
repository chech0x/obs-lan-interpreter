"""Pinned optional wheel overlay, wholly separate from the live Python prefix."""
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import re
import ssl
import subprocess
import sys
from urllib.parse import urlsplit
from urllib.request import urlopen

import certifi

LIMIT = 120 * 1024 * 1024


def lock_entries(lock):
    raw = Path(lock).read_bytes()
    items = []
    seen = set()
    for line in raw.decode("ascii").splitlines():
        digest, name, url = line.split()
        parsed = urlsplit(url)
        if (not re.fullmatch(r"[a-f0-9]{64}", digest) or
                not re.fullmatch(r"[A-Za-z0-9._+-]+\.whl", name) or name in seen or
                parsed.scheme != "https" or parsed.netloc != "files.pythonhosted.org" or
                not parsed.path.startswith("/packages/") or not parsed.path.endswith("/"+name) or
                parsed.query or parsed.fragment):
            raise ValueError("Unexpected Argos wheel lock entry")
        items.append((digest, name, url))
        seen.add(name)
    if len(items) != 9:
        raise ValueError("Incomplete Argos dependency lock")
    prefix = f"{sys.implementation.cache_tag}-{sys.platform}"
    return prefix + "-" + sha256(raw).hexdigest(), items


def inventory(site):
    records = {}
    for path in sorted(site.rglob("*")):
        if path.is_symlink():
            raise ValueError("Unexpected symbolic link in Argos overlay")
        if path.is_file():
            with path.open("rb") as src:
                records[path.relative_to(site).as_posix()] = file_digest(src, "sha256").hexdigest()
    return records


def cached(base, lock):
    key, _ = lock_entries(lock)
    root = Path(base) / key
    if root.is_symlink() or Path(base).is_symlink():
        return None
    try:
        manifest = root / "payload.json"
        site = root / "site"
        if not site.is_dir() or site.is_symlink() or manifest.is_symlink():
            return None
        records = inventory(site)
        if records and json.loads(manifest.read_text()) == {"lock": key, "files": records}:
            return site
    except (OSError, ValueError):
        pass
    return None


def fetch(url, target, digest):
    count = 0
    tls = ssl.create_default_context(cafile=certifi.where())
    with urlopen(url, context=tls, timeout=15) as src, target.open("xb") as output:
        final = urlsplit(src.geturl())
        if final.scheme != "https" or final.netloc != "files.pythonhosted.org":
            raise ValueError("Unexpected Argos wheel redirect")
        while chunk := src.read(256 * 1024):
            count += len(chunk)
            if count > LIMIT:
                raise ValueError("Argos wheel exceeded maximum size")
            output.write(chunk)
    with target.open("rb") as src:
        if file_digest(src, "sha256").hexdigest() != digest:
            raise ValueError("Argos wheel failed its SHA-256 check")


def install(wheels, site):
    subprocess.run([sys.executable, "-E", "-s", "-B", "-m", "pip", "--isolated",
                    "install", "--no-index", "--no-cache-dir", "--no-deps", "--require-hashes",
                    "--only-binary=:all:", "--no-compile", "--target", str(site),
                    "-r", "pinned.txt"], cwd=wheels, check=True, timeout=60)


def smoke(site):
    subprocess.run([sys.executable, "-E", "-s", "-B", "-c", """
from pathlib import Path
import sys
site = Path(sys.argv[1]).resolve(strict=True)
sys.path.append(str(site))
import ctranslate2, sacremoses, subword_nmt
from importlib.metadata import version
for module, distribution, pin in ((ctranslate2,'ctranslate2','4.9.2'),
                                  (sacremoses,'sacremoses','0.1.1'),
                                  (subword_nmt,'subword-nmt','0.3.8')):
    actual = getattr(module, '__file__', None)
    paths = [Path(actual).resolve()] if actual else [Path(p).resolve() for p in module.__path__]
    assert paths and all(p.is_relative_to(site) for p in paths)
    assert version(distribution) == pin
""", str(site)], check=True, timeout=25)


def prepare(base, lock, staging, *, retrieve=fetch, install_wheels=install, verify_imports=smoke):
    base, staging = Path(base), Path(staging)
    key, entries = lock_entries(lock)
    destination = base / key
    if base.is_symlink() or destination.is_symlink():
        raise ValueError("Argos overlay must be in a private cache")
    if site := cached(base, lock):
        return site  # Exact published bytes; do not require network.
    wheels = staging / "wheels"
    pending = staging / "overlay"
    site = pending / "site"
    wheels.mkdir()
    site.mkdir(parents=True)
    pins = []
    for digest, name, url in entries:
        retrieve(url, wheels / name, digest)
        pins.append(f"./{name} --hash=sha256:{digest}")
    (wheels / "pinned.txt").write_text("\n".join(pins) + "\n", encoding="ascii")
    install_wheels(wheels, site)
    verify_imports(site)
    records = inventory(site)
    if not records:
        raise ValueError("Argos overlay is empty")
    (pending / "payload.json").write_text(json.dumps({"lock": key, "files": records}))
    base.mkdir(mode=0o700, exist_ok=True)
    if destination.exists():
        # Dedicated versioned cache directory only; old data is quarantined
        # inside this attempt's scratch and removed with that scratch.
        os.replace(destination, staging / "damaged-overlay")
    os.replace(pending, destination)
    return destination / "site"


def publish(work, site):
    descriptor = work / "argos-overlay"
    temp = descriptor.with_suffix(".new")
    temp.write_text(str(site.resolve()), encoding="utf-8")
    temp.replace(descriptor)


def activate(marker):
    """Lazily load a location announced by this session's trusted supervisor."""
    if not marker:
        return
    marker = Path(marker)
    descriptor = marker.with_name("argos-overlay")
    if not descriptor.is_file():
        return  # Bundled dependency test mode.
    root = (marker.parent.parent / "argos-overlay").resolve(strict=True)
    site = Path(descriptor.read_text(encoding="utf-8")).resolve(strict=True)
    if site.name != "site" or site.parent.parent != root or not site.is_dir():
        raise ValueError("Argos overlay escaped the private cache")
    if str(site) not in sys.path:
        sys.path.append(str(site))
