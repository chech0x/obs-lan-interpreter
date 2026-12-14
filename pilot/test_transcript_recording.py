import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep
import unittest
from uuid import uuid4

from transcript_recording import Recorder, REQUEST, STATUS


class TranscriptRecordingTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)
        self.documents = self.work / "Documentos de prueba"
        self.documents.mkdir()
        self.recorder = Recorder(self.work)
        self.addCleanup(self.recorder.close)
        self.wait_for(state="idle")

    def send(self, action, documents=None):
        request = dict(id=uuid4().hex, action=action, stamp="20261214-122543-123",
                       documents=str(self.documents if documents is None else documents))
        temporary = self.work / "request.tmp"
        temporary.write_text(json.dumps(request), encoding="utf-8")
        temporary.replace(self.work / REQUEST)
        return request["id"]

    def wait_for(self, **fields):
        end = monotonic() + 4
        while monotonic() < end:
            try:
                current = json.loads((self.work / STATUS).read_text(encoding="utf-8"))
                if all(current.get(key) == value for key, value in fields.items()):
                    return
            except (OSError, ValueError):
                pass
            sleep(0.01)
        self.fail(f"no status matching {fields}")

    def test_two_utf8_texts_only_between_start_and_stop(self):
        self.recorder.submit("before", "before")
        start = self.send("start")
        self.wait_for(id=start, state="recording")
        self.recorder.submit("Qu\u00e9 bac\u00e1n", "How cool")
        self.recorder.submit("Gracias\nSe\u00f1or", "Thank you, Lord")
        stop = self.send("stop")
        self.wait_for(id=stop, state="idle", detail="saved")
        self.recorder.submit("after", "after")
        paths = dict((p.name, p.read_text(encoding="utf-8")) for p in self.documents.iterdir())
        self.assertEqual(paths, {
            "obs-interpreter_20261214-122543-123_original.txt": "Qu\u00e9 bac\u00e1n\nGracias Se\u00f1or\n",
            "obs-interpreter_20261214-122543-123_traducido.txt": "How cool\nThank you, Lord\n",
        })

    def test_same_timestamp_doesnt_overwrite_previous_session(self):
        for text in ("first", "second"):
            self.wait_for(id=self.send("start"), state="recording")
            self.recorder.submit(text, text)
            self.wait_for(id=self.send("stop"), detail="saved")
        self.assertEqual(len(list(self.documents.iterdir())), 4)
        original = self.documents / "obs-interpreter_20261214-122543-123_original.txt"
        self.assertEqual(original.read_text(encoding="utf-8"), "first\n")

    def test_errors_recover_and_do_not_create_wrong_directory(self):
        missing = self.documents / "missing"
        self.wait_for(id=self.send("start", missing), state="error", detail="documents")
        self.assertFalse(missing.exists())
        self.wait_for(id=self.send("start"), state="recording")
        self.wait_for(id=self.send("stop"), state="idle", detail="saved")

    def test_worker_shutdown_saves_queued_text_without_replaying_start(self):
        start = self.send("start")
        self.wait_for(id=start, state="recording")
        self.recorder.submit("persisted", "saved")
        self.recorder.close()
        self.wait_for(id=start, state="idle", detail="saved")
        self.recorder = Recorder(self.work)
        self.addCleanup(self.recorder.close)
        self.recorder.submit("never recorded", "never recorded")
        self.assertEqual(len(list(self.documents.iterdir())), 2)
        original = next(self.documents.glob("*original.txt"))
        self.assertEqual(original.read_text(encoding="utf-8"), "persisted\n")


if __name__ == "__main__":
    unittest.main()
