"""Metal policy and qualification; only substitute platform/process boundary."""
import unittest
from unittest.mock import Mock
from pathlib import Path
from tempfile import TemporaryDirectory
from subprocess import CalledProcessError, CompletedProcess

from settings_contract import metal_allowed


class MetalPolicy(unittest.TestCase):
    def test_darwin_intel_and_arm64_can_probe_without_model_whitelist(self):
        for architecture in ("arm64", "aarch64", "x86_64", "AMD64"):
            query = Mock(return_value="0\n")
            self.assertTrue(metal_allowed("darwin", architecture, {}, query=query))
            query.assert_called_once()
            self.assertEqual(query.call_args.args[0][-1], "kern.hv_vmm_present")

    def test_virtual_cpu_override_and_failed_hardware_discovery(self):
        self.assertFalse(metal_allowed("darwin", "x86_64", {}, query=Mock(return_value="1\n")))
        self.assertFalse(metal_allowed("darwin", "arm64", {}, query=Mock(
            side_effect=CalledProcessError(1, "sysctl"))))
        never = Mock()
        self.assertFalse(metal_allowed("darwin", "arm64", {"GGML_METAL_DEVICES": "0"}, query=never))
        self.assertFalse(metal_allowed("win32", "AMD64", {}, query=never))
        never.assert_not_called()

    def test_corrupt_metal_decode_cannot_qualify(self):
        from metal_qualification import qualify_metal
        worker, weights = Path("/worker.py"), Path("/ggml-base.bin")
        def qualify(gpu, cpu, gpu_log=b"whisper_backend_init_gpu: using MTL0 backend\n"):
            calls = Mock(side_effect=(
                CompletedProcess([], 0, gpu, gpu_log),
                CompletedProcess([], 0, cpu, b""),
            ))
            return qualify_metal(worker, weights, launch=calls)
        good = b'{"text":"Una frase de prueba bien pronunciada."}'
        self.assertTrue(qualify(good, good))
        for bad in (b'{"text":""}', b'{"text":"x x x x x x"}', b'garbage'):
            self.assertFalse(qualify(bad, good))
        self.assertFalse(qualify(good, good, b"no GPU"))


    def test_unfinished_gpu_call_disables_retry_for_same_audio_session(self):
        from metal_qualification import MetalCrashGuard
        with TemporaryDirectory() as tmp:
            state = Path(tmp) / "model.json"
            guard = MetalCrashGuard(state)
            self.assertTrue(guard.allowed())
            guard.begin()
            self.assertFalse(MetalCrashGuard(state).allowed())
            guard.end()
            self.assertTrue(MetalCrashGuard(state).allowed())

    def test_subprocess_failure_fails_closed_and_cpu_is_not_compared(self):
        from metal_qualification import qualify_metal
        child = Mock(return_value=CompletedProcess([], -6, b"", b""))
        self.assertFalse(qualify_metal(Path("worker.py"), Path("base.bin"), launch=child))
        child.assert_called_once()
