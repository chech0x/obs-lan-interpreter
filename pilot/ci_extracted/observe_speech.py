"""Observe the exact speech child in the extraction scratch fixture."""
import os
from pathlib import Path
import runpy
import sys

marker = Path(os.environ["ONLY_CI_WORKER_PID"])
atomic = marker.with_suffix(".new")
atomic.write_text(str(os.getpid()), encoding="ascii")
atomic.replace(marker)
worker=Path(os.environ.get("ONLY_CI_WINDOWS_WORKER",Path(__file__).with_name("worker_macos.py"))).resolve(strict=True)
sys.path.insert(0,str(worker.parent))
runpy.run_path(str(worker),run_name="__main__")
