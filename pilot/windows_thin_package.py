"""Build a verified scratch-only OBS 33 Windows x64 ZIP and matching source."""
import argparse
import gzip
import hashlib
import io
import json
from pathlib import Path
import re
import struct
import subprocess
import tarfile
from tempfile import TemporaryDirectory
import zipfile

from thin_handoff import (ROOT, LICENSE, NOTICE, RUST, tracked_is_safe, write_member,
                          sha256, command)

PREFIX = "plugins/obs-lan-interpreter/"
DATA = PREFIX + "data/"
BOOT = DATA + "native-runtime/bootstrap/"
WORKER = DATA + "native-runtime/scripts/"
BINARIES = {PREFIX+"obs-lan-interpreter.dll": True, DATA+"native-runtime/pilot.exe": False,
            DATA+"native-runtime/windows-owner.exe": False}
LOCKS = ("windows-x64-wav-runtime.lock", "windows-x64-argos-extra.lock")
SCRIPTS = ("worker_macos.py", "worker.py", "settings_contract.py", "speech_gate.py",
           "mac_assets.py", "mac_translation.py", "mac_argos.py", "argos_assets.py",
           "mac_model_state.py", "supervise_macos.py", "native_voice.py",
           "native_argos.py", "argos_overlay.py", "wav_packet.py", "supervise_windows.py")
FILES = {"INSTALL.md": "docs/windows-thin.md", "LICENSE": "LICENSE",
         "RUST-STDLIB-COPYRIGHT.html": "RUST-STDLIB-COPYRIGHT.html"}
FILES.update({BOOT+n: "pilot/ci_bootstrap/"+n for n in ("windows-runtime.ps1", *LOCKS)})
FILES.update({WORKER+n: "pilot/"+n for n in SCRIPTS})
BUILD_FILE = DATA + "BUILD-RECEIPT.json"


def windows_pe(blob, *, dll):
    if not blob.startswith(b"MZ") or len(blob) < 64:
        raise ValueError("Not a native PE image")
    offset, = struct.unpack_from("<I", blob, 0x3c)
    if offset < 64 or offset + 26 > len(blob) or blob[offset:offset+4] != b"PE\0\0":
        raise ValueError("Invalid PE signature")
    machine, = struct.unpack_from("<H", blob, offset+4)
    flags, optional = struct.unpack_from("<HH", blob, offset+22)
    if machine != 0x8664 or optional != 0x20b or bool(flags & 0x2000) != dll or not flags & 2:
        raise ValueError("Expected Windows x64 executable or DLL of the right type")


def verify_zip(path):
    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        expected = set(FILES) | set(BINARIES) | {BUILD_FILE}
        if len(names) != len(expected) or set(names) != expected or archive.testzip() is not None:
            raise ValueError("Thin ZIP payload mismatch; extra or missing files")
        for key, dll in BINARIES.items():
            windows_pe(archive.read(key), dll=dll)
        for name, digest in (("LICENSE", LICENSE), ("RUST-STDLIB-COPYRIGHT.html", NOTICE)):
            if hashlib.sha256(archive.read(name)).hexdigest() != digest:
                raise ValueError("ZIP legal notice mismatch")
        receipt = json.loads(archive.read(BUILD_FILE))
        for key, digest in receipt["files"].items():
            if hashlib.sha256(archive.read(key)).hexdigest() != digest:
                raise ValueError("ZIP content hash mismatch")
        if set(receipt["files"]) != (set(FILES) | set(BINARIES)):
            raise ValueError("Incomplete ZIP receipt")
        return receipt


def assert_no_fixture(files):
    parts = {key: value for key,value in files.items() if key in BINARIES}
    if set(parts) != set(BINARIES):
        raise ValueError("Production binary inventory is incomplete")
    for key, value in parts.items():
        for marker in ("ONLY_CI_HTTP","OBS_LAN_NATIVE_CAPTURE_ONLY","--fixture"):
            if marker.encode("ascii") in value or marker.encode("utf-16-le") in value:
                raise ValueError(f"Fixture hook present in normal private binary: {key}")


def add_cargo_sources(out):
    """Include exactly locked registry sources so the paired archive builds offline."""
    with TemporaryDirectory(prefix="obs-interpreter-cargo-") as tmp:
        tree=Path(tmp)/"vendor"
        subprocess.run(["cargo","vendor","--locked","--offline","--versioned-dirs",str(tree)],
                       cwd=ROOT,check=True,stdout=subprocess.DEVNULL)
        if not tree.is_dir():
            return
        for p in sorted(tree.rglob("*")):
            if p.is_symlink():
                raise ValueError("Unexpected Cargo source symlink")
            if p.is_file():
                write_member(out,"project/vendor/"+p.relative_to(tree).as_posix(),p.read_bytes())
        config=b'[source.crates-io]\nreplace-with="vendored-sources"\n[source.vendored-sources]\ndirectory="vendor"\n'
        write_member(out,"project/.cargo/config.toml",config)

def draft(work, module, pilot, owner, build_record=None):
    if subprocess.call(["git", "diff", "--quiet", "HEAD", "--"], cwd=ROOT):
        raise ValueError("Package must be generated against a clean tracked commit")
    commit = command("git", "rev-parse", "HEAD").decode().strip()
    if not re.fullmatch("[0-9a-f]{40}", commit):
        raise ValueError("Invalid source revision")
    rust = command("rustc", "-vV").decode().splitlines()
    if f"release: {RUST}" not in rust or "host: x86_64-pc-windows-msvc" not in rust:
        raise ValueError("Pinned Rust MSVC Windows x64 required")
    sysroot = Path(command("rustc", "--print", "sysroot").decode().strip())
    rustsrc = sysroot / "lib/rustlib/src/rust"
    if not (rustsrc / "library/std/src/lib.rs").is_file():
        raise ValueError("Install the exact official rust-src component")
    work.mkdir(exist_ok=False)
    files = {n: (ROOT / value).read_bytes() for n,value in FILES.items()}
    for (name, dll), p in zip(BINARIES.items(), (module, pilot, owner), strict=True):
        blob = p.read_bytes()
        windows_pe(blob,dll=dll)
        files[name] = blob
    native_receipt = None
    if build_record:
        assert_no_fixture(files)
        native_receipt = json.loads(build_record.read_text())
        if native_receipt["mode"] != "private-no-fixture" or not native_receipt["cl"]:
            raise ValueError("Normal package requires a native no-fixture build receipt")
    variant = "private" if native_receipt else "test"
    receipt = {
        "scope": "Private Windows x64 thin " + variant + " only; never public release",
        "native_build": native_receipt,
        "project_commit": commit, "project_license": "GPL-3.0-or-later",
        "rustc": rust, "cargo_lock_sha256": sha256(ROOT / "Cargo.lock"),
        "obs_buildspec": json.loads((ROOT / "obs/buildspec.json").read_text()),
        "files": {n: hashlib.sha256(b).hexdigest() for n,b in sorted(files.items())},
    }
    source = work / f"obs-lan-interpreter-windows-x64-{variant}-source.tar.gz"
    with source.open("xb") as stream, gzip.GzipFile(fileobj=stream, mode="wb", mtime=0, filename="") as gz, \
         tarfile.open(fileobj=gz, mode="w|", format=tarfile.PAX_FORMAT) as out:
        with tarfile.open(fileobj=io.BytesIO(command("git", "archive", "--format=tar", commit))) as inp:
            for member in inp:
                if member.isdir():
                    continue
                if not member.isfile() or not tracked_is_safe(member.name):
                    raise ValueError(f"Unexpected source member {member.name!r}")
                write_member(out, "project/"+member.name, inp.extractfile(member).read(), member.mode&0o755)
        add_cargo_sources(out)
        for p in sorted(rustsrc.rglob("*")):
            if p.is_symlink():
                raise ValueError("Unexpected source symlink")
            if p.is_file():
                write_member(out, "rust-src/"+p.relative_to(rustsrc).as_posix(), p.read_bytes())
        write_member(out,"BUILD-RECEIPT.json",(json.dumps(receipt,indent=2,sort_keys=True)+"\n").encode())
    receipt["source"] = {"name":source.name,"sha256":sha256(source)}
    files[BUILD_FILE] = (json.dumps(receipt,indent=2,sort_keys=True)+"\n").encode()
    package = work / f"obs-lan-interpreter-windows-x64-{variant}.zip"
    with zipfile.ZipFile(package, "x", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, blob in sorted(files.items()):
            record = zipfile.ZipInfo(name)
            archive.writestr(record,blob,compress_type=zipfile.ZIP_DEFLATED)
    if verify_zip(package) != receipt or receipt["source"]["sha256"] != sha256(source):
        raise ValueError("Windows ZIP and corresponding source did not match")
    for path in (package,source):
        path.with_suffix(path.suffix+".sha256").write_text(f"{sha256(path)}  {path.name}\n",encoding="ascii")
    print(f"Verified static thin payload and source in {work.name}; isolated OBS E2E still required.")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work",type=Path)
    parser.add_argument("--module",required=True,type=Path)
    parser.add_argument("--pilot",required=True,type=Path)
    parser.add_argument("--owner",required=True,type=Path)
    parser.add_argument("--normal-build-receipt", type=Path)
    args=parser.parse_args()
    draft(args.work,args.module,args.pilot,args.owner,args.normal_build_receipt)
