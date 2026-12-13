"""Single owner for Whisper model switches; the audio worker keeps its active model during downloads."""
import json
import os
import threading
import time
from pathlib import Path

from mac_assets import Cancelled


def publish_to(path, backend=lambda: None):
    last_download = 0.
    def publish(state, model, active, count=0, total=0, detail=""):
        nonlocal last_download
        if not path:
            return
        if state == "downloading":
            now = time.monotonic()
            if 0 < count < total and now - last_download < .20:
                return
            last_download = now
        path_obj = Path(path)
        payload = dict(state=state, model=model, active=active or "",
                       bytes=count, total=total, detail=detail)
        engine = backend()
        if active and engine in ("cpu", "metal", "cuda"):
            payload["backend"] = engine
        temp = path_obj.with_suffix(".tmp")
        temp.write_text(json.dumps(payload), encoding="utf-8")
        try:
            # Windows readers may temporarily deny delete/rename (including
            # status polls and runtime scanners). Leave the last complete
            # status visible and never kill the model worker over contention.
            for attempt in range(9):
                try:
                    os.replace(temp, path_obj)
                    return
                except PermissionError as error:
                    if getattr(error, "winerror", None) not in (5, 32, 33):
                        raise
                    if attempt == 8:
                        return
                    time.sleep(min(.10, .02 * (attempt + 1)))
        finally:
            try:
                temp.unlink(missing_ok=True)
            except PermissionError:
                # A scanner may briefly own the temporary file as well.
                pass
    return publish


def publish_worker_to(model_status_path):
    if not model_status_path:
        return lambda **_: None
    path = Path(model_status_path).with_name("worker-status.json")
    state = {}
    saved = None
    def publish(**changes):
        nonlocal saved
        state.update(changes)
        payload = json.dumps(state, sort_keys=True)
        if payload == saved:
            return
        temp = path.with_suffix(".new")
        try:
            temp.write_text(payload, encoding="ascii")
            temp.replace(path)
        except OSError:
            return
        saved = payload
    return publish


class Coordinator:
    def __init__(self, selection, fetch, load, publish):
        self.selection, self.fetch, self.load, self.publish = selection, fetch, load, publish
        self.lock = threading.Lock()
        self.model = self.active = self.path = self.attempt = None

    def step(self):
        request = self.selection()
        if request == self.attempt:
            return
        self.attempt = request
        name, _ = request
        if name == self.active:
            self.publish("ready", name, self.active)
            return

        def current():
            return self.selection() == request

        def progress(phase, count, total):
            if current():
                self.publish(phase, name, self.active, count, total)

        try:
            path = self.fetch(name, progress, current)
            if not current():
                raise Cancelled()
            with self.lock:  # Wait for the active phrase, not the realtime OBS mixer.
                if not current():
                    raise Cancelled()
                previous = self.path
                self.publish("loading", name, self.active)
                self.model = None  # Never hold two full Whisper contexts on an 8 GiB Mac.
                try:
                    self.model = self.load(path)
                    if not current():
                        raise Cancelled()
                except Exception:
                    self.model = None
                    try:
                        if previous is not None:
                            self.model = self.load(previous)
                    finally:
                        if self.model is None:
                            self.active = self.path = None
                    raise
                self.active, self.path = name, path
            self.publish("ready", name, name)
        except Cancelled:
            self.attempt = None
        except Exception as exc:
            if current():
                self.publish("error", name, self.active, 0, 0, type(exc).__name__)
            else:
                self.attempt = None

    def run(self, stop):
        while not stop.is_set():
            self.step()
            stop.wait(.25)
