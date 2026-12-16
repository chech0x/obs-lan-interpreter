"""Scratch-only Apple thin installer/source receipt, never a distribution step."""
import argparse
import gzip
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import tarfile
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
RUST = "1.100.1"
LICENSE = "3972dc9744f6499f0f9b2dbf76696f2ae7ad8af9b23dde66d6af86c9dfb36986"
NOTICE = "626556344c12679d7cab2c1aa2ce80de01937b62c2c88c62f0650a469be18799"


def command(*argv):
    return subprocess.check_output(argv, cwd=ROOT)


def sha256(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def write_member(archive, name, data, mode=0o644):
    path = PurePosixPath(name)
    if path.is_absolute() or ".." in path.parts or not path.parts:
        raise ValueError(f"unsafe source member {name!r}")
    member = tarfile.TarInfo(path.as_posix())
    member.mode, member.size = mode, len(data)
    archive.addfile(member, io.BytesIO(data))


def tracked_is_safe(name):
    path = PurePosixPath(name)
    return (not path.is_absolute() and not set(path.parts) & {".git", "target", ".obs-lab", "__pycache__"}
            and not any(part.startswith(".env") or part.endswith((".key", ".pem", ".p12", ".pfx"))
                        for part in path.parts))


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

def source_name(arch):
    return f"obs-lan-interpreter-{arch}-test-source.tar.gz"


def stage_intel(resources, builder, commit):
    from intel_wheel_receipt import SDIST, WHEEL, audit, digest
    sdist, wheel = builder / SDIST, builder / "wheels" / WHEEL
    info = builder / "intel-build-info.json"
    native_info = json.loads(info.read_text(encoding="utf8"))
    if (native_info["architecture"] != "x86_64" or not native_info["dynamic_dependencies"] or
            not all(item.startswith(("/usr/lib/", "/System/Library/"))
                    for item in native_info["dynamic_dependencies"])):
        raise ValueError("Native Intel build evidence incomplete or unapproved runtime dependency")
    legal = resources / "Licenses/IntelWhisper"
    legal.parent.mkdir()
    audit(wheel, sdist, commit, ROOT / "pilot/build-intel-whisper.sh",
          ROOT / "pilot/ci_bootstrap/x86_64-whisper-build.lock", legal)
    receipt = json.loads((legal / "INTEL-WHISPER-RECEIPT.json").read_text(encoding="utf8"))
    receipt["same_build_native_info"] = native_info
    (legal / "INTEL-WHISPER-RECEIPT.json").write_text(json.dumps(receipt, sort_keys=True, indent=2)+"\n")
    member = resources / "native-runtime/bootstrap/intel-wheel"
    member.mkdir()
    shutil.copyfile(wheel, member / WHEEL)
    if digest(member / WHEEL) != receipt["wheel"]["sha256"]:
        raise ValueError("Intel release wheel differs during staging")
    (member / "wheel.sha256").write_text(f'{receipt["wheel"]["sha256"]}  {WHEEL}\n', encoding="ascii")
    return sdist, legal, receipt


def build(work, resources, libobs_source, simde_source, *, arch="arm64", intel_build_dir=None):
    if sha256(ROOT / "LICENSE") != LICENSE or sha256(ROOT / "RUST-STDLIB-COPYRIGHT.html") != NOTICE:
        raise ValueError("Reviewed GPLv3/Rust notice mismatch")
    if subprocess.call(["git", "diff", "--quiet", "HEAD", "--"], cwd=ROOT):
        raise ValueError("Thin source receipt requires an exact clean tracked commit")
    commit = command("git", "rev-parse", "HEAD").decode().strip()
    if not re.fullmatch("[0-9a-f]{40}", commit):
        raise ValueError("invalid source commit")
    rustc = command("rustc", "-vV").decode().splitlines()
    target = {"arm64": "aarch64-apple-darwin", "x86_64": "x86_64-apple-darwin"}[arch]
    if f"release: {RUST}" not in rustc or f"host: {target}" not in rustc:
        raise ValueError("receipt requires matching pinned native Rust")
    if (arch == "x86_64") != (intel_build_dir is not None):
        raise ValueError("Intel requires its exact scratch native wheel and source")
    sysroot = Path(command("rustc", "--print", "sysroot").decode().strip())
    rustsrc = sysroot / "lib/rustlib/src/rust"
    if not (rustsrc / "library/std/src/lib.rs").is_file():
        raise ValueError("missing matching official rust-src component")
    if not (libobs_source / "obs.h").is_file() or not (simde_source / "x86/sse2.h").is_file():
        raise ValueError("exact SDK sources extracted by package-macos.sh are required")
    source = work / source_name(arch)
    assets = json.loads((ROOT / "obs/buildspec.json").read_text(encoding="utf-8"))
    import sys
    sys.path.insert(0, str(ROOT / "scripts"))
    from stage_native_pair import release_tag
    tag = release_tag()
    receipt = {
        "project_commit": commit,
        "project_license": "GPL-3.0-or-later",
        "scope": f"Native release candidate {tag}" if tag else f"Private macOS {arch} thin test",
        "arch": arch,
        "cargo_lock_sha256": sha256(ROOT / "Cargo.lock"),
        "cargo_dependencies": "Exact Cargo.lock registry sources and upstream licenses included under project/vendor",
        "rustc": rustc,
        "clang_version": command("xcrun", "clang", "--version").decode().splitlines()[0],
        "obs_buildspec": assets,
        "libobs_receipt": "External host-provided framework; not redistributed",
        "qt_receipt": "QtCore, QtGui, QtWidgets linked from the pinned host OBS; Qt SDK is build-only and not redistributed",
        "third_party_runtime": "Fetched after installation; not part of this PKG",
    }
    sdist = legal = None
    if intel_build_dir is not None:
        sdist, legal, intel = stage_intel(resources, intel_build_dir, commit)
        receipt["intel_whisper"] = intel
        receipt["third_party_runtime"] = "Only exact source-built Whisper CPU/Metal wheel embedded; other dependencies fetched"
    with source.open("xb") as stream, gzip.GzipFile(fileobj=stream, mode="wb", mtime=0, filename="") as gz, \
         tarfile.open(fileobj=gz, mode="w|", format=tarfile.PAX_FORMAT) as out:
        tree = command("git", "archive", "--format=tar", commit)
        with tarfile.open(fileobj=io.BytesIO(tree)) as inp:
            for member in inp:
                if member.isdir():
                    continue
                if not member.isfile() or not tracked_is_safe(member.name):
                    raise ValueError(f"unexpected project source member: {member.name}")
                write_member(out, "project/" + member.name, inp.extractfile(member).read(), member.mode & 0o755)
        for prefix, directory in (("rust-src", rustsrc), ("sdk/libobs", libobs_source), ("sdk/simde", simde_source)):
            for p in sorted(directory.rglob("*")):
                if p.is_symlink():
                    raise ValueError(f"unexpected source link: {p.name}")
                if p.is_file():
                    write_member(out, prefix + "/" + p.relative_to(directory).as_posix(), p.read_bytes())
        if sdist is not None:
            write_member(out, "vendor/" + sdist.name, sdist.read_bytes())
            for p in sorted(legal.iterdir()):
                write_member(out, "vendor/licenses/" + p.name, p.read_bytes())
        add_cargo_sources(out)
        write_member(out, "BUILD-RECEIPT.json", (json.dumps(receipt, sort_keys=True, indent=2)+"\n").encode())
    license_dir = resources / "Licenses"
    license_dir.mkdir(exist_ok=True)
    for name in ("LICENSE", "RUST-STDLIB-COPYRIGHT.html"):
        (license_dir / name).write_bytes((ROOT / name).read_bytes())
    receipt["source"] = {"name": source.name, "sha256": sha256(source)}
    (license_dir / "BUILD-RECEIPT.json").write_text(json.dumps(receipt, sort_keys=True, indent=2)+"\n", encoding="utf-8")
    return source


def verify_pair(work, pkg, resources, *, arch="arm64"):
    record = json.loads((resources / "Licenses/BUILD-RECEIPT.json").read_text(encoding="utf8"))
    if (sha256(resources / "Licenses/LICENSE") != LICENSE or
            sha256(resources / "Licenses/RUST-STDLIB-COPYRIGHT.html") != NOTICE):
        raise ValueError("extracted license or Rust toolchain notice mismatch")
    source = work / source_name(arch)
    if record["source"] != {"name": source.name, "sha256": sha256(source)}:
        raise ValueError("PKG source receipt does not match the corresponding source archive")
    with tarfile.open(source) as archive:
        embedded = json.load(archive.extractfile("BUILD-RECEIPT.json"))
        installed = {k: v for k, v in record.items() if k != "source"}
        if embedded != installed or embedded["project_commit"] != command("git", "rev-parse", "HEAD").decode().strip():
            raise ValueError("source and tested commit differ")
        if sha256(ROOT / "LICENSE") != hashlib.sha256(archive.extractfile("project/LICENSE").read()).hexdigest():
            raise ValueError("project source license mismatch")
        if embedded.get("arch") != arch:
            raise ValueError("Source and PKG architecture mismatch")
        if arch == "x86_64":
            verify_intel_pair(archive, resources, embedded["intel_whisper"])
        elif "intel_whisper" in embedded:
            raise ValueError("Unexpected Intel wheel in Apple Silicon source")
    for file in (pkg, source):
        checksum = f"{sha256(file)}  {file.name}\n"
        file.with_suffix(file.suffix + ".sha256").write_text(checksum, encoding="ascii")
        print(checksum, end="")


def verify_intel_pair(source, resources, record):
    from intel_wheel_receipt import SDIST, SDIST_SHA256, WHEEL, inspect_wheel
    name = "INTEL-WHISPER-RECEIPT.json"
    legal = resources / "Licenses/IntelWhisper"
    installed = legal / name
    if json.loads(installed.read_text(encoding="utf8")) != record:
        raise ValueError("Intel installed receipt mismatch")
    wheel_path = resources / "native-runtime/bootstrap/intel-wheel"
    if inspect_wheel(wheel_path / WHEEL) != record["wheel"]:
        raise ValueError("Intel installed wheel does not match source receipt")
    if (wheel_path / "wheel.sha256").read_text(encoding="ascii") != f'{record["wheel"]["sha256"]}  {WHEEL}\n':
        raise ValueError("Intel bootstrap digest mismatch")
    with source.extractfile("vendor/" + SDIST) as exact:
        if hashlib.file_digest(exact, "sha256").hexdigest() != SDIST_SHA256:
            raise ValueError("Intel exact corresponding source archive mismatch")
    for notice, checksum in record["source"]["vendor_licenses"].items():
        with source.extractfile("vendor/licenses/" + notice) as exact:
            if hashlib.file_digest(exact, "sha256").hexdigest() != checksum or sha256(legal / notice) != checksum:
                raise ValueError("Intel wheel notice mismatch")
    with source.extractfile("vendor/licenses/" + name) as exact:
        if exact.read() != installed.read_bytes():
            raise ValueError("Intel receipt within source is not the installed receipt")


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("phase", choices=("build", "verify"))
    cli.add_argument("work", type=Path)
    cli.add_argument("resources", type=Path)
    cli.add_argument("--pkg", type=Path)
    cli.add_argument("--arch", choices=("arm64","x86_64"), default="arm64")
    cli.add_argument("--intel-build-dir", type=Path)
    cli.add_argument("--libobs-source", type=Path)
    cli.add_argument("--simde-source", type=Path)
    a = cli.parse_args()
    if a.phase == "build":
        if not a.libobs_source or not a.simde_source:
            cli.error("exact SDK source directories are required")
        build(a.work, a.resources, a.libobs_source, a.simde_source, arch=a.arch, intel_build_dir=a.intel_build_dir)
    else:
        if a.pkg is None or a.pkg.parent != a.work:
            cli.error("expected package within the existing scratch path")
        verify_pair(a.work, a.pkg, a.resources, arch=a.arch)
