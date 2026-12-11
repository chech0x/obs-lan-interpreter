"""Validate a pkgutil-expanded Apple Silicon package without installing it."""
import plistlib
import sys
from pathlib import Path
from xml.etree import ElementTree

COMPONENT = "obs-lan-interpreter.pkg"
PLUGIN = Path("Library/Application Support/obs-studio/plugins/obs-lan-interpreter.plugin")
IDENTIFIER = "io.github.chech0x.obs-lan-interpreter"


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
    for relative in (*components, "pilot", "scripts/native_voice.py",
                     "scripts/supervise_macos.py", "scripts/worker_macos.py", "scripts/native_argos.py", "scripts/argos_overlay.py"):
        assert (runtime / relative).is_file(), f"Missing relocatable payload: {relative}"
    if thin:
        assert not (runtime / "python").exists(), "Thin package unexpectedly redistributed CPython"
    for addition in ("models", "voice", "argos"):
        assert not (runtime / addition).exists(), "Model data must stay outside the package"
    for entry in payload.rglob("*"):
        if entry.is_symlink():
            assert entry.resolve(strict=True).is_relative_to(runtime.resolve()), "Non-relocatable payload symlink"
        elif entry.is_file():
            assert entry.is_relative_to(plugin), "Package must install only the plugin tree"
            name = entry.name.lower()
            model = (name.startswith("ggml-") and name.endswith(".bin")) or "argos-es-en" in name
            voice = ("lessac" in name or "ljspeech" in name) and ".onnx" in name
            assert not (model or voice), "Unexpected model data"
            if thin:
                assert not name.endswith((".whl", ".so", ".dylib", ".onnx")), "Unexpected third-party runtime"
    return plugin


if __name__ == "__main__":
    print(verify(Path(sys.argv[1]), sys.argv[2], thin=sys.argv[3:4] == ["1"], arch=sys.argv[4] if len(sys.argv) > 4 else "arm64"))
