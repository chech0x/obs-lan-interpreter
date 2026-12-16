import hashlib
import http.server
import re
import tempfile
import threading
import unittest
from pathlib import Path

from mac_assets import FILES, WHISPER, WHISPER_CATALOG, fetch_one, Cancelled
from mac_model_state import Coordinator


class Fixture(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.server.requests += 1
        self.send_response(200)
        self.end_headers()
        self.wfile.write(self.server.body)

    def log_message(self, *_):
        pass


class CatalogTest(unittest.TestCase):
    def test_native_ui_web_labels_and_assets_agree(self):
        root = Path(__file__).resolve().parent.parent
        header = (root / "obs/whisper-catalog.h").read_text(encoding="utf-8")
        rows = re.findall(r'^    \{"([^"]+)", "([^"]+)", "([^"]+)"\},$', header, re.MULTILINE)
        web = (root / "pilot/index.html").read_text(encoding="utf-8")
        js = web.split("const modelNames=Object.freeze(", 1)[1].split(");", 1)[0]
        import json
        self.assertEqual(list(json.loads(js)), list(WHISPER_CATALOG))
        self.assertEqual([row[0] for row in rows], list(WHISPER_CATALOG))
        self.assertEqual(len(rows), 15)
        self.assertEqual(sum(key.endswith(".en") for key in WHISPER_CATALOG), 4)
        self.assertIn("large-v3-turbo", WHISPER_CATALOG)
        for key, (digest, size) in WHISPER_CATALOG.items():
            self.assertRegex(digest, r"^[0-9a-f]{64}$")
            self.assertGreater(size, 0)
            self.assertEqual(FILES[f"ggml-{key}.bin"], (WHISPER, digest, size))

class DownloadTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name)
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Fixture)
        self.server.requests = 0
        self.server.body = b"whisper"
        self.addCleanup(self.server.server_close)
        t = threading.Thread(target=self.server.serve_forever, daemon=True)
        t.start()
        self.addCleanup(self.server.shutdown)
        self.entry = (f"http://127.0.0.1:{self.server.server_port}/",
                      hashlib.sha256(b"whisper").hexdigest(), 7)

    def test_progress_no_header_atomic_install_and_verified_offline_cache(self):
        states = []
        p = fetch_one(self.path, "model", self.entry, progress=lambda *v: states.append(v))
        self.assertEqual(p.read_bytes(), b"whisper")
        self.assertIn(("downloading", 7, 7), states)
        self.assertEqual(states[-1], ("validating", 7, 7))
        fetch_one(self.path, "model", self.entry, offline=True)
        self.assertEqual(self.server.requests, 1)

    def test_bad_digest_short_response_and_cancellation_never_publish_partial(self):
        for body in (b"WHISPER", b"short"):
            self.server.body = body
            with self.assertRaisesRegex(ValueError, "Checksum"):
                fetch_one(self.path, "model", self.entry)
            self.assertEqual(list(self.path.iterdir()), [])
        self.server.body = b"whisper"
        cancel = threading.Event()
        with self.assertRaises(Cancelled):
            fetch_one(self.path, "model", self.entry, current=lambda: not cancel.is_set(),
                      progress=lambda phase, count, total: cancel.set() if count else None)
        self.assertEqual(list(self.path.iterdir()), [])


class CoordinatorTest(unittest.TestCase):
    def setUp(self):
        self.selection = ("base", 0)
        self.events, self.fetches = [], []
        self.fail_fetch = self.fail_load = self.switch = None
        self.model = Coordinator(lambda: self.selection, self.fetch, self.load,
                                 lambda *event: self.events.append(event))

    def fetch(self, name, progress, current):
        self.fetches.append(name)
        progress("downloading", 1, 2)
        if self.switch:
            self.selection, self.switch = self.switch, None
        if not current():
            raise Cancelled()
        if self.fail_fetch == name:
            raise OSError("network interrupted")
        progress("validating", 2, 2)
        return name

    def load(self, path):
        if self.fail_load == path:
            raise RuntimeError("load failed")
        return path + "-active"

    def test_dedup_error_retry_keeps_previous_until_ready(self):
        self.model.step()
        self.selection = ("small", 0)
        self.fail_fetch = "small"
        self.model.step()
        self.model.step()
        self.assertEqual(self.model.model, "base-active")
        self.assertEqual(self.fetches, ["base", "small"])
        self.assertEqual(self.events[-1][:3], ("error", "small", "base"))
        self.fail_fetch = None
        self.selection = ("small", 1)
        self.model.step()
        self.assertEqual(self.model.model, "small-active")

    def test_a_b_a_never_activates_stale_download(self):
        self.model.step()
        self.selection = ("large", 0)
        self.switch = ("base", 0)
        self.model.step()
        self.model.step()
        self.assertEqual(self.model.model, "base-active")
        self.assertNotIn(("ready", "large"), [event[:2] for event in self.events])
        self.assertEqual(self.events[-1][:3], ("ready", "base", "base"))
        self.assertEqual(self.fetches, ["base", "large"])

    def test_slow_fetch_never_owns_the_active_inference_lock(self):
        self.model.step()
        self.selection = ("small", 0)
        started, release = threading.Event(), threading.Event()
        def slow_fetch(name, progress, current):
            started.set()
            if not release.wait(3):
                raise TimeoutError()
            return name
        self.model.fetch = slow_fetch
        job = threading.Thread(target=self.model.step)
        job.start()
        try:
            self.assertTrue(started.wait(2))
            self.assertTrue(self.model.lock.acquire(blocking=False))
            try:
                self.assertEqual(self.model.model, "base-active")
                self.assertEqual(self.model.active, "base")
            finally:
                self.model.lock.release()
        finally:
            release.set()
            job.join(3)
        self.assertEqual(self.model.model, "small-active")

    def test_load_failure_restores_model(self):
        self.model.step()
        self.selection = ("small", 0)
        self.fail_load = "small"
        self.model.step()
        self.assertEqual(self.model.model, "base-active")
        self.assertEqual(self.events[-1][:3], ("error", "small", "base"))


if __name__ == "__main__":
    unittest.main()
