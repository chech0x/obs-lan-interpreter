"""Offline strict wheel shape regression, not a native build fixture."""
import base64
import csv
from hashlib import sha256
import io
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import unittest
import zipfile

from intel_wheel_receipt import (DIST, EXTENSION, TAG, WHEEL, inspect_wheel,
                                 verify_source)


def make_wheel(path, cpu=0x01000007, extra=(), broken_record=False):
    native=struct.pack("<8I",0xFEEDFACF,cpu,3,8,0,0,0,0)
    files={EXTENSION:native,
           "pywhispercpp/__init__.py":b"",
           DIST+"WHEEL":f"Wheel-Version: 1.0\nRoot-Is-Purelib: false\nTag: {TAG}\n".encode(),
           DIST+"METADATA":b"Name: pywhispercpp\nVersion: 1.5.1\n",
           **dict(extra)}
    fixture=io.StringIO()
    rows=csv.writer(fixture)
    for n, data in files.items():
        raw=base64.urlsafe_b64encode(sha256(data).digest()).rstrip(b"=").decode()
        rows.writerow([n,"sha256="+("invalid" if broken_record else raw),len(data)])
    rows.writerow([DIST+"RECORD","",""])
    files[DIST+"RECORD"]=fixture.getvalue().encode()
    with zipfile.ZipFile(path,"w") as z:
        for n,data in files.items():
            z.writestr(n,data)


class IntelReceipt(unittest.TestCase):
    def test_valid_shape_but_not_a_provenance_claim(self):
        with TemporaryDirectory() as root:
            wheel=Path(root)/WHEEL
            make_wheel(wheel)
            record=inspect_wheel(wheel)
            self.assertEqual(record["native_member"],EXTENSION)
            self.assertEqual(record["sha256"],sha256(wheel.read_bytes()).hexdigest())

    def test_non_intel_native_members_fail(self):
        with TemporaryDirectory() as root:
            wheel=Path(root)/WHEEL
            make_wheel(wheel,cpu=0x0100000C)
            with self.assertRaisesRegex(ValueError,"Intel-only"):
                inspect_wheel(wheel)

    def test_no_traversal_model_or_invalid_record(self):
        with TemporaryDirectory() as root:
            wheel=Path(root)/WHEEL
            for extra, broken in [((("../payload",b"bad"),),False),
                                  ((("pywhispercpp/ggml-base.bin",b"bad"),),False),
                                  ((),True)]:
                make_wheel(wheel,extra=extra,broken_record=broken)
                with self.assertRaises(ValueError):
                    inspect_wheel(wheel)

    def test_upstream_source_pin_fails_closed(self):
        with TemporaryDirectory() as root:
            src=Path(root)/"pywhispercpp-1.5.1.tar.gz"
            src.write_bytes(b"not the actual official source")
            with self.assertRaisesRegex(ValueError,"Wrong exact upstream"):
                verify_source(src)


if __name__=="__main__":
    unittest.main()
