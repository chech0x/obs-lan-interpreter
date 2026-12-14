"""Verify the installable live pilot, not the capture-only archive."""
import argparse
import hashlib
from pathlib import Path, PurePosixPath
from zipfile import ZipFile

from release import ReleaseError, release_version


def verify_pilot(directory, version):
    release_version("v" + version)
    folder = f"obs-lan-interpreter-v{version}-macos-apple-silicon-on-demand"
    archive = directory / (folder + ".zip")
    checksum = archive.with_name(archive.name + ".sha256")
    if {p.name for p in directory.iterdir()} != {archive.name, checksum.name}:
        raise ReleaseError("Expected exactly the Apple Silicon live zip and its checksum")
    with archive.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    if checksum.read_text(encoding="ascii") != f"{digest}  {archive.name}\n":
        raise ReleaseError("Live pilot SHA-256 mismatch")
    required = {
        f"obs-lan-interpreter-v{version}-macos-arm64.pkg",
        "pilot", "Preparar.command", "Preparar-Argos.command", "Iniciar.command",
        "worker_macos.py", "worker.py", "transcript_recording.py", "settings_contract.py", "speech_gate.py", "mac_assets.py",
        "mac_model_state.py", "mac_translation.py", "mac_argos.py",
        "mac-requirements.txt", "mac-argos-requirements.txt",
        "argos_assets.py", "MACOS.md", "MACOS-NOTICES.md",
    }
    with ZipFile(archive) as files:
        members = set()
        for entry in files.infolist():
            path = PurePosixPath(entry.filename)
            if path.is_absolute() or ".." in path.parts or "\\" in entry.filename:
                raise ReleaseError("Unsafe ZIP path")
            if any(part == "__MACOSX" for part in path.parts):
                continue  # ditto metadata; never use it as a payload.
            if not path.parts or path.parts[0] != folder:
                raise ReleaseError("Unexpected ZIP root")
            if entry.is_dir():
                continue
            if len(path.parts) != 2 or path.name in members or not entry.file_size:
                raise ReleaseError("Unexpected, duplicate or empty pilot file")
            members.add(path.name)
        if members != required or files.testzip() is not None:
            raise ReleaseError("Incomplete or damaged live pilot")
    return archive


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("directory", type=Path)
    cli.add_argument("version")
    args = cli.parse_args()
    print(verify_pilot(args.directory, args.version))
