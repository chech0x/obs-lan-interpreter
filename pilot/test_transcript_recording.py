import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread
from unittest.mock import patch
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
        until = monotonic() + 1
        while True:
            try:
                temporary.replace(self.work / REQUEST)
                break
            except PermissionError:
                # Windows may briefly deny replace while the polling reader has it open.
                if monotonic() >= until:
                    raise
                sleep(0.01)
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

    def test_slow_disk_does_not_block_the_speech_producer(self):
        self.wait_for(id=self.send("start"), state="recording")
        disk_entered = Event()
        release_disk = Event()
        producer_done = Event()
        write_pair = self.recorder._write_pair

        def slow_write(pair):
            disk_entered.set()
            if not release_disk.wait(5):
                raise OSError("fixture write timed out")
            write_pair(pair)

        def submit_more():
            for i in range(20):
                self.recorder.submit(f"Texto {i}", f"Text {i}")
            producer_done.set()

        with patch.object(self.recorder, "_write_pair", side_effect=slow_write):
            self.recorder.submit("Primero", "First")
            producer = Thread(target=submit_more, daemon=True)
            try:
                self.assertTrue(disk_entered.wait(2))
                producer.start()
                self.assertTrue(producer_done.wait(1), "Producer waited for a blocked writer")
            finally:
                release_disk.set()
                if producer.ident is not None:
                    producer.join(timeout=2)
            self.wait_for(id=self.send("stop"), state="idle", detail="saved")
        for path in self.documents.iterdir():
            self.assertEqual(len(path.read_text(encoding="utf-8").splitlines()), 21)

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
