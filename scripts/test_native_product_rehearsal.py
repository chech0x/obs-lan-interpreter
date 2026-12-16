"""Review guardrails for the separate no-publication hosted package rehearsal."""
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github/workflows/native-product-rehearsal.yml"


class HostedRehearsal(unittest.TestCase):
    def test_release_rehearsal_runs_existing_regressions(self):
        text = WORKFLOW.read_text(encoding="utf8")
        native = text.split("\n  native:\n", 1)[1].split("\n  publish:\n", 1)[0]
        for command in ("node pilot/test-caption-browser.cjs",
                        "python -B pilot/test_settings_contract.py",
                        "python -B pilot/test_mac_translation.py"):
            self.assertRegex(native, rf"(?m)^\s+run: {re.escape(command)}$")
        windows = native.split("      - name: Exercise native Windows product ZIP", 1)[1]
        windows = windows.split("\n      - name:", 1)[0]
        for filename in ("test_windows_product_sse.py", "test_silero_gate.py", "test_speech_gate.py"):
            self.assertRegex(windows, rf"(?m)^\s+python -B pilot/{re.escape(filename)}\n\s+if \(\$LASTEXITCODE -ne 0\) {{ exit \$LASTEXITCODE }}")

    def test_only_tag_push_can_stage_upload_or_publish(self):
        text = WORKFLOW.read_text(encoding="utf8")
        triggers = text.split("on:\n",1)[1].split("\npermissions:",1)[0]
        self.assertEqual(re.findall(r"(?m)^  ([a-z_]+):",triggers),
                         ["push","pull_request","workflow_dispatch"])
        self.assertIn("push:\n    tags: ['v*']", triggers)
        self.assertIn("permissions:\n  contents: read\n", text)
        self.assertIn("git merge-base --is-ancestor", text)
        self.assertIn("github.event_name == 'push' && github.ref_type == 'tag'", text)
        steps, publish = text.split("\n  publish:\n",1)
        self.assertEqual(text.count("contents: write"), 1)
        self.assertNotIn("contents: write", steps)
        self.assertRegex(steps, r"upload-artifact@[0-9a-f]{40}[^\n]*\n\s+if: needs.metadata.outputs.tag != ''")
        self.assertIn("needs: [metadata, native]", publish)
        self.assertIn("github.event_name == 'push' && github.ref_type == 'tag'", publish)
        self.assertIn("run: bash scripts/publish_native_release.sh", publish)
        self.assertIn("github.run_attempt", publish)
        self.assertNotRegex(text, r"(?im)secrets\.|pull_request_target|actions/cache|vars\.")
        for action in re.findall(r"(?m)^\s+- uses:\s+([^\s]+)", text):
            self.assertRegex(action,r"^actions/(checkout|setup-python|upload-artifact|download-artifact)@[0-9a-f]{40}$")

    def test_legacy_has_no_publication_and_new_publisher_verifies_remote_payloads(self):
        legacy = (ROOT / ".github/workflows/releases.yml").read_text(encoding="utf8")
        self.assertNotRegex(legacy, r"(?im)^\s+tags:|gh release|contents: write|upload-artifact")
        publish = (ROOT / "scripts/publish_native_release.sh").read_text(encoding="utf8")
        self.assertLess(publish.index("scripts/native_candidate.py"),publish.index("gh release create"))
        self.assertLess(publish.index("gh release create"),publish.index("diff -u expected-assets.txt remote-assets.txt"))
        self.assertLess(publish.index("diff -u expected-assets.txt remote-assets.txt"),publish.index("gh release edit"))

    def test_matrix_calls_each_exact_package_recipe(self):
        text = WORKFLOW.read_text(encoding="utf8")
        for platform, runner in (("windows-x64","windows-2022"),("macos-arm64","macos-26"),
                                 ("macos-x86_64","macos-26-intel")):
            self.assertIn(f"- platform: {platform}\n            runner: {runner}",text)
            self.assertIn(f"if: matrix.platform == '{platform}'",text)
        for recipe in ("obs/build-windows-product.ps1","obs/setup-windows-cuda-toolkit.ps1",
                       "pilot/check-native-ci.sh","pilot/check-intel-ci.sh",
                       "OBS_LAN_CI_NATIVE_THIN_ARGOS: '1'","OBS_LAN_CI_THIN_SOURCE_RECEIPT: '1'"):
            self.assertIn(recipe,text)
        windows = (ROOT / "obs/build-windows-product.ps1").read_text(encoding="utf8")
        for step in ("scripts/fetch_obs.py windows-x64", "pilot/build-windows-whisper-cuda.ps1",
                     "rehearse-windows.ps1", "-CudaExtensionDir", "-FullProduct"):
            self.assertIn(step, windows)
        self.assertNotIn("rehearse-windows.ps1", text)
        self.assertNotRegex(text,r"continue-on-error|-PackageVersion|--fixture|sign-macos\.sh")

if __name__ == "__main__":
    unittest.main()
