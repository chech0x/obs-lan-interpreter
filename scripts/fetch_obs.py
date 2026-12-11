"""Download only pinned OBS release assets and verify cached copies before use."""
import argparse
import hashlib
import json
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = json.loads((ROOT / "obs/buildspec.json").read_text(encoding="utf-8"))


def sha256(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def fetch(target):
    artifact = MANIFEST["assets"][target]
    directory = ROOT / ".obs-lab/downloads"
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / artifact["file"]
    if path.exists() and sha256(path) == artifact["sha256"]:
        return path
    pending = path.with_suffix(path.suffix + ".part")
    url = artifact.get("url") or f"https://github.com/obsproject/obs-studio/releases/download/{MANIFEST['version']}/{path.name}"
    try:
        subprocess.run(
            ["curl", "--fail", "--silent", "--show-error", "--location", "--retry", "3",
             "--max-time", "240", "--proto", "=https", "--proto-redir", "=https",
             "--output", str(pending), url],
            check=True,
        )
        if sha256(pending) != artifact["sha256"]:
            raise RuntimeError(f"OBS asset checksum mismatch: {path.name}")
        os.replace(pending, path)
    finally:
        pending.unlink(missing_ok=True)
    return path


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("target", choices=MANIFEST["assets"])
    options = parser.parse_args()
    print(fetch(options.target))
