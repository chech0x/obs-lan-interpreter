"""Opt-in, verified Argos asset preparation for the native Apple companion."""
import argparse
from importlib.metadata import PackageNotFoundError, version
import os
import sys
from pathlib import Path
import tempfile
import time

from argos_assets import FILES, SIZE, install, ready
from mac_assets import matches
from argos_overlay import prepare as prepare_overlay

DEPENDENCIES = {"ctranslate2": "4.9.2", "sacremoses": "0.1.1", "subword-nmt": "0.3.8"}
HASHES = {
    "bpe.model": "567708133d5a722ac57c1431f9490904d9bcacd85134778e34ca2f901855855e",
    "metadata.json": "976bb0aafb1142b7f2936ed2becad224b47aef619685fb8b17faab81080cc725",
    "model/config.json": "152eb448f1020eb55f90971d7b95f61896abee8415d555ca51ae7897ac0a0e68",
    "model/model.bin": "3c634f2fbfce11ba9c3db839db50079c08d3cdb12c74f2c21671f742dbbb30f1",
    "model/shared_vocabulary.json": "8ba15845314c1291fad86b0bf52b4a8a5db2a2f01b898c8c44d9e21e896a041f",
}


def supported():
    try:
        return all(version(name) == pinned for name, pinned in DEPENDENCIES.items())
    except PackageNotFoundError:
        return False


def import_engine():
    import ctranslate2
    import sacremoses
    import subword_nmt


def verified(path):
    path = Path(path)
    try:
        return not path.is_symlink() and ready(path) and all(
            not (path / name).is_symlink() and
            (path / name).resolve(strict=True).is_relative_to(path.resolve()) and
            matches(path / name, HASHES[name], size) for name, size in FILES.items())
    except (OSError, ValueError):
        return False


def ready_for_worker(model, marker=None):
    return bool(model and Path(model).is_dir() and
                (not marker or Path(marker).is_file()))


def prepare(model, stage, overlay=None, wheel_lock=None, archive_cache=None):
    def progress(phase, count=0):
        text = f"{phase}:{count}"
        temp = stage / "progress.tmp"
        try:
            temp.write_text(text, encoding="ascii")
            os.replace(temp, stage / "progress")
        except OSError:
            # A concurrent status reader must not abort verified preparation.
            pass
        print(f"Argos {text}", flush=True)

    progress("dependencies")
    """Stage the verified model off to the side, then publish its whole tree."""
    if overlay is not None:
        sys.path.append(str(prepare_overlay(overlay, wheel_lock, stage)))
    if not supported():
        raise RuntimeError("Pinned optional Argos dependencies are absent")
    # Verify native imports before spending bandwidth.
    import_engine()
    if verified(model):
        return
    if model.is_symlink() or model.parent.is_symlink():
        raise ValueError("Refusing a symbolic-link cache location")
    candidate = install(stage / "models", archive_cache or stage / "archive", progress=progress)
    progress("validating")
    if not verified(candidate):
        raise ValueError("Argos extracted-member integrity verification failed")
    if model.exists():
        # This owned destination contains only this application's cache.
        os.replace(model, stage / "obsolete")
    model.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.replace(candidate, model)


def read_stage_progress(stage):
    try:
        with (stage / "progress").open("rb") as stream:
            raw = stream.read(97)
        if len(raw) > 96:
            return None
        phase, sep, count = raw.decode("ascii").partition(":")
        if not sep or not count.isdigit() or len(count) > 12:
            return None
        if phase not in ("dependencies", "cache", "download-1", "download-2",
                         "checksum", "extracting", "validating"):
            return None
        count = int(count)
        download = phase.startswith("download-")
        if count > SIZE:
            return None
        return dict(phase=phase, bytes=count if download else 0,
                    total=SIZE if download else 0)
    except (OSError, ValueError):
        return None


def maintain(work, model, owner_gone, spawn, retire, wait, set_status,
             *, validate=verified, timeout=240., wall_timeout=3600.,
             clock=time.monotonic, read_progress=lambda _: None, publish_progress=lambda _: None, diagnostic=lambda _: None):
    """Optional monitor, running away from the radio/watchdog/capture thread."""
    marker = work / "argos-ready"
    marker.unlink(missing_ok=True)
    if owner_gone():
        return
    if validate(model) and not owner_gone():
        marker.touch()
        set_status(work, "ready")
        return
    set_status(work, "available")
    request = work / "prepare-argos"
    while not owner_gone():
        if not request.is_file():
            wait(.2)
            continue
        set_status(work, "downloading")
        request.unlink(missing_ok=True)
        with tempfile.TemporaryDirectory(prefix="argos-", dir=work) as tmp:
            child = None
            result = None
            try:
                stage = Path(tmp)
                child = spawn(stage)
                started = last_activity = clock()
                progress = None
                while not owner_gone():
                    now = clock()
                    result = child.poll()
                    if result is not None:
                        if result:
                            diagnostic(f"Argos helper exited with status {result}")
                        break
                    if now >= started + wall_timeout:
                        diagnostic("Argos preparation reached its maximum duration")
                        break
                    current = read_progress(stage)
                    if current is not None and current != progress:
                        progress, last_activity = current, now
                        publish_progress(current)
                    remaining = min(started + wall_timeout, last_activity + timeout) - now
                    if remaining <= 0:
                        diagnostic("Argos preparation made no progress before the inactivity limit")
                        break
                    wait(min(.1, remaining))
            except OSError:
                pass
            finally:
                if child is not None:
                    retire(child)
            if owner_gone():
                return
            if result == 0 and validate(model) and not owner_gone():
                marker.touch()
                set_status(work, "ready")
                return
        set_status(work, "failed")


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("model", type=Path)
    parser.add_argument("stage", type=Path)
    parser.add_argument("--overlay", type=Path)
    parser.add_argument("--wheel-lock", type=Path)
    parser.add_argument("--archive-cache", type=Path)
    args = parser.parse_args()
    if (args.overlay is None) != (args.wheel_lock is None):
        parser.error("Overlay requires a pinned wheel lock")
    prepare(args.model, args.stage, args.overlay, args.wheel_lock, args.archive_cache)
