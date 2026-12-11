"""Hosted-only Argos accuracy oracle: never imports Whisper, OBS, or Piper."""
from pathlib import Path
import argparse
import json
import os
import platform
import re
import subprocess
import sys
import time

from native_argos import prepare, verified
from argos_overlay import cached
from mac_argos import ArgosTextTranslator, admissible_translation

# Exactly the Spanish that the prior verified OBS test extracted, not user audio.
SOURCE = "Buenos d\u00edas, familia. Estamos probando la radio."
CANDIDATES = (
    ("baseline", "int8", 4, {}),
    ("float32-1", "float32", 1, {}),
    ("float32-4", "float32", 4, {}),
    ("int8-float32-1", "int8_float32", 1, {}),
    ("int8-unpacked-1", "int8", 1, {"CT2_PACKED_GEMM": "0"}),
    ("float32-generic-1", "float32", 1, {"CT2_FORCE_CPU_ISA": "GENERIC", "CT2_USE_MKL": "0"}),
)


def correct(target):
    words = set(re.findall(r"[a-z]+", target.lower()))
    return (admissible_translation(SOURCE, target) and
            {"good", "morning", "family", "radio"} <= words and
            bool(words & {"testing", "test", "trying", "try"}))


def main():
    if not (os.environ.get("GITHUB_ACTIONS") == "true"
            and platform.system() == "Darwin" and platform.machine() == "x86_64"):
        raise SystemExit("Native hosted Intel scratch only")
    parser = argparse.ArgumentParser()
    parser.add_argument("scratch", type=Path)
    parser.add_argument("--child", nargs=3, metavar=("SITE", "TYPE", "THREADS"))
    args = parser.parse_args()
    model = args.scratch / "model"
    if args.child:
        site, compute, threads = args.child
        sys.path.append(site)
        import ctranslate2
        started = time.monotonic()
        result = ArgosTextTranslator(model, compute_type=compute, intra_threads=int(threads))(SOURCE)
        print(json.dumps(dict(supported=sorted(ctranslate2.get_supported_compute_types("cpu")),
                              ok=correct(result), chars=len(result), synthetic_target=result[:180],
                              seconds=round(time.monotonic()-started, 2))))
        return
    stage = args.scratch / "work"
    stage.mkdir(mode=0o700)
    overlay = args.scratch / "overlay"
    lock = Path(__file__).with_name("ci_bootstrap") / "x86_64-argos-extra.lock"
    prepare(model, stage, overlay, lock, args.scratch / "archive")
    assert verified(model)
    site = cached(overlay, lock)
    assert site is not None
    matches = []
    for name, compute, threads, tuning in CANDIDATES:
        env = {k: v for k, v in os.environ.items() if not k.startswith("CT2_")}
        env.update(tuning)
        env["CT2_VERBOSE"] = "1"
        try:
            result = subprocess.run([sys.executable, "-E", "-s", "-B", __file__, args.scratch,
                                     "--child", site, compute, str(threads)], env=env,
                                    capture_output=True, encoding="utf-8", errors="replace", timeout=45)
        except subprocess.TimeoutExpired:
            print(f"Argos oracle {name}: timed out at 45s", flush=True)
            continue
        if result.returncode:
            print(f"Argos oracle {name}: failed ({result.returncode}): {result.stderr[-500:]}", flush=True)
            continue
        try:
            data = json.loads(result.stdout.splitlines()[-1])
        except (ValueError, IndexError):
            print(f"Argos oracle {name}: invalid result", flush=True)
            continue
        print(f"Argos oracle {name}: {json.dumps(data)}", flush=True)
        for line in result.stderr.splitlines():
            if "backend" in line.lower() or "ISA" in line:
                print(f"Argos oracle {name}: {line}", flush=True)
        if data["ok"]:
            matches.append(name)
    print("Semantically valid native Intel modes: " + (", ".join(matches) or "none"), flush=True)
    return 0 if matches else 1


if __name__ == "__main__":
    raise SystemExit(main())
