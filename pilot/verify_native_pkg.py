"""Validate a pkgutil-expanded Apple Silicon package without installing it."""
import hashlib
import plistlib
import sys
from pathlib import Path
from xml.etree import ElementTree

from intel_wheel_receipt import WHEEL, inspect_wheel

COMPONENT = "obs-lan-interpreter.pkg"
PLUGIN = Path("Library/Application Support/obs-studio/plugins/obs-lan-interpreter.plugin")
IDENTIFIER = "io.github.chech0x.obs-lan-interpreter"
INTEL_RUNTIME_FILES = {
    "pilot", "bootstrap-owner", "bootstrap/bootstrap_lib.sh", "bootstrap/runtime-bootstrap.sh",
    "bootstrap/README.md", "bootstrap/x86_64-wav-runtime.lock", "bootstrap/x86_64-argos-extra.lock",
    "bootstrap/intel-wheel/wheel.sha256", f"bootstrap/intel-wheel/{WHEEL}",
} | {"scripts/" + name for name in (
    "worker_macos.py", "worker.py", "transcript_recording.py", "settings_contract.py", "speech_gate.py", "silero_gate.py",
    "mac_assets.py", "mac_translation.py", "mac_argos.py", "argos_assets.py",
    "mac_model_state.py", "supervise_macos.py", "native_voice.py", "native_argos.py",
    "argos_overlay.py", "wav_packet.py", "MACOS-NOTICES.md",
)}


def verify(expanded, version, *, thin=False, arch="arm64"):
    assert arch in ("arm64", "x86_64")
    assert arch == "arm64" or thin, "Native Intel candidate is scratch-only thin mode"
    expanded = expanded.resolve(strict=True)
    product = ElementTree.parse(expanded / "Distribution").getroot()
    domains = product.find("domains")
    assert domains is not None and domains.attrib == {
        "enable_currentUserHome": "true", "enable_localSystem": "false",
        "enable_anywhere": "false"
    }, "Package must be home-domain only"
    options = product.find("options")
    assert options is not None and options.get("hostArchitectures") == arch
    refs = product.findall("pkg-ref")
    components = [(ref.get("id"), (ref.text or "").strip().removeprefix("#"))
                  for ref in refs if (ref.text or "").strip()]
    assert components == [(IDENTIFIER, COMPONENT)], f"Unexpected package reference: {components!r}"
    component = expanded / COMPONENT
    info = ElementTree.parse(component / "PackageInfo").getroot()
    assert info.get("identifier") == IDENTIFIER and info.get("version") == version
    assert info.get("install-location") == "/"
    assert info.find("scripts") is None, "Package must not run install scripts"
    payload = component / "Payload"
    assert list(payload.rglob("*.plugin")) == [payload / PLUGIN], "Wrong installed plugin path"
    plugin = payload / PLUGIN
    metadata = plistlib.loads((plugin / "Contents/Info.plist").read_bytes())
    assert metadata["CFBundleIdentifier"] == IDENTIFIER
    assert metadata["CFBundleExecutable"] == "obs-lan-interpreter"
    assert metadata["CFBundleShortVersionString"] == version
    assert metadata["CFBundleVersion"] == version
    assert metadata["CFBundlePackageType"] == "BNDL"
    runtime = plugin / "Contents/Resources/native-runtime"
    components = ("bootstrap-owner", "bootstrap/runtime-bootstrap.sh", "bootstrap/bootstrap_lib.sh",
                  f"bootstrap/{arch}-wav-runtime.lock") if thin else ("python/bin/python3.12",)
    for relative in (*components, "pilot", "scripts/silero_gate.py", "scripts/transcript_recording.py", "scripts/native_voice.py",
                     "scripts/supervise_macos.py", "scripts/worker_macos.py", "scripts/native_argos.py", "scripts/argos_overlay.py"):
        assert (runtime / relative).is_file(), f"Missing relocatable payload: {relative}"
    if thin:
        assert not (runtime / "python").exists(), "Thin package unexpectedly redistributed CPython"
    wheel = None
    if arch == "x86_64":
        bundled = runtime / "bootstrap/intel-wheel"
        assert bundled.is_dir() and not bundled.is_symlink(), "No sealed Intel wheel directory"
        wheel = bundled / WHEEL
        pin = bundled / "wheel.sha256"
        assert {x.name for x in bundled.iterdir()} == {WHEEL, "wheel.sha256"}, "Unexpected Intel runtime"
        assert not wheel.is_symlink() and not pin.is_symlink(), "Intel wheel supplied by a link"
        try:
            row = inspect_wheel(wheel)
        except (ValueError, OSError) as exc:
            raise AssertionError("Missing or invalid Intel wheel") from exc
        assert pin.read_text(encoding="ascii") == f'{row["sha256"]}  {WHEEL}\n', "Intel wheel digest mismatch"
        entries = list(runtime.rglob("*"))
        assert not any(p.is_symlink() for p in entries), "Intel payload link not permitted"
        assert {p.relative_to(runtime).as_posix() for p in entries if p.is_file()} == INTEL_RUNTIME_FILES, (
            "Intel runtime inventory includes unapproved or missing files"
        )
    for addition in ("models", "voice", "argos"):
        assert not (runtime / addition).exists(), "Model data must stay outside the package"
    smart = runtime / "smart-turn"
    smart_model = smart / "smart-turn-v3.2-cpu.onnx"
    if smart.exists():
        assert arch == "arm64" and not smart.is_symlink()
        assert {p.name for p in smart.iterdir()} == {
            "score_pipe.py", "whisper_features_upstream.py", "LICENSE",
            "LICENSE.pipecat-features", "LICENSE.apache-2.0", smart_model.name,
        }
        assert all(p.is_file() and not p.is_symlink() for p in smart.iterdir())
        assert smart_model.stat().st_size == 8679182
        with smart_model.open("rb") as file:
            assert hashlib.file_digest(file, "sha256").hexdigest() == (
                "2bb026316b14a660486a75b1733cd3fbab8c2fd0314dc9af7be49f8cca967e4f"
            )
    for entry in payload.rglob("*"):
        if entry.is_symlink():
            assert entry.resolve(strict=True).is_relative_to(runtime.resolve()), "Non-relocatable payload symlink"
        elif entry.is_file():
            assert entry.is_relative_to(plugin), "Package must install only the plugin tree"
            if arch == "x86_64" and not entry.is_relative_to(runtime):
                tail = entry.relative_to(plugin).as_posix()
                approved = {"Contents/Info.plist", "Contents/MacOS/obs-lan-interpreter",
                            "Contents/_CodeSignature/CodeResources", "Contents/Resources/Licenses/LICENSE",
                            "Contents/Resources/Licenses/RUST-STDLIB-COPYRIGHT.html",
                            "Contents/Resources/Licenses/BUILD-RECEIPT.json",
                            "Contents/Resources/Licenses/IntelWhisper/INTEL-WHISPER-RECEIPT.json"}
                assert tail in approved or tail in {
                    "Contents/Resources/Licenses/IntelWhisper/pywhispercpp-MIT.txt",
                    "Contents/Resources/Licenses/IntelWhisper/pybind11-BSD-3-Clause.txt",
                    "Contents/Resources/Licenses/IntelWhisper/whisper.cpp-GGML-MIT.txt"
                }, "Unexpected Intel installer resource"
            name = entry.name.lower()
            model = (name.startswith("ggml-") and name.endswith(".bin")) or "argos-es-en" in name
            voice = ("lessac" in name or "ljspeech" in name) and ".onnx" in name
            assert not (model or voice), "Unexpected model data"
            if thin and entry not in (wheel, smart_model):
                assert not name.endswith((".whl", ".so", ".dylib", ".onnx")), "Unexpected third-party runtime"
    return plugin


if __name__ == "__main__":
    print(verify(Path(sys.argv[1]), sys.argv[2], thin=sys.argv[3:4] == ["1"], arch=sys.argv[4] if len(sys.argv) > 4 else "arm64"))
