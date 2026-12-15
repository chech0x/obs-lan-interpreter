"""Tests for the native-launch companion protocol; no actual OBS or Bonjour."""
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from supervise_macos import run, configuration, urls, write_caption_links


class NativeCompanionTests(unittest.TestCase):
    def test_only_private_lan_address_is_advertised(self):
        for ip in ("127.0.0.1", "0.0.0.0", "1.1.1.1", "169.254.0.1"):
            with self.subTest(ip=ip), self.assertRaises(ValueError):
                urls(ip, "fixture", 8765, "a" * 32)
        links = urls("192.168.1.5", "fixture", 8765, "a" * 32)
        self.assertEqual(links.port, 8765)
        self.assertEqual(links.local, "http://fixture.local:8765/?key=" + "a" * 32)
        self.assertEqual(links.ip, "http://192.168.1.5:8765/?key=" + "a" * 32)
        self.assertNotIn("aaaa", repr(links))

    def test_caption_links_store_mdns_and_ip_without_changing_the_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            links = urls("192.168.1.5", "fixture", 8877, "a" * 32)
            target = root / "settings.json.captions"
            write_caption_links(root, links.ip, links.local)
            self.assertEqual(json.loads(target.read_text()), {
                "origin": "http://192.168.1.5:8877",
                "mdns_origin": "http://fixture.local:8877",
                "query": "key=" + "a" * 32,
            })
            for malformed in (links.local.replace(":8877", ":8878"),
                              links.local.replace(".local", ".example.com"),
                              links.local.replace("a" * 32, "b" * 32)):
                with self.assertRaises(ValueError):
                    write_caption_links(root, links.ip, malformed)
            write_caption_links(root, links.ip)
            self.assertNotIn("mdns_origin", json.loads(target.read_text()))

    def test_keys_not_advertised_and_child_paths_stay_in_private_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            private = Path(tmp) / "private"
            private.mkdir()
            env = configuration(private, "a" * 32, Path(tmp) / "verified-argos")
            for key, leaf in (("OBS_LAN_PILOT_SETTINGS", "settings.json"),
                              ("OBS_LAN_PILOT_READY", "ready"),
                              ("OBS_LAN_PILOT_MODEL_STATE", "model.json")):
                self.assertEqual(env[key], str(private / leaf))
            self.assertEqual(env["OBS_LAN_PILOT_KEY"], "a" * 32)
            self.assertEqual(env["OBS_LAN_MAC_ARGOS"], str(Path(tmp) / "verified-argos"))
            self.assertNotIn("OBS_LAN_MAC_ARGOS", configuration(private, "a" * 32, None))

    def test_owner_eof_cleans_up_only_owned_children_and_removes_qr(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            radio, bonjour = Mock(), Mock()
            radio.poll.return_value = None
            pending = Mock(side_effect=lambda: pending.call_count >= 6)
            launch = Mock(side_effect=[radio, bonjour])
            cleanup = Mock()
            def write_qr(link, path):
                self.assertIn(":8765/", link)
                path.write_text("only a fixture", encoding="ascii")
            run(root, "fixture", "192.168.1.5", "a" * 32, None,
                Path("pilot"), Path("python"), Path("worker"), Path("models"), Path("voice"),
                pending, launch, lambda *_: True, cleanup, write_qr,
                lambda _: None, lambda _: None)
            self.assertEqual(cleanup.call_args_list, [unittest.mock.call(bonjour), unittest.mock.call(radio)])
            staged_ad = launch.call_args_list[1].args[0]
            self.assertIn("8765", staged_ad)
            self.assertNotIn("a" * 32, str(staged_ad))
            self.assertFalse((root / "qr.png").exists())
            state = json.loads((root / "radio.json").read_text())
            self.assertEqual(state["state"], "stopped")
            self.assertNotIn("a" * 32, json.dumps(state))

    def test_listener_uses_ip_without_bonjour(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            radio = Mock()
            radio.poll.return_value = None
            qr = Mock()
            run(root, "fixture", "192.168.1.5", "a" * 32, None,
                Path("pilot"), Path("python"), Path("worker"), Path("models"), Path("voice"),
                lambda: qr.called, lambda *_: radio, lambda *_: True, Mock(), qr,
                lambda _: None, lambda _: None, announce=False, panel_links=False)
            qr.assert_called_once_with("http://192.168.1.5:8765/?key=" + "a" * 32, root / "qr.png")

    def test_failure_to_verify_http_never_advertises_or_writes_qr(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            radio = Mock()
            launch, cleanup, qr = Mock(return_value=radio), Mock(), Mock()
            radio.poll.return_value = 33
            run(root, "fixture", "192.168.1.5", "a" * 32, None,
                Path("pilot"), Path("python"), Path("worker"), Path("models"), Path("voice"),
                lambda: False, launch, lambda *_: False, cleanup, qr,
                lambda _: None, lambda _: None)
            self.assertEqual(launch.call_count, 1)
            cleanup.assert_called_once_with(radio)
            qr.assert_not_called()
            self.assertEqual(json.loads((root / "radio.json").read_text())["state"], "unavailable")


class CPUBackendTests(unittest.TestCase):
    def test_metal_selection_on_physical_and_virtual_apple_silicon(self):
        from settings_contract import metal_allowed
        with patch("settings_contract.subprocess.check_output") as hardware:
            hardware.return_value = "0\n"
            self.assertTrue(metal_allowed("darwin", "arm64", {}))
            hardware.return_value = "1\n"
            self.assertFalse(metal_allowed("darwin", "arm64", {}))
            hardware.reset_mock()
            self.assertFalse(metal_allowed("darwin", "arm64", {"OBS_LAN_MAC_WHISPER_BACKEND": "cpu"}))
            self.assertFalse(metal_allowed("win32", "AMD64", {}))
            hardware.assert_not_called()

    def test_apple_cpu_worker_prevents_metal_device_initialization(self):
        from settings_contract import configure_cpu_whisper
        env = {"GGML_METAL_DEVICES": "1", "unrelated": "keep"}
        configure_cpu_whisper("darwin", env)
        self.assertEqual(env, {"GGML_METAL_DEVICES": "0", "unrelated": "keep"})

    def test_windows_worker_does_not_change_metal_settings(self):
        from settings_contract import configure_cpu_whisper
        env = {}
        configure_cpu_whisper("win32", env)
        self.assertEqual(env, {})


if __name__ == "__main__":
    unittest.main(verbosity=2)
