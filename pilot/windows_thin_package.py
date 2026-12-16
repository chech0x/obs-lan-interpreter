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
                          sha256, command, add_cargo_sources)

from feature_resources import resource_map, verify_payload
from whisper_windows import (EXTENSION, MANIFEST, RECEIPT, MAX_CUDA_EXTENSION_BYTES,
                             validate_inventory, verified_extension)

PREFIX = "plugins/obs-lan-interpreter/"
DATA = PREFIX + "data/"
BOOT = DATA + "native-runtime/bootstrap/"
BINARIES = {PREFIX+"obs-lan-interpreter.dll": True, DATA+"native-runtime/pilot.exe": False,
            DATA+"native-runtime/windows-owner.exe": False}
LOCKS = ("windows-x64-wav-runtime.lock", "windows-x64-argos-extra.lock")
FILES = {"INSTALL.md": "docs/windows-thin.md", "LICENSE": "LICENSE",
         "RUST-STDLIB-COPYRIGHT.html": "RUST-STDLIB-COPYRIGHT.html"}
FILES.update({BOOT+n: "pilot/ci_bootstrap/"+n for n in ("windows-runtime.ps1", *LOCKS)})
FEATURE_FILES = resource_map("windows-x64")
FILES.update({DATA+"native-runtime/"+name: source for name, source in FEATURE_FILES.items()})
BUILD_FILE = DATA + "BUILD-RECEIPT.json"
CUDA_DIRECTORY = BOOT + "cuda-extension/"
CUDA_FILES = {CUDA_DIRECTORY + name for name in (EXTENSION, MANIFEST, RECEIPT)}
CUDA_SOURCE = {
    "name": "pywhispercpp-1.5.1.tar.gz",
    "url": "https://pypi.org/project/pywhispercpp/1.5.1/#files",
    "sha256": "5df897e5dd9d9f16804fc937bd85b9f5880a0b29a55f8843585e0e03d76195e5",
}
CUDA_NOTICES = {
    "licenses/pywhispercpp.txt": ("LICENSE", "ecb64e35ec850415748fcf5d688cdab6480e58bd0cd4bfa369fa505ab3d497e8"),
    "licenses/pybind11.txt": ("pybind11/LICENSE", "83965b843b98f670d3a85bd041ed4b372c8ec50d7b4a5995a83ac697ba675dcb"),
    "licenses/whisper-ggml.txt": ("whisper.cpp/LICENSE", "94f29bbed6a22c35b992c5c6ebf0e7c92f13b836b90f36f461c9cf2f0f1d010d"),
}


def cuda_upstream(source):
    raw = source.read_bytes()
    if hashlib.sha256(raw).hexdigest() != CUDA_SOURCE["sha256"]:
        raise ValueError("CUDA packaging requires the pinned upstream source distribution")
    notices = {}
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:gz") as tar:
        for name, (member, digest) in CUDA_NOTICES.items():
            entry = tar.getmember("pywhispercpp-1.5.1/" + member)
            if not entry.isfile():
                raise ValueError("Unexpected CUDA source license member")
            value = tar.extractfile(entry).read()
            if hashlib.sha256(value).hexdigest() != digest:
                raise ValueError("CUDA source license does not match receipt")
            notices[name] = value
    return raw, notices


def verify_cuda_payload(read):
    binary = read(CUDA_DIRECTORY + EXTENSION)
    receipt = read(CUDA_DIRECTORY + RECEIPT)
    manifest = read(CUDA_DIRECTORY + MANIFEST)
    for value, limit in ((binary, MAX_CUDA_EXTENSION_BYTES), (receipt, 256), (manifest, 4096)):
        if not 0 < len(value) < limit:
            raise ValueError("Invalid CUDA payload size")
    windows_pe(binary, dll=True)
    validated = validate_inventory(hashlib.sha256(binary).hexdigest(), receipt, manifest)
    if validated != (12, (75, 80, 86, 89, 90), (90,)):
        raise ValueError("CUDA payload does not match the tracked build targets")


def cuda_payload(root):
    if {path.name for path in root.iterdir()} != {EXTENSION, MANIFEST, RECEIPT}:
        raise ValueError("CUDA payload requires exactly the extension and its two receipts")
    verified_extension(root)
    files = {name: (root / name.removeprefix(CUDA_DIRECTORY)).read_bytes() for name in CUDA_FILES}
    verify_cuda_payload(files.__getitem__)
    return files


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
        payload = set(FILES) | set(BINARIES)
        has_cuda = bool(CUDA_FILES.intersection(names))
        if has_cuda:
            payload |= CUDA_FILES | CUDA_NOTICES.keys()
        expected = payload | {BUILD_FILE}
        if len(names) != len(expected) or set(names) != expected:
            raise ValueError("Thin ZIP payload mismatch; extra or missing files")
        if has_cuda and not 0 < archive.getinfo(CUDA_DIRECTORY + EXTENSION).file_size < MAX_CUDA_EXTENSION_BYTES:
            raise ValueError("Invalid CUDA payload size")
        if archive.testzip() is not None:
            raise ValueError("Thin ZIP payload CRC mismatch")
        receipt = json.loads(archive.read(BUILD_FILE))
        native = receipt.get("native_build")
        if (native or str(receipt.get("scope", "")).startswith("Native release candidate ")) and not has_cuda:
            raise ValueError("Normal Windows package must include CUDA; CPU is a runtime fallback")
        verify_payload("windows-x64", lambda name: archive.read(DATA+"native-runtime/"+name))
        for key, dll in BINARIES.items():
            windows_pe(archive.read(key), dll=dll)
        for name, digest in (("LICENSE", LICENSE), ("RUST-STDLIB-COPYRIGHT.html", NOTICE)):
            if hashlib.sha256(archive.read(name)).hexdigest() != digest:
                raise ValueError("ZIP legal notice mismatch")
        if has_cuda:
            if not native or native.get("mode") != "private-no-fixture":
                raise ValueError("CUDA payload requires a normal non-fixture build")
            if receipt.get("cuda_upstream") != CUDA_SOURCE:
                raise ValueError("CUDA source provenance is missing")
            verify_cuda_payload(archive.read)
            for name, (_, digest) in CUDA_NOTICES.items():
                if hashlib.sha256(archive.read(name)).hexdigest() != digest:
                    raise ValueError("CUDA legal notice mismatch")
        elif "cuda_upstream" in receipt:
            raise ValueError("CPU package must not declare CUDA upstream")
        for key, digest in receipt["files"].items():
            if hashlib.sha256(archive.read(key)).hexdigest() != digest:
                raise ValueError("ZIP content hash mismatch")
        if set(receipt["files"]) != payload:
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



def draft(work, module, pilot, owner, build_record=None, cuda_extension_dir=None, cuda_source_dist=None):
    if bool(cuda_extension_dir) != bool(cuda_source_dist):
        raise ValueError("CUDA packaging requires both --cuda-extension-dir and --cuda-source-dist")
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
    import sys
    sys.path.insert(0, str(ROOT / "scripts"))
    from stage_native_pair import release_tag
    tag = release_tag()
    if tag and not native_receipt:
        raise ValueError("Native release cannot include a fixture")
    cuda_source_bytes = None
    if native_receipt and not cuda_extension_dir:
        raise ValueError("Normal Windows package must include CUDA; CPU is a runtime fallback")
    if cuda_extension_dir:
        if not native_receipt:
            raise ValueError("CUDA payload requires a normal non-fixture build")
        files.update(cuda_payload(cuda_extension_dir))
        cuda_source_bytes, notices = cuda_upstream(cuda_source_dist)
        files.update(notices)
    receipt = {
        "scope": f"Native release candidate {tag}" if tag else "Private Windows x64 thin checkout",
        "native_build": native_receipt,
        "project_commit": commit, "project_license": "GPL-3.0-or-later",
        "rustc": rust, "cargo_lock_sha256": sha256(ROOT / "Cargo.lock"),
        "obs_buildspec": json.loads((ROOT / "obs/buildspec.json").read_text()),
        "files": {n: hashlib.sha256(b).hexdigest() for n,b in sorted(files.items())},
    }
    if cuda_source_bytes is not None:
        receipt["cuda_upstream"] = CUDA_SOURCE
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
        if cuda_source_bytes is not None:
            write_member(out, "upstream/" + CUDA_SOURCE["name"], cuda_source_bytes)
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
    parser.add_argument("--cuda-extension-dir", type=Path)
    parser.add_argument("--cuda-source-dist", type=Path)
    args=parser.parse_args()
    draft(args.work,args.module,args.pilot,args.owner,args.normal_build_receipt,
          args.cuda_extension_dir,args.cuda_source_dist)
