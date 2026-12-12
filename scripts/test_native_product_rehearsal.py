"""Review guardrails for the separate no-publication hosted package rehearsal."""
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github/workflows/native-product-rehearsal.yml"


class HostedRehearsal(unittest.TestCase):
    def test_only_pr_and_manual_non_tag_without_write_or_upload(self):
        text = WORKFLOW.read_text(encoding="utf8")
        triggers = text.split("on:\n",1)[1].split("\npermissions:",1)[0]
        self.assertEqual(
            re.findall(r"(?m)^  ([a-z_]+):",triggers), ["pull_request","workflow_dispatch"])
        self.assertIn("permissions:\n  contents: read\n",text)
        self.assertIn("if: github.ref_type == 'branch' || github.event_name == 'pull_request'",text)
        self.assertNotRegex(text,r"(?im)secrets\.|upload-artifact|\bcontents:\s*write|gh\s+release|pull_request_target|actions/cache|vars\.|environment:")
        self.assertIn("persist-credentials: false",text)
        actions=re.findall(r"(?m)^\s+- uses:\s+([^\s]+)",text)
        self.assertEqual(len(actions),2)
        for action in actions:
            self.assertRegex(action,r"^actions/(checkout|setup-python)@[0-9a-f]{40}$")

    def test_matrix_calls_each_exact_package_recipe(self):
        text = WORKFLOW.read_text(encoding="utf8")
        for platform, runner in (("windows-x64","windows-2022"),("macos-arm64","macos-26"),
                                 ("macos-x86_64","macos-15-intel")):
            self.assertIn(f"- platform: {platform}\n            runner: {runner}",text)
            self.assertIn(f"if: matrix.platform == '{platform}'",text)
        for recipe in ("scripts/fetch_obs.py windows-x64","rehearse-windows.ps1",
                       "-FullProduct","pilot/check-native-ci.sh","pilot/check-intel-ci.sh",
                       "OBS_LAN_CI_NATIVE_THIN_ARGOS: '1'","OBS_LAN_CI_THIN_SOURCE_RECEIPT: '1'"):
            self.assertIn(recipe,text)
        self.assertNotRegex(text,r"continue-on-error|-PackageVersion|--fixture|sign-macos\.sh")

if __name__ == "__main__":
    unittest.main()
