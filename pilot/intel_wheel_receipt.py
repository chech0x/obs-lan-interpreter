"""Private draft: inspect a native Intel pywhispercpp wheel and exact source.

No build, installation, download, publication or signature is performed here.
Call only on the wheel produced in the same reviewed native build process.
"""
import argparse
import base64
import csv
from email.parser import BytesParser
from hashlib import file_digest, sha256
import io
import json
from pathlib import Path, PurePosixPath
import re
import stat
import struct
import tarfile
import zipfile

WHEEL = "pywhispercpp-1.5.1-cp312-cp312-macosx_14_0_x86_64.whl"
TAG = "cp312-cp312-macosx_14_0_x86_64"
SDIST = "pywhispercpp-1.5.1.tar.gz"
SDIST_SHA256 = "5df897e5dd9d9f16804fc937bd85b9f5880a0b29a55f8843585e0e03d76195e5"
DIST = "pywhispercpp-1.5.1.dist-info/"
EXTENSION = "_pywhispercpp.cpython-312-darwin.so"
MAX_EXPANDED = 64 * 1024 * 1024
ORIGINAL_NOTICES = {
    "pywhispercpp-MIT.txt": ("LICENSE", "ecb64e35ec850415748fcf5d688cdab6480e58bd0cd4bfa369fa505ab3d497e8"),
    "pybind11-BSD-3-Clause.txt": ("pybind11/LICENSE", "83965b843b98f670d3a85bd041ed4b372c8ec50d7b4a5995a83ac697ba675dcb"),
    "whisper.cpp-GGML-MIT.txt": ("whisper.cpp/LICENSE", "94f29bbed6a22c35b992c5c6ebf0e7c92f13b836b90f36f461c9cf2f0f1d010d"),
}


def digest(path):
    with path.open("rb") as f:
        return file_digest(f,"sha256").hexdigest()


def member_name(name):
    p=PurePosixPath(name)
    return bool(name and not p.is_absolute() and ".." not in p.parts and
                not any(c in name for c in ("\\",":","\x00")) and name.rstrip("/")==p.as_posix())


def inspect_intel_macho(contents):
    if len(contents)<32:
        raise ValueError("Truncated native extension")
    ident,cpu,_,filetype=struct.unpack_from("<IIII",contents)
    if (ident,cpu,filetype)!=(0xFEEDFACF,0x01000007,8):
        raise ValueError("Expected native Intel-only x86_64 Mach-O bundle (not arm64 or fat)")


def inspect_wheel(path):
    if path.name!=WHEEL or not 0<path.stat().st_size<=MAX_EXPANDED:
        raise ValueError("Not the expected pinned Intel wheel filename or size")
    with zipfile.ZipFile(path) as z:
        entries=z.infolist()
        members=[m.filename for m in entries]
        if len(members)!=len(set(members)) or sum(m.file_size for m in entries)>MAX_EXPANDED:
            raise ValueError("Duplicate or oversized wheel expansion")
        for m in entries:
            if not member_name(m.filename) or stat.S_ISLNK(m.external_attr>>16):
                raise ValueError("Unsafe wheel member")
            if m.filename!=EXTENSION and not m.filename.startswith(("pywhispercpp/",DIST)):
                raise ValueError("Unreviewed extra Intel wheel member")
            if re.search(r"(?:ffmpeg|\.(?:bin|onnx|dylib|exe|pyd|mp3|wav))(?:$|/)",m.filename,re.I):
                raise ValueError("Unexpected runtime binary or weights inside wheel")
        native=[m for m in members if m.endswith(".so")]
        if native!=[EXTENSION]:
            raise ValueError("Expected single reviewed native extension")
        inspect_intel_macho(z.read(EXTENSION))
        wheel=BytesParser().parsebytes(z.read(DIST+"WHEEL"))
        info=BytesParser().parsebytes(z.read(DIST+"METADATA"))
        if wheel.get_all("Tag")!=[TAG] or wheel.get("Root-Is-Purelib","").lower()!="false":
            raise ValueError("Unexpected wheel ABI metadata")
        if (info.get("Name","").lower(),info.get("Version"))!=("pywhispercpp","1.5.1"):
            raise ValueError("Unexpected package identity")
        record=DIST+"RECORD"
        seen=set()
        for name,checksum,size in csv.reader(io.StringIO(z.read(record).decode("utf8"))):
            if name in seen or name not in members:
                raise ValueError("Unexpected RECORD member")
            seen.add(name)
            if name==record and not checksum and not size:
                continue
            data=z.read(name)
            sha_record=base64.urlsafe_b64encode(sha256(data).digest()).rstrip(b"=").decode()
            if checksum!="sha256="+sha_record or size!=str(len(data)):
                raise ValueError("Wheel RECORD digest mismatch")
        if seen!={m.filename for m in entries if not m.is_dir()}:
            raise ValueError("Wheel RECORD incomplete")
        extension_sha=sha256(z.read(EXTENSION)).hexdigest()
    return {"name":path.name,"sha256":digest(path),"size":path.stat().st_size,
            "tag":TAG,"native_member":EXTENSION,"native_sha256":extension_sha}


def verify_source(path):
    if path.name!=SDIST or digest(path)!=SDIST_SHA256:
        raise ValueError("Wrong exact upstream source archive")
    with tarfile.open(path,"r:gz") as source:
        root="pywhispercpp-1.5.1/"
        expected=("pybind11/include/pybind11/pybind11.h","whisper.cpp/src/whisper.cpp",
                  "whisper.cpp/ggml/CMakeLists.txt","setup.py","pyproject.toml")
        if not all(source.getmember(root+n).isfile() for n in expected):
            raise ValueError("Vendored source missing")
        notices={}
        for notice,(name,pinned) in ORIGINAL_NOTICES.items():
            member=source.getmember(root+name)
            if not member.isfile():
                raise ValueError("Source notice missing")
            content=source.extractfile(member).read()
            if sha256(content).hexdigest()!=pinned:
                raise ValueError("Exact source notice differs")
            notices[notice]=content
    return notices


def audit(wheel,sdist,project,recipe,lock,out):
    source=verify_source(sdist)
    payload=inspect_wheel(wheel)
    if not re.fullmatch(r"[0-9a-f]{40}",project):
        raise ValueError("Receipt requires an exact project commit")
    out.mkdir(exist_ok=False)
    for name,content in source.items():
        (out/name).write_bytes(content)
    record={"scope":"Intel private draft only; no independent signature or provenance attestation",
            "project_commit":project,
            "wheel":payload,
            "source":{"name":SDIST,"sha256":SDIST_SHA256,"vendor_licenses":{n:sha256(c).hexdigest() for n,c in source.items()}},
            "build":{"recipe_sha256":digest(recipe),"tools_lock_sha256":digest(lock),
                     "requires":"Exact same-run native Intel compile, lipo and otool proof"}}
    (out/"INTEL-WHISPER-RECEIPT.json").write_text(json.dumps(record,sort_keys=True,indent=2)+"\n",encoding="utf8")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("wheel",type=Path)
    p.add_argument("sdist",type=Path)
    p.add_argument("project_commit")
    p.add_argument("recipe",type=Path)
    p.add_argument("build_tools_lock",type=Path)
    p.add_argument("new_notice_directory",type=Path)
    a=p.parse_args()
    audit(a.wheel,a.sdist,a.project_commit,a.recipe,a.build_tools_lock,a.new_notice_directory)
