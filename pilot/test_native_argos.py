from hashlib import sha256
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import native_argos

from native_argos import maintain, ready_for_worker
from settings_contract import settings


class Argos(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.model = self.root / "private-argos"
        self.marker = self.root / "argos-ready"
        self.request = self.root / "prepare-argos"
        self.launches = []
        self.retired = []
        self.states = []
        self.progress = []
        self.t = 0

    def run_fake(self, after_wait, poll, valid, *, stop=lambda: False, wall_timeout=2.):
        def wait(dt):
            self.t += dt
            after_wait()
        def launch(stage):
            self.launches.append(stage)
            return type("Fixture", (), {"poll": lambda _: poll()})()
        maintain(self.root, self.model, stop, launch, self.retired.append, wait,
                 lambda _, state: self.states.append(state), validate=lambda _: valid(),
                 clock=lambda: self.t, timeout=.4, wall_timeout=wall_timeout,
                 publish_progress=self.progress.append,
                 read_progress=lambda stage: int((stage / "progress").read_text())
                 if (stage / "progress").exists() else 0)

    def test_valid_cache_no_sidecar_required(self):
        self.run_fake(lambda: None, lambda: 0, lambda: True)
        self.assertTrue(self.marker.is_file())
        self.assertEqual(self.launches, [])

    def test_opt_in_checks_hash_after_success_and_retries_explicitly(self):
        def wait():
            if self.states[-1] in ("available", "failed") and len(self.launches) < 2:
                self.request.touch()
        self.run_fake(wait, lambda: 0, lambda: len(self.launches) == 2)
        self.assertEqual(self.states, ["available", "downloading", "failed", "downloading", "ready"])
        self.assertEqual(len(self.retired), 2)
        self.assertTrue(self.marker.exists())

    def test_no_opt_in_no_download_and_stale_ready_cleared(self):
        self.marker.touch()
        self.run_fake(lambda: None, lambda: 0, lambda: False, stop=lambda: self.t > .4)
        self.assertEqual(self.launches, [])
        self.assertFalse(self.marker.exists())

    def test_timeout_stops_child_and_does_not_flip_ready(self):
        self.request.touch()
        self.run_fake(lambda: None, lambda: None, lambda: False, stop=lambda: self.t > .8)
        self.assertEqual(self.states, ["available", "downloading", "failed"])
        self.assertEqual(len(self.launches), len(self.retired))
        self.assertFalse(self.marker.exists())

    def test_progress_extends_idle_deadline_not_wall_clock(self):
        self.request.touch()
        def wait():
            if self.launches and self.launches[-1].exists():
                (self.launches[-1] / "progress").write_text(str(round(self.t * 100)))
        self.run_fake(wait, lambda: None, lambda: False,
                      stop=lambda: self.t > 1.5, wall_timeout=1.)
        self.assertEqual(len(self.retired), 1)
        self.assertIn("failed", self.states)
        self.assertFalse(self.marker.exists())

    def test_active_slow_download_can_complete_after_old_deadline(self):
        self.request.touch()
        def wait():
            if self.launches and self.launches[-1].exists():
                (self.launches[-1] / "progress").write_text(str(round(self.t * 100)))
        self.run_fake(wait, lambda: 0 if self.t > .8 else None,
                      lambda: self.t > .8, stop=lambda: self.t > 1.5)
        self.assertEqual(self.states[-1], "ready")
        self.assertTrue(self.marker.exists())
        self.assertTrue(any(x > 0 for x in self.progress))

    def test_download_progress_payload_and_bounds(self):
        path = self.root / "progress"
        for value, expected in (("download-1:142604415", {"phase":"download-1","bytes":142604415,
                                                         "total":285208831}),
                                ("extracting:0", {"phase":"extracting","bytes":0,"total":0}),
                                ("download-2:285208832", None), ("unknown:50", None),
                                ("download-1:-1", None)):
            path.write_text(value)
            self.assertEqual(native_argos.read_stage_progress(self.root), expected)

    def test_owner_closes_during_download(self):
        self.request.touch()
        self.run_fake(lambda: None, lambda: None, lambda: False, stop=lambda: self.t > .1)
        self.assertEqual(self.states, ["available", "downloading"])
        self.assertEqual(len(self.retired), 1)
        self.assertFalse(self.marker.exists())
        self.assertFalse(self.launches[0].exists())

    def test_same_size_corrupt_member_not_ready(self):
        self.model.mkdir()
        member = self.model / "fixture.bin"
        member.write_bytes(b"safe")
        with patch.object(native_argos, "ready", return_value=True), \
             patch.object(native_argos, "FILES", {member.name: 4}), \
             patch.object(native_argos, "HASHES", {member.name: sha256(b"safe").hexdigest()}):
            self.assertTrue(native_argos.verified(self.model))
            member.write_bytes(b"fail")
            self.assertFalse(native_argos.verified(self.model))

    def test_existing_worker_observes_marker_without_restart(self):
        config = self.root / "settings.json"
        config.write_text('{"translation_engine":"argos","source_language":"es","target_language":"en"}')
        self.assertFalse(ready_for_worker(self.model, self.marker))
        self.assertNotIn("translation_engine", settings(config, "", allow_argos=False))
        self.model.mkdir()
        self.marker.touch()
        self.assertTrue(ready_for_worker(self.model, self.marker))
        self.assertEqual(settings(config, "", allow_argos=True)["translation_engine"], "argos")
        config.write_text('{"translation_engine":"argos","source_language":"pt","target_language":"en"}')
        self.assertNotIn("translation_engine", settings(config, "", allow_argos=True))


if __name__ == "__main__":
    unittest.main()
