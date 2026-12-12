"""Native Windows reader contention must not crash the Whisper model coordinator."""
import json
import os
from pathlib import Path
import tempfile
import threading
import time
import unittest

from mac_model_state import publish_to


@unittest.skipUnless(os.name=="nt","Windows file sharing only")
class ModelStateSharing(unittest.TestCase):
    def test_atomic_publish_survives_a_real_open_reader(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "model.json"
            previous = '{"state":"validating"}'
            path.write_text(previous)
            publish = publish_to(path)
            errors = []
            lock = path.open("rb")
            def worker():
                try:
                    publish("ready","base","base")
                except OSError as exc:
                    errors.append(exc)
            thread = threading.Thread(target=worker)
            thread.start()
            try:
                time.sleep(.12)
                self.assertEqual(lock.read(),previous.encode())
            finally:
                lock.close()
                thread.join(3)
            self.assertFalse(thread.is_alive())
            self.assertEqual(errors,[])
            self.assertEqual(json.loads(path.read_text())["state"],"ready")

if __name__ == "__main__":
    unittest.main()
