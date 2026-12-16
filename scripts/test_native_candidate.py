import io
import json
from pathlib import Path
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory
import unittest

import native_candidate as gate

TAG = "v0.1.0-beta.1"
COMMIT = "a"*40
RUN = "12345"


class NativeGate(unittest.TestCase):
    def stage(self, root):
        for platform, (_, runner) in gate.TARGETS.items():
            sub = root / platform
            sub.mkdir()
            package, source, receipt = gate.names(TAG, platform)
            pkg, src, att = (sub / n for n in (package, source, receipt))
            pkg.write_bytes((b"PK\x03\x04" if platform == "windows-x64" else b"xar!") + b"fixture")
            blob = json.dumps({"project_commit": COMMIT}).encode()
            with tarfile.open(src, "w:gz") as archive:
                entry = tarfile.TarInfo("BUILD-RECEIPT.json")
                entry.size = len(blob)
                archive.addfile(entry, io.BytesIO(blob))
            digests = {p.name: gate.sha256(p) for p in (pkg, src)}
            for name, value in digests.items():
                (sub/(name+".sha256")).write_text(f"{value}  {name}\n", encoding="ascii")
            att.write_text(json.dumps({"platform": platform,"runner": runner,"commit": COMMIT,
                "tag": TAG,"run_id": RUN,"product": "obs-lan-interpreter/native",
                "license": "GPL-3.0-or-later","passed": sorted(gate.PROOFS),"files": digests}))

    def test_exact_three_pairs_from_same_product_and_run(self):
        with TemporaryDirectory() as tmp:
            folder=Path(tmp)
            self.stage(folder)
            self.assertEqual(len(gate.validate(folder,TAG,COMMIT,RUN)),6)
            with self.assertRaisesRegex(gate.ReleaseError,"same product"):
                gate.validate(folder,TAG,COMMIT,"12346")

    def test_never_fall_back_to_capture_or_duplicate_receipt(self):
        with TemporaryDirectory() as tmp:
            folder=Path(tmp)
            self.stage(folder)
            *_, name=gate.names(TAG,"macos-arm64")
            receipt=folder/"macos-arm64"/name
            meta=json.loads(receipt.read_text())
            meta["passed"].remove("argos-cold")
            receipt.write_text(json.dumps(meta))
            with self.assertRaisesRegex(gate.ReleaseError,"tests missing"):
                gate.validate(folder,TAG,COMMIT,RUN)
            (folder/name).write_bytes(receipt.read_bytes())
            with self.assertRaisesRegex(gate.ReleaseError,"exactly one"):
                gate.validate(folder,TAG,COMMIT,RUN)

    def test_package_replacement_changes_digest(self):
        with TemporaryDirectory() as tmp:
            folder=Path(tmp)
            self.stage(folder)
            pkg,*_=gate.names(TAG,"macos-x86_64")
            (folder/"macos-x86_64"/pkg).write_bytes(b"xar! substitute")
            with self.assertRaisesRegex(gate.ReleaseError,"checksum"):
                gate.validate(folder,TAG,COMMIT,RUN)


class StagePair(unittest.TestCase):
    def test_rejects_even_rechecksummed_package_if_it_was_not_exercised(self):
        from stage_native_pair import stage
        with TemporaryDirectory() as folder:
            root = Path(folder)
            pkg, src = self.pair(root)
            proof = pkg.with_name(pkg.name + ".tested.json")
            proof.write_text(json.dumps({"platform": "macos-arm64", "package_sha256": gate.sha256(pkg),
                                         "check": "runtime-e2e"}), encoding="utf-8")
            pkg.write_bytes(b"xar!replacement prepared after tests")
            pkg.with_name(pkg.name + ".sha256").write_text(f"{gate.sha256(pkg)}  {pkg.name}\n", encoding="ascii")
            with self.assertRaisesRegex(gate.ReleaseError, "runtime evidence"):
                stage(pkg, src, root/"out", "macos-arm64", TAG, COMMIT, RUN)
            self.assertFalse((root/"out").exists())

    def test_runtime_evidence_is_only_written_for_successful_unchanged_archive(self):
        from record_runtime_evidence import evidence_path, record, verify_runtime_evidence
        with TemporaryDirectory() as folder:
            pkg, _ = self.pair(Path(folder))
            proof = evidence_path(pkg)
            proof.unlink()
            with self.assertRaises(subprocess.CalledProcessError):
                record(pkg, "macos-arm64", [sys.executable, "-c", "raise SystemExit(2)"])
            self.assertFalse(proof.exists())
            with self.assertRaisesRegex(gate.ReleaseError, "changed"):
                record(pkg, "macos-arm64", [sys.executable, "-c",
                    "from pathlib import Path; import sys; Path(sys.argv[1]).write_bytes(b'xar!changed')",
                    str(pkg)])
            self.assertFalse(proof.exists())
            record(pkg, "macos-arm64", [sys.executable, "-c",
                "from pathlib import Path; import sys; assert Path(sys.argv[1]).read_bytes() == b'xar!changed'",
                str(pkg)])
            verify_runtime_evidence(pkg, "macos-arm64", gate.sha256(pkg))

    def pair(self, root, *, scope="Native release candidate " + TAG):
        pkg = root / "tested.pkg"
        src = root / "tested-source.tar.gz"
        pkg.write_bytes(b"xar!native")
        meta = {"project_commit": COMMIT, "project_license": "GPL-3.0-or-later",
                "arch": "arm64", "scope": scope}
        blob = json.dumps(meta).encode()
        with tarfile.open(src, "w:gz") as archive:
            member = tarfile.TarInfo("BUILD-RECEIPT.json")
            member.size = len(blob)
            archive.addfile(member, io.BytesIO(blob))
        for p in (pkg, src):
            p.with_name(p.name+".sha256").write_text(f"{gate.sha256(p)}  {p.name}\n", encoding="ascii")
        pkg.with_name(pkg.name + ".tested.json").write_text(
            json.dumps({"platform": "macos-arm64", "package_sha256": gate.sha256(pkg),
                        "check": "runtime-e2e"}), encoding="utf-8")
        return pkg, src

    def test_only_tested_bytes_are_staged_with_new_public_names(self):
        from stage_native_pair import stage
        with TemporaryDirectory() as folder:
            root = Path(folder)
            pkg, src = self.pair(root)
            output = root / "out"
            stage(pkg, src, output, "macos-arm64", TAG, COMMIT, RUN)
            public, source, receipt = gate.names(TAG, "macos-arm64")
            self.assertEqual((output/public).read_bytes(), pkg.read_bytes())
            self.assertEqual((output/source).read_bytes(), src.read_bytes())
            meta = json.loads((output/receipt).read_text())
            self.assertEqual(meta["files"][public], gate.sha256(pkg))
            self.assertEqual(set(meta["passed"]), gate.PROOFS)

    def test_rejects_private_source_and_tampered_installer(self):
        from stage_native_pair import stage
        with TemporaryDirectory() as folder:
            root = Path(folder)
            pkg, src = self.pair(root, scope="Private Mac only")
            with self.assertRaisesRegex(gate.ReleaseError, "source receipt"):
                stage(pkg, src, root/"out", "macos-arm64", TAG, COMMIT, RUN)
            self.assertFalse((root/"out").exists())
        with TemporaryDirectory() as folder:
            root = Path(folder)
            pkg, src = self.pair(root)
            pkg.write_bytes(b"xar!changed")
            with self.assertRaisesRegex(gate.ReleaseError, "tested checksum"):
                stage(pkg, src, root/"out", "macos-arm64", TAG, COMMIT, RUN)
            self.assertFalse((root/"out").exists())
