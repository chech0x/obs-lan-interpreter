"""Piper first-use tests: no real voice files or network."""
from hashlib import sha256
from pathlib import Path
import tempfile
import unittest

from mac_assets import Cancelled
from native_voice import ensure_voice, provision_voice


class Voice(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.stage = self.home / "stage"
        self.stage.mkdir()
        self.cache = self.home / "cache"
        self.run = self.home / "run"
        self.run.mkdir()
        self.names = {"model": b"voice", "model.json": b"settings"}
        self.inputs = {k: ("unused", sha256(v).hexdigest(), len(v)) for k, v in self.names.items()}
        self.downloads = []
        self.states = []

    def fetch(self, dest, name, entry, current):
        self.downloads.append(name)
        if not current():
            raise Cancelled()
        result = dest / name
        result.write_bytes(self.names[name])
        return result

    def ensure(self, **kwargs):
        return ensure_voice(self.cache, self.stage, entries=self.inputs, voice_name="model",
                            fetch=kwargs.pop("fetch", self.fetch), **kwargs)

    def test_cold_cache_reuses_offline_without_second_download(self):
        expected = self.cache / "model"
        self.assertEqual(self.ensure(), expected)
        self.assertEqual(self.ensure(fetch=lambda *_a, **_k: self.fail("network was used")), expected)
        self.assertEqual(self.downloads, ["model", "model.json"])

    def test_corrupt_and_interrupted_pair_never_activates(self):
        def broken(dest, name, entry, current):
            p = self.fetch(dest, name, entry, current)
            p.write_bytes(b"corrupt")
            return p
        with self.assertRaises(ValueError):
            self.ensure(fetch=broken)
        self.assertFalse((self.cache / "model").exists())
        def interrupted(dest, name, entry, current):
            if name.endswith(".json"):
                raise Cancelled()
            return self.fetch(dest, name, entry, current)
        with self.assertRaises(Cancelled):
            self.ensure(fetch=interrupted)
        self.assertFalse((self.cache / "model").exists())

    def provision(self, advance, online, owner=lambda: False, *, max_time=.5):
        self.now = 0.0
        self.attempts = []
        self.retired = []
        def wait(seconds):
            self.now += seconds
            advance()
        def spawn(stage):
            self.attempts.append(stage)
            class Process:
                def poll(self):
                    return 0 if online() else None
            return Process()
        return provision_voice(self.run, self.cache, owner, spawn, self.retired.append, wait,
                               lambda _, new: self.states.append(new),
                               validate=lambda _: self.ensure() if self.attempts and online() else None,
                               timeout=max_time, clock=lambda: self.now)

    def test_timeout_waits_for_explicit_retry_then_downloads_once(self):
        def advance():
            if self.states and self.states[-1] == "voice-error":
                (self.run / "retry-voice").touch()
        result = self.provision(advance, lambda: len(self.attempts) > 1)
        self.assertEqual(result, self.cache / "model")
        self.assertEqual(self.states, ["preparing-voice", "voice-error", "preparing-voice"])
        self.assertEqual(len(self.attempts), 2)
        self.assertEqual(len(self.retired), 2)
        self.assertTrue(all(not p.exists() for p in self.attempts))

    def test_owner_close_cancels_without_retry_or_activate(self):
        result = self.provision(lambda: None, lambda: False, owner=lambda: self.now >= .2)
        self.assertIsNone(result)
        self.assertEqual(self.states, ["preparing-voice", "stopped"])
        self.assertEqual(len(self.attempts), 1)
        self.assertEqual(len(self.retired), 1)
        self.assertFalse(self.attempts[0].exists())


if __name__ == "__main__":
    unittest.main()

