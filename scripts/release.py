"""Platform-neutral release policy and validation."""
import argparse
import hashlib
import re
from pathlib import Path

NUMBER = r"(?:0|[1-9][0-9]*)"
PRE = rf"(?:{NUMBER}|[0-9A-Za-z-]*[A-Za-z-][0-9A-Za-z-]*)"
SEMVER = re.compile(
    rf"v(?P<version>{NUMBER}\.{NUMBER}\.{NUMBER}"
    rf"(?P<pre>-{PRE}(?:\.{PRE})*)?(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?)",
    re.ASCII,
)
TARGETS = ("windows-x64.zip", "macos-x86_64.pkg", "macos-arm64.pkg")


class ReleaseError(ValueError):
    """Violation of the packaging contract."""


def release_version(tag):
    found = SEMVER.fullmatch(tag)
    if not found:
        raise ReleaseError("Expected a SemVer tag such as v1.2.3 or v1.2.3-rc.1")
    return found["version"], bool(found["pre"])


def asset_names(version):
    clean, _ = release_version("v" + version)
    # GitHub normalizes some characters in uploaded release-asset filenames.
    path_version = clean.replace("+", "_")
    return {f"obs-lan-interpreter-v{path_version}-{target}" for target in TARGETS}


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def build_index(directory, version):
    assets = asset_names(version)
    expected = assets | {name + ".sha256" for name in assets}
    files = [file for file in directory.rglob("*") if file.is_file()]
    paths = {file.name: file for file in files}
    if len(files) != len(paths) or set(paths) != expected:
        raise ReleaseError("Expected exactly the three release packages and their checksums")
    lines = []
    for name in sorted(assets):
        if paths[name].stat().st_size == 0:
            raise ReleaseError(f"Empty package: {name}")
        line = f"{sha256(paths[name])}  {name}"
        if paths[name + ".sha256"].read_text(encoding="ascii") != line + "\n":
            raise ReleaseError(f"Invalid checksum: {name}")
        lines.append(line)
    return lines


def main():
    parser = argparse.ArgumentParser()
    subs = parser.add_subparsers(dest="command", required=True)
    meta = subs.add_parser("metadata")
    meta.add_argument("tag")
    meta.add_argument("--output", type=Path, required=True)
    make = subs.add_parser("checksum")
    make.add_argument("package", type=Path)
    gate = subs.add_parser("verify")
    gate.add_argument("directory", type=Path)
    gate.add_argument("version")
    gate.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.command == "metadata":
            version, preview = release_version(args.tag)
            with args.output.open("a", encoding="ascii", newline="\n") as out:
                out.write(f"version={version}\n")
                out.write(f"asset_version={version.replace('+', '_')}\n")
                out.write(f"prerelease={str(preview).lower()}\n")
        elif args.command == "checksum":
            pkg = args.package
            text = f"{sha256(pkg)}  {pkg.name}\n"
            pkg.with_name(pkg.name + ".sha256").write_text(text, encoding="ascii", newline="\n")
        else:
            lines = build_index(args.directory, args.version)
            args.output.write_text("\n".join(lines) + "\n", encoding="ascii", newline="\n")
    except (OSError, ReleaseError) as exc:
        parser.exit(1, f"Release gate: {exc}\n")


if __name__ == "__main__":
    main()
