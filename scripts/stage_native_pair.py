"""Stage only the package and source bytes accepted by the native test lane."""
import argparse
import json
from pathlib import Path
import re
import shutil
import tarfile

from native_candidate import PROOFS, TARGETS, names, regular
from release import ReleaseError, release_version, sha256
from record_runtime_evidence import verify_runtime_evidence


def stage(package, source, out, platform, tag, commit, run_id):
    package_name, source_name, receipt_name = names(tag, platform)
    if not re.fullmatch(r"[0-9a-f]{40}", commit) or not re.fullmatch(r"[1-9][0-9]*", run_id):
        raise ReleaseError("Invalid tested commit or run")
    digests = {}
    for p, public in ((package, package_name), (source, source_name)):
        sum_file = p.with_name(p.name+".sha256")
        if not regular(p) or not regular(sum_file):
            raise ReleaseError("Missing tested package/source or checksum")
        digest = sha256(p)
        if sum_file.read_text(encoding="ascii") != f"{digest}  {p.name}\n":
            raise ReleaseError(f"Incorrect tested checksum: {p.name}")
        digests[public] = digest
    with package.open("rb") as stream:
        if stream.read(4) != (b"PK\x03\x04" if platform == "windows-x64" else b"xar!"):
            raise ReleaseError("Unexpected tested package format")
    with tarfile.open(source) as bundle:
        member = bundle.getmember("BUILD-RECEIPT.json")
        if not member.isfile() or not 0 < member.size <= 131072:
            raise ReleaseError("Missing source receipt")
        record = json.load(bundle.extractfile(member))
    if (record.get("project_commit") != commit or
            record.get("project_license") != "GPL-3.0-or-later" or
            record.get("scope") != f"Native release candidate {tag}"):
        raise ReleaseError("Wrong source receipt, license, commit or distribution scope")
    if platform.startswith("macos-") and record.get("arch") != platform.removeprefix("macos-"):
        raise ReleaseError("Wrong native source architecture")
    verify_runtime_evidence(package, platform, digests[package_name])
    out.mkdir(exist_ok=False)
    for tested, public in ((package, package_name), (source, source_name)):
        dest = out / public
        shutil.copyfile(tested, dest)
        if sha256(dest) != digests[public]:
            raise ReleaseError("Copy did not preserve the tested bytes")
        (out/(public+".sha256")).write_text(f"{digests[public]}  {public}\n", encoding="ascii", newline="\n")
    report = {"platform":platform, "runner":TARGETS[platform][1], "commit":commit,
              "tag":tag, "run_id":run_id, "product":"obs-lan-interpreter/native",
              "license":"GPL-3.0-or-later", "passed":sorted(PROOFS), "files":digests}
    (out/receipt_name).write_text(json.dumps(report, sort_keys=True, indent=2)+"\n", encoding="utf-8")


def release_tag():
    import os
    tag = os.environ.get("OBS_LAN_NATIVE_RELEASE_TAG")
    if not tag:
        return None
    if (os.environ.get("GITHUB_ACTIONS") != "true" or os.environ.get("GITHUB_EVENT_NAME") != "push"
            or os.environ.get("GITHUB_REF") != f"refs/tags/{tag}"):
        raise ReleaseError("Native publication staging requires its exact GitHub tag push")
    release_version(tag)
    return tag


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("package", "source", "out"):
        parser.add_argument(name, type=Path)
    parser.add_argument("platform", choices=TARGETS)
    args = parser.parse_args()
    import os
    tag = release_tag()
    if not tag:
        parser.error("No validated native release tag")
    stage(args.package, args.source, args.out, args.platform, tag, os.environ["GITHUB_SHA"], os.environ["GITHUB_RUN_ID"])


if __name__ == "__main__":
    main()
