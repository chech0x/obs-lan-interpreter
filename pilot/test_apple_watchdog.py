"""Test the watchdog's transport policy independent of Whisper and listeners."""
import json
import os
import stat
from pathlib import Path
import tempfile
import unittest

from supervise_macos import ProbePolicy, keyless_radio, run


class Radio:
    def __init__(self, generation):
        self.generation = generation
        self.dead = False

    def poll(self):
        return 0 if self.dead else None


class Tests(unittest.TestCase):
    def session(self, tmp, simulate_bad, owner=lambda _: False):
        work = Path(tmp)
        radios = []
        registrations = []
        urls = []
        retired = []
        qr = []
        elapsed = [0.]
        health = {}
        def launch(command, env, log):
            if log == "bonjour.log":
                registrations.append(command)
                return Radio(0)
            self.assertEqual(command[1], "192.168.0.10:8765")
            self.assertEqual(env["OBS_LAN_PILOT_KEY"], "a"*32)
            self.assertFalse((work / "ready").exists())
            self.assertFalse((work / "model.json").exists(), "new worker inherited the old ready model")
            radio = Radio(len(radios) + 1)
            health[radio.generation] = env["OBS_LAN_PILOT_HEALTH"]
            radios.append(radio)
            return radio
        def check(url, token):
            self.assertEqual(url, "http://192.168.0.10:8765/?key="+"a"*32)
            version = radios[-1].generation
            self.assertEqual(token, health[version])
            urls.append((version, url))
            # No heartbeat or model is necessary for transport health.
            return not simulate_bad(work, version, sum(n == version for n, _ in urls))
        def stop(child):
            child.dead = True
            retired.append(child.generation)
        def delay(delta):
            elapsed[0] += delta
        def gone():
            return elapsed[0] >= 20 or owner(json.loads((work/"radio.json").read_text())["state"]
                                             if (work/"radio.json").exists() else None)
        def write_qr(url, filename):
            if filename.name == "qr.png":
                qr.append(url)
            filename.write_bytes(b"same QR bytes")
        run(work, "fixture", "192.168.0.10", "a"*32, None, Path("pilot"), Path("python"),
            Path("worker"), Path("models"), Path("voice"), gone, launch, check, stop, write_qr,
            lambda _: None, delay, policy=ProbePolicy(startup=3, interval=.1, misses=3,
                                                                   stable=10, backoff=(.2,.4)))
        return radios, registrations, urls, retired, qr

    def test_silent_or_loading_does_not_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            radios, ads, _, _, qr = self.session(tmp, lambda *_: False)
            self.assertEqual((len(radios), len(ads), len(qr)), (1, 1, 1))

    def test_stall_retires_owned_transport_and_keeps_link_qr_and_ad(self):
        def stalled(work, generation, n):
            if generation == 1 and n == 4:
                (work / "ready").write_text("stale")
                (work / "model.json").write_text('{"state":"ready","model":"base","active":"base"}')
            if generation > 1:
                self.assertEqual((work/"qr.png").read_bytes(), b"same QR bytes")
                link = work / "listen-url"
                self.assertEqual(link.read_text(), "http://fixture.local:8765/?key="+"a"*32+"\n")
                self.assertEqual((work / "listen-ip").read_text(),
                                 "http://192.168.0.10:8765/?key="+"a"*32+"\n")
                if os.name != "nt":
                    self.assertEqual(stat.S_IMODE(link.stat().st_mode), 0o600)
                self.assertFalse((work/"listen-url.pending").exists())
            return generation == 1 and n >= 4
        with tempfile.TemporaryDirectory() as tmp:
            radios, ads, _, retired, qr = self.session(tmp, stalled)
            self.assertEqual((len(radios), len(ads), len(qr)), (2, 1, 1))
            self.assertEqual(retired, [1, 0, 2])
            self.assertEqual(qr, ["http://fixture.local:8765/?key="+"a"*32])
            for private in ("qr.png", "qr-public.png", "listen-url", "listen-url.pending", "listen-ip", "listen-ip.pending", "settings.json.captions"):
                self.assertFalse((Path(tmp)/private).exists())

    def test_radio_scope_fails_closed_without_valid_settings(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "settings.json"
            self.assertFalse(keyless_radio(root))
            for raw, expected in [('{}', True), ('{"fixed_lan_access":"radio-overlays"}', True),
                                  ('{"fixed_lan_access":"overlays"}', False), ('[]', False), ('{', False),
                                  (' ' * 8192 + '{}', False)]:
                path.write_text(raw)
                self.assertEqual(keyless_radio(root), expected)

    def test_one_transport_miss_does_not_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            radios, _, _, _, _ = self.session(tmp, lambda _, generation, n: n == 4)
            self.assertEqual(len(radios), 1)

    def test_backoff_cancel_does_not_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            radios, _, _, retired, _ = self.session(tmp, lambda _, g, n: g == 1 and n >= 2,
                                                          owner=lambda state: state == "recovering")
            self.assertEqual((len(radios), retired), (1, [1, 0]))

    def test_persistent_stall_is_bounded(self):
        with tempfile.TemporaryDirectory() as tmp:
            radios, ads, _, _, qr = self.session(tmp, lambda _, g, n: n > 1)
            self.assertEqual((len(radios), len(ads), len(qr)), (3, 1, 1))
            self.assertEqual(json.loads(Path(tmp,"radio.json").read_text())["state"], "unavailable")


if __name__ == "__main__":
    unittest.main()
