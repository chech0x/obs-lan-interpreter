import io
import json
from pathlib import Path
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
