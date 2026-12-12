"""Validate a release-shaped bundle from trusted, exact native package jobs."""
import argparse
import json
from pathlib import Path
import re
import tarfile

from release import ReleaseError, release_version, sha256

TARGETS = {
    "windows-x64": ("zip", "windows-2022"),
    "macos-x86_64": ("pkg", "macos-15-intel"),
    "macos-arm64": ("pkg", "macos-26"),
}
PROOFS = {"architecture", "package-extracted", "libobs-load", "dock-lifecycle",
          "whisper-cold", "argos-cold", "offline-warm", "watchdog", "source-pair"}


def names(tag, platform):
    version, _ = release_version(tag)
    ext, _ = TARGETS[platform]
    base = f"obs-lan-interpreter-v{version.replace('+', '_')}-{platform}"
    return f"{base}.{ext}", f"{base}-source.tar.gz", f"{base}.receipt.json"


def regular(path):
    return not path.is_symlink() and path.is_file()


def validate(directory, tag, commit, run):
    if not re.fullmatch(r"[0-9a-f]{40}", commit) or not re.fullmatch(r"[1-9][0-9]*", run):
        raise ReleaseError("Require exact full Git SHA and numeric GitHub run ID")
    entries = list(directory.rglob("*"))
    if any(p.is_symlink() for p in entries):
        raise ReleaseError("Release input must not contain symlinks")
    files = [p for p in entries if regular(p)]
    found = {p.name: p for p in files}
    selected = dict()
    expected = set()
    for target in TARGETS:
        package, source, receipt = names(tag, target)
        expected.update((package, source, receipt, package+".sha256", source+".sha256"))
        selected[target] = (package, source, receipt)
    if len(found) != len(files) or set(found) != expected:
        raise ReleaseError("Require exactly one native installer, source archive, receipt and paired checksums per platform")
    lines = []
    for target, (package, source, receipt) in selected.items():
        archive, src, att = (found[n] for n in (package, source, receipt))
        if not 0 < att.stat().st_size <= 16384:
            raise ReleaseError(f"Invalid native receipt size: {target}")
        meta = json.loads(att.read_text(encoding="utf-8"))
        expected_identity = {"platform": target, "runner": TARGETS[target][1], "commit": commit,
                             "tag": tag, "run_id": run, "product": "obs-lan-interpreter/native",
                             "license": "GPL-3.0-or-later"}
        if not isinstance(meta, dict) or any(meta.get(k) != v for k, v in expected_identity.items()):
            raise ReleaseError(f"Identities do not refer to the same product, native runner and tag run: {target}")
        proofs = meta.get("passed")
        if not isinstance(proofs, list) or sorted(proofs) != sorted(PROOFS):
            raise ReleaseError(f"Native product tests missing or duplicated: {target}")
        with archive.open("rb") as stream:
            magic = stream.read(4)
        if magic != (b"PK\x03\x04" if target == "windows-x64" else b"xar!"):
            raise ReleaseError(f"Wrong native installer format: {target}")
        digests = {}
        for f in (archive, src):
            digest = sha256(f)
            line = f"{digest}  {f.name}"
            if found[f.name+".sha256"].read_text(encoding="ascii") != line+"\n":
                raise ReleaseError(f"Invalid checksum: {f.name}")
            digests[f.name] = digest
            lines.append(line)
        if meta.get("files") != digests:
            raise ReleaseError(f"The receipt does not attest the delivered bytes: {target}")
        with tarfile.open(src) as bundle:
            member = bundle.getmember("BUILD-RECEIPT.json")
            if not member.isfile() or member.size > 131072:
                raise ReleaseError(f"Missing source receipt: {target}")
            details = json.load(bundle.extractfile(member))
            if details.get("project_commit", details.get("commit")) != commit:
                raise ReleaseError(f"Source archive refers to a different commit: {target}")
    return sorted(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--tag", required=True)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--run", required=True)
    parser.add_argument("--output", required=True, type=Path)
    a = parser.parse_args()
    try:
        a.output.write_text("\n".join(validate(a.directory,a.tag,a.commit,a.run))+"\n",
                            encoding="ascii", newline="\n")
    except (OSError, ValueError, KeyError, TypeError, tarfile.TarError) as exc:
        parser.exit(1, f"Native publication inputs rejected: {exc}\n")


if __name__ == "__main__":
    main()
