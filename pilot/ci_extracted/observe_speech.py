"""Observe the exact speech child in the extraction scratch fixture."""
import os
from pathlib import Path
import runpy

marker = Path(os.environ["ONLY_CI_WORKER_PID"])
atomic = marker.with_suffix(".new")
atomic.write_text(str(os.getpid()), encoding="ascii")
atomic.replace(marker)
runpy.run_path(str(Path(__file__).with_name("worker_macos.py")), run_name="__main__")

