"""Pinned LJSpeech Medium model for non-redistributed native CI smoke only."""
from pathlib import Path
import argparse

from mac_assets import fetch_one, matches

NAME = "en_US-ljspeech-medium.onnx"
SOURCE = "https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/en/en_US/ljspeech/medium/"
ENTRIES = {
    NAME: (SOURCE, "6f52a751e2349abe7a76735eb09dc1875298c77ea2342ffd2fef79ff81b87f22", 63531379),
    NAME + ".json": (SOURCE, "141d612cc0a95ed7efc1ca936b845c2364967f2e9217c5dbfcf69fc4d6c65860", 4972),
}


def checked_voice(directory):
    directory = Path(directory)
    if all(matches(directory / name, sha, size)
           for name, (_, sha, size) in ENTRIES.items()):
        return directory / NAME
    return None


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    for name, entry in ENTRIES.items():
        fetch_one(args.directory, name, entry)
    if checked_voice(args.directory) is None:
        parser.exit(1, "LJSpeech assets failed integrity verification\n")
