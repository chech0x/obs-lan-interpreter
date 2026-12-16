"""Thin Windows archive checks; fixture PE headers are not installable binaries."""
import hashlib
import json
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import unittest
import zipfile

from whisper_windows import EXTENSION, MANIFEST, RECEIPT

from windows_thin_package import BINARIES, BUILD_FILE, FILES, assert_no_fixture, verify_zip, windows_pe


def header(machine=0x8664, dll=False):
    value=bytearray(90)
    value[:2]=b"MZ"
    struct.pack_into("<I",value,0x3c,64)
    value[64:68]=b"PE\0\0"
    struct.pack_into("<H",value,68,machine)
    struct.pack_into("<HH",value,86,2 | (0x2000 if dll else 0),0x20b)
    return bytes(value)


class ThinWindowsPackage(unittest.TestCase):
    def test_x64_and_binary_roles(self):
        windows_pe(header(),dll=False)
        windows_pe(header(dll=True),dll=True)
        for blob,dll in [(b"bad",False),(header(machine=0xaa64),False),(header(dll=True),False)]:
            with self.subTest(blob=blob),self.assertRaises(ValueError):
                windows_pe(blob,dll=dll)

    def test_normal_private_binary_rejects_fixture_hooks(self):
        clean={key:header(dll=dll) for key,dll in BINARIES.items()}
        assert_no_fixture(clean)
        path=next(iter(clean))
        for raw in (b"OBS_LAN_NATIVE_CAPTURE_ONLY","ONLY_CI_HTTP".encode("utf-16-le"),b"--fixture"):
            with self.subTest(marker=raw),self.assertRaisesRegex(ValueError,"Fixture hook"):
                assert_no_fixture({**clean,path:clean[path]+raw})

    def test_normal_zip_cannot_omit_acceleration_inventory(self):
        for scope in ("Private Windows x64 thin checkout", "Native release candidate v0.0.5"):
            with self.subTest(scope=scope), TemporaryDirectory() as tmp:
                path = Path(tmp) / "without-cuda.zip"
                with zipfile.ZipFile(path, "w") as archive:
                    for name in FILES:
                        archive.writestr(name, "fixture")
                    for name, dll in BINARIES.items():
                        archive.writestr(name, header(dll=dll))
                    archive.writestr(BUILD_FILE, json.dumps({
                        "scope": scope, "native_build": {"mode": "private-no-fixture"},
                    }))
                with self.assertRaisesRegex(ValueError, "must include CUDA"):
                    verify_zip(path)

    def test_closed_manifest_refuses_wheels_weights_and_extra_exes(self):
        for extra in ("python.exe","imageio_ffmpeg.whl","models/voice.onnx"):
            with self.subTest(extra=extra),TemporaryDirectory() as tmp:
                zip_path=Path(tmp)/"invalid.zip"
                with zipfile.ZipFile(zip_path,"w") as z:
                    for item in FILES:
                        z.writestr(item,"fixture")
                    for item,dll in BINARIES.items():
                        z.writestr(item,header(dll=dll))
                    z.writestr(BUILD_FILE,json.dumps({}))
                    z.writestr(extra,b"not allowed")
                with self.assertRaisesRegex(ValueError,"payload mismatch"):
                    verify_zip(zip_path)


    def test_optional_cuda_resources_use_closed_verified_inventory(self):
        from windows_thin_package import BOOT, cuda_payload
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            binary = header(dll=True)
            digest = hashlib.sha256(binary).hexdigest()
            (root / EXTENSION).write_bytes(binary)
            (root / RECEIPT).write_text(f"{digest}  {EXTENSION}", encoding="ascii")
            manifest = root / MANIFEST
            manifest.write_text(json.dumps({
                "schema_version": 1, "cuda_abi_major": 12,
                "sass": ["75", "80", "86", "89", "90"], "ptx": ["90"],
                "extension_sha256": digest,
            }), encoding="ascii")
            self.assertEqual(set(cuda_payload(root)), {
                BOOT + "cuda-extension/" + name for name in (EXTENSION, RECEIPT, MANIFEST)
            })
            (root / "cudart64_12.dll").touch()
            with self.assertRaises(ValueError):
                cuda_payload(root)
            (root / "cudart64_12.dll").unlink()
            manifest.unlink()
            with self.assertRaises(ValueError):
                cuda_payload(root)


    def test_optional_cuda_source_rejects_unpinned_archive(self):
        from windows_thin_package import cuda_upstream
        with TemporaryDirectory() as tmp:
            source = Path(tmp) / "pywhispercpp-1.5.1.tar.gz"
            source.write_bytes(b"not the pinned upstream source")
            with self.assertRaisesRegex(ValueError, "pinned upstream source"):
                cuda_upstream(source)


if __name__ == "__main__":
    unittest.main()
