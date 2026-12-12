"""Fetch a pinned LJSpeech Medium pair into a user-owned cache; never bundle it."""
from pathlib import Path
import argparse
import os
import signal
import tempfile
import time

from mac_assets import Cancelled, fetch_one, matches

NAME = "en_US-ljspeech-medium.onnx"
SOURCE = "https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/en/en_US/ljspeech/medium/"
ENTRIES = {
    NAME: (SOURCE, "6f52a751e2349abe7a76735eb09dc1875298c77ea2342ffd2fef79ff81b87f22", 63531379),
    NAME + ".json": (SOURCE, "141d612cc0a95ed7efc1ca936b845c2364967f2e9217c5dbfcf69fc4d6c65860", 4972),
}


def checked_voice(directory, entries=ENTRIES, voice_name=NAME):
    directory = Path(directory)
    if directory.is_symlink():
        return None
    if all(not (directory / name).is_symlink() and matches(directory / name, sha, size)
           for name, (_, sha, size) in entries.items()):
        return directory / voice_name
    return None


def ensure_voice(directory, stage, *, current=lambda: True, fetch=fetch_one,
                 entries=ENTRIES, voice_name=NAME):
    """Download into disposable staging; a verified pair is required to activate."""
    directory, stage = Path(directory), Path(stage)
    if not current():
        raise Cancelled()
    existing = checked_voice(directory, entries, voice_name)
    if existing is not None:
        return existing
    if directory.is_symlink() or stage.is_symlink() or directory.resolve() == stage.resolve():
        raise ValueError("Voice requires a private cache distinct from staging")
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    for name, entry in entries.items():
        fetch(stage, name, entry, current=current)
    if checked_voice(stage, entries, voice_name) is None:
        raise ValueError("LJSpeech voice failed integrity verification")
    if not current():
        raise Cancelled()
    # Only the session-lock owner uses this cache. Even after a crash between
    # these replacements the next launch validates the whole pair first.
    for name in entries:
        os.replace(stage / name, directory / name)
    return checked_voice(directory, entries, voice_name)


def provision_voice(work, cache, owner_gone, spawn, retire, wait, set_status, *,
                    validate=checked_voice, timeout=90., clock=time.monotonic):
    """Prepare at most one download at a time; wait for an explicit retry."""
    while not owner_gone():
        try:
            existing = validate(cache)
        except OSError:
            existing = None
        if existing is not None and not owner_gone():
            return existing
        if owner_gone():
            break
        set_status(work, "preparing-voice")
        with tempfile.TemporaryDirectory(prefix="voice-", dir=work) as tmp:
            child = None
            result = None
            try:
                child = spawn(Path(tmp))
                deadline = clock() + timeout
                while not owner_gone() and clock() < deadline:
                    result = child.poll()
                    if result is not None:
                        break
                    wait(min(.1, max(0., deadline - clock())))
            except OSError:
                pass
            finally:
                if child is not None:
                    retire(child)
            if owner_gone():
                break
            if result == 0:
                try:
                    existing = validate(cache)
                except OSError:
                    existing = None
                if existing is not None and not owner_gone():
                    return existing
        set_status(work, "voice-error")
        marker = work / "retry-voice"
        while not owner_gone() and not marker.is_file():
            wait(.2)
        marker.unlink(missing_ok=True)
    set_status(work, "stopped")
    return None


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    parser.add_argument("--stage", type=Path)
    args = parser.parse_args()
    stopped = False
    def stop(*_):
        global stopped
        stopped = True
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, stop)
    current = lambda: not stopped
    args.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        if args.stage:
            result = ensure_voice(args.directory, args.stage, current=current)
        else:
            with tempfile.TemporaryDirectory(prefix="voice-", dir=args.directory.parent) as tmp:
                result = ensure_voice(args.directory, Path(tmp), current=current)
        if result is None:
            parser.exit(1, "LJSpeech assets failed integrity verification\n")
    except Cancelled:
        parser.exit(2, "Voice preparation canceled\n")
