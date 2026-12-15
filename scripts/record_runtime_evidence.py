"""Bind a successful native runtime check to the exact archive bytes it opened."""
import argparse
import json
from pathlib import Path
import subprocess

from native_candidate import TARGETS, regular
from release import ReleaseError, sha256


def evidence_path(package):
    return package.with_name(package.name + ".tested.json")


def verify_runtime_evidence(package, platform, digest):
    path = evidence_path(package)
    try:
        if not regular(path) or not 0 < path.stat().st_size <= 4096:
            raise ValueError("missing or oversized evidence")
        given = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ReleaseError("Missing or unreadable native runtime evidence") from exc
    if given != {"platform": platform, "package_sha256": digest, "check": "runtime-e2e"}:
        raise ReleaseError("Native runtime evidence refers to different package bytes or platform")


def record(package, platform, command):
    if platform not in TARGETS or not command or not regular(package):
        raise ReleaseError("Require an archive and a native runtime test command")
    before = sha256(package)
    subprocess.run(command, check=True)
    if not regular(package) or sha256(package) != before:
        raise ReleaseError("Package changed while running the native test")
    with evidence_path(package).open("x", encoding="utf-8", newline="\n") as stream:
        json.dump({"platform": platform, "package_sha256": before, "check": "runtime-e2e"}, stream)
        stream.write("\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package", type=Path)
    parser.add_argument("platform", choices=TARGETS)
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    try:
        record(args.package, args.platform, args.command)
    except (OSError, ReleaseError, subprocess.SubprocessError) as exc:
        parser.exit(1, f"Native runtime test did not produce evidence: {exc}\n")


if __name__ == "__main__":
    main()
