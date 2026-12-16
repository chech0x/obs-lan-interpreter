"""One registry for release targets; package only resources selected by scope."""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
TARGETS = {"windows-x64", "macos-arm64", "macos-x86_64", "linux-x86_64", "linux-arm64"}
SCOPES = {"all", "windows", "macos", "linux"} | TARGETS
PINS = {
    "filters/silero-vad.onnx": "1a153a22f4509e292a94e67d6f9b85e8deb25b4988682b7e174c65279d8788e3",
    "smart-turn/smart-turn-v3.2-cpu.onnx": "2bb026316b14a660486a75b1733cd3fbab8c2fd0314dc9af7be49f8cca967e4f",
}

def relative(name):
    if not isinstance(name, str) or not name or name.startswith("/") or "\\" in name or ":" in name or any(p in ("", ".", "..") for p in name.split("/")):
        raise ValueError(f"Unsafe feature resource path: {name!r}")
    return PurePosixPath(name)

def resource_map(target, registry=None):
    if target not in TARGETS:
        raise ValueError(f"Unknown feature target {target}")
    if registry is None:
        registry = json.loads(Path(__file__).with_name("feature-resources.json").read_text(encoding="utf-8"))
    result = {}
    for name, row in registry.items():
        scope = row.get("scope")
        if scope not in SCOPES or (scope != "all" and not str(row.get("reason") or "").strip()):
            raise ValueError(f"{name}: explicit scope and reason for any exclusive target required")
        for destination, source in row["resources"].items():
            relative(destination)
            relative(source)
            if scope not in ("all", target, target.split("-")[0]):
                continue
            if destination in result:
                raise ValueError(f"{name}: duplicate package resource {destination}")
            result[destination] = source
    return result

def verify_payload(target, read):
    for resource in resource_map(target):
        try:
            data = read(resource)
        except (OSError, KeyError) as exc:
            raise ValueError(f"{target}: missing required package resource {resource}") from exc
        if not data or (resource in PINS and hashlib.sha256(data).hexdigest() != PINS[resource]):
            raise ValueError(f"{target}: invalid package resource {resource}")

def stage(target, runtime, root=ROOT):
    resources = resource_map(target)
    verify_payload(target, lambda name: (root / resources[name]).read_bytes())
    for destination, source in resources.items():
        path = runtime / destination
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes((root / source).read_bytes())

if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("target", choices=sorted(TARGETS))
    cli.add_argument("runtime", type=Path)
    args = cli.parse_args()
    stage(args.target, args.runtime)
