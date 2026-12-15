"""Opt-in local text recording. Disk I/O stays off the inference thread."""
import json
from pathlib import Path
from queue import Empty, Full, Queue
import re
from threading import Event, Lock, Thread


REQUEST = "transcript-request.json"
STATUS = "transcript-status.json"
STAMP = re.compile(r"[0-9]{8}-[0-9]{6}-[0-9]{3}")
ID = re.compile(r"[a-f0-9]{32}")


def read_request(directory):
    try:
        with (directory / REQUEST).open("rb") as stream:
            raw = stream.read(8193)
        if len(raw) > 8192:
            return {}
        value = json.loads(raw)
        if isinstance(value, dict) and ID.fullmatch(str(value.get("id", ""))):
            return value
    except (OSError, ValueError):
        pass
    return {}


def open_text_output(path):
    return path.open("x", encoding="utf-8", newline="\n")


class Recorder:
    def __init__(self, directory, capacity=256, *, open_output=open_text_output):
        self.directory = directory
        self.open_output = open_output
        self.queue = Queue(maxsize=capacity)
        self.lock = Lock()
        self.closed = Event()
        self.active = None
        self.overflow = False
        self.outputs = ()
        self.last_request = read_request(directory).get("id", "")
        try:
            with (self.directory / STATUS).open("rb") as stream:
                self.interrupted = json.loads(stream.read(4097)).get("state") == "recording"
        except (OSError, ValueError, AttributeError):
            self.interrupted = False
        self.status = None
        self.dirty = False
        self.thread = Thread(target=self._run, name="transcript-writer", daemon=True)
        self.thread.start()

    def submit(self, original, translated):
        """Pass only the final, accepted text pair; never the synthesized audio."""
        with self.lock:
            if self.active is not None:
                try:
                    self.queue.put_nowait((original, translated))
                except Full:
                    self.overflow = True

    def close(self):
        self.closed.set()
        self.thread.join(timeout=2)

    def _set_status(self, state, detail=""):
        self.status = dict(id=self.last_request, state=state, detail=detail)
        self.dirty = True

    def _flush_status(self):
        if not self.dirty:
            return
        path = self.directory / STATUS
        tmp = path.with_suffix(".new")
        try:
            tmp.write_text(json.dumps(self.status), encoding="utf-8")
            tmp.replace(path)
            self.dirty = False
        except OSError:
            pass  # retry, e.g. a short-lived Windows file sharing conflict

    def _open(self, request):
        stamp = request.get("stamp")
        folder = request.get("documents")
        if not isinstance(stamp, str) or not STAMP.fullmatch(stamp) or not isinstance(folder, str):
            raise ValueError("invalid request")
        directory = Path(folder)
        if not directory.is_absolute():
            raise ValueError("documents unavailable")
        prefix = f"obs-interpreter_{stamp}"
        for index in range(100):
            stem = prefix if not index else f"{prefix}_{index + 1}"
            source, target = (directory / f"{stem}_{role}.txt" for role in ("original", "traducido"))
            try:
                a = self.open_output(source)
            except FileExistsError:
                continue
            try:
                b = self.open_output(target)
            except OSError as error:
                a.close()
                source.unlink(missing_ok=True)
                if isinstance(error, FileExistsError):
                    continue
                raise
            self.outputs = (a, b)
            with self.lock:
                self.active = request["id"]
                self.overflow = False
            return
        raise OSError("name collisions")

    def _write_pair(self, pair):
        for output, text in zip(self.outputs, pair):
            output.write(" ".join(text.split()) + "\n")
            output.flush()  # preserve completed text even if OBS is closed abruptly

    def _finish(self, drain=True):
        with self.lock:
            self.active = None
            overflow = self.overflow
            self.overflow = False
        try:
            while True:
                try:
                    pair = self.queue.get_nowait()
                except Empty:
                    break
                if drain:
                    self._write_pair(pair)
        finally:
            outputs, self.outputs = self.outputs, ()
            for output in outputs:
                try:
                    output.close()
                except OSError:
                    overflow = True
        return overflow

    def _apply(self, request):
        self.last_request = request["id"]
        if request.get("action") == "start":
            if self.outputs:
                self._set_status("recording")
                return
            try:
                self._open(request)
            except (OSError, ValueError):
                self._set_status("error", "documents")
            else:
                self._set_status("recording")
        elif request.get("action") == "stop":
            overflow = self._finish()
            self._set_status("error" if overflow else "idle", "overflow" if overflow else "saved")

    def _run(self):
        self._set_status("idle", "interrupted" if self.interrupted else "")
        while not self.closed.is_set():
            try:
                request = read_request(self.directory)
                if request and request["id"] != self.last_request:
                    self._apply(request)
                self._flush_status()
                with self.lock:
                    overflow = self.overflow
                if overflow:
                    self._finish()
                    self._set_status("error", "overflow")
                    continue
                try:
                    pair = self.queue.get(timeout=0.05)
                except Empty:
                    continue
                self._write_pair(pair)
            except OSError:
                self._finish(drain=False)
                self._set_status("error", "write")
        try:
            self._finish()
        except OSError:
            self._set_status("error", "write")
        else:
            if self.status["state"] == "recording":
                self._set_status("idle", "saved")
        self._flush_status()
