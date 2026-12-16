"""The Windows package test must reject accelerator fallbacks and guesses."""
import unittest

from check_windows_product_zip import confirm_backend


class WindowsBackendEvidence(unittest.TestCase):
    def test_not_ready_is_not_proof(self):
        self.assertFalse(confirm_backend({"state": "loading", "active": "", "backend": "cuda"}, "cuda"))
        self.assertFalse(confirm_backend({"state": "ready", "active": "tiny", "backend": "cuda"}, "cuda"))

    def test_uses_effective_backend_not_requested_backend(self):
        with self.assertRaisesRegex(RuntimeError, "expected cuda.*cpu"):
            confirm_backend({"state": "ready", "active": "base", "backend": "cpu",
                             "requested_backend": "cuda"}, "cuda")
        with self.assertRaisesRegex(RuntimeError, "unconfirmed"):
            confirm_backend({"state": "ready", "active": "base", "requested_backend": "cuda"}, "cuda")
        self.assertTrue(confirm_backend({"state": "ready", "active": "base", "backend": "cuda"}, "cuda"))
        self.assertTrue(confirm_backend({"state": "ready", "active": "base", "backend": "cpu"}, "cpu"))
