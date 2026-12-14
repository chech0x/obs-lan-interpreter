#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

arch="${1:?x86_64 or arm64 required}"
asset_version="${2:?package filename version required}"
[[ "$arch" == x86_64 || "$arch" == arm64 ]] || exit 2
native_payload="${OBS_LAN_MAC_BUNDLED_RUNTIME:-}"
native_pkg_smoke="${OBS_LAN_CI_NATIVE_PKG_SMOKE:-0}"
thin_pkg="${OBS_LAN_CI_NATIVE_THIN_PKG:-0}"
thin_pilot="${OBS_LAN_CI_NATIVE_PILOT_BINARY:-}"
thin_receipt="${OBS_LAN_CI_THIN_SOURCE_RECEIPT:-0}"
[[ "$thin_receipt" == 0 || ( "$thin_receipt" == 1 && "$thin_pkg" == 1 ) ]] || exit 6
if [[ "$thin_receipt" == 1 ]]; then
    license_plist='<key>OBSLANInterpreterLicense</key><string>GPL-3.0-or-later</string>'
else
    license_plist=''
fi
if [[ "$thin_pkg" == 1 ]]; then
    [[ "$native_pkg_smoke" == 1 && -z "$native_payload" && -x "$thin_pilot" &&
       "${OBS_LAN_CI_NATIVE_PKG_E2E:-0}" == 1 && -x "${OBS_LAN_CI_HOST_PYTHON:-}" &&
       "${OBS_LAN_MACOS_LIVE_CHECK:-0}" != 1 ]] || {
        echo 'Thin mode requires the separate private native extraction/E2E recipe.' >&2
        exit 6
    }
fi
if [[ "$native_pkg_smoke" == 1 ]]; then
    [[ ( "$arch" == arm64 || ( "$arch" == x86_64 && "$thin_pkg" == 1 && "$thin_receipt" == 1 &&
           -d "${OBS_LAN_CI_INTEL_BUILD_DIR:-}" ) ) &&
       ( -n "$native_payload" || "$thin_pkg" == 1 ) &&
       -z "${APPLE_APPLICATION_IDENTITY:-}" && -z "${APPLE_INSTALLER_IDENTITY:-}" &&
       -z "${APPLE_NOTARY_KEY_FILE:-}" && -d "${OBS_LAN_CI_NATIVE_VOICE_CACHE:-}" ]] || {
        echo 'Test package requires pinned native inputs, private voice cache and no signing/notary credentials.' >&2
        exit 6
    }
fi
if [[ -n "$native_payload" || "$thin_pkg" == 1 ]]; then
    [[ "${GITHUB_ACTIONS:-}" == true && "${OBS_LAN_CI_NATIVE_SMOKE:-0}" == 1 && "${OBS_LAN_MAC_TEST_ONLY:-0}" == 1 ]] || {
        echo 'Native runtime is for test-only CI; no distributable bundle or PKG.' >&2; exit 6;
    }
fi
[[ "$(uname -m)" == "$arch" ]] || { echo 'Runner architecture mismatch' >&2; exit 2; }
[[ "$asset_version" =~ ^[0-9][A-Za-z0-9._-]{0,128}$ ]] || exit 2
# Apple bundle/package metadata uses a numeric marketing version, not a suffix.
marketing_version="$(printf '%s\n' "$asset_version" | grep -oE '^[0-9]+\.[0-9]+\.[0-9]+')"
obs_profile="${OBS_LAN_MAC_OBS_PROFILE:-default}"
if [[ "$obs_profile" != default ]]; then
    [[ "$obs_profile" == macos-arm64-obs32 && "$arch" == arm64 &&
       "${OBS_LAN_MAC_TEST_ONLY:-0}" == 1 && "$native_pkg_smoke" == 0 &&
       "$thin_pkg" == 0 && -z "$native_payload" ]] || {
        echo 'OBS 32 profile is for Apple Silicon capture smoke tests only.' >&2
        exit 6
    }
fi
fetch_obs() { python3 scripts/fetch_obs.py --profile "$obs_profile" "$@"; }
version="$(fetch_obs version)"
archive="$(fetch_obs source)"
dmg="$(fetch_obs "macos-$arch")"
work="$(mktemp -d "${RUNNER_TEMP:-/tmp}/obs-lan-macos.XXXXXXXX")"
mount="$work/volume"
mounted=0
cleanup() {
    if (( mounted )); then hdiutil detach "$mount" >/dev/null || true; fi
    rm -rf "$work"
}
trap cleanup EXIT
mkdir -p "$mount" "$work/source"
top="obs-studio-$version-sources"
tar -xzf "$archive" -C "$work/source" "$top/libobs"
# Match the prebuilt dependencies pinned in OBS's own CMakePresets.json.
deps="$(fetch_obs macos-deps)"
mkdir -p "$work/deps"
tar -xJf "$deps" -C "$work/deps"
simde_header="$(find "$work/deps" -type f -path '*/simde/x86/sse2.h' -print -quit)"
[[ -n "$simde_header" ]] || { echo 'Pinned OBS deps are missing the SIMDe headers'; exit 3; }
simde_include="$(dirname "$(dirname "$(dirname "$simde_header")")")"
includes=(-I"$work/source/$top/libobs" -I"$simde_include" -Iobs)
hdiutil attach "$dmg" -mountpoint "$mount" -readonly -nobrowse >/dev/null
mounted=1
apps=("$mount"/*.app)
[[ ${#apps[@]} -eq 1 && -d "${apps[0]}" ]]
frameworks="${apps[0]}/Contents/Frameworks"
libobs=""
for framework in "$frameworks"/*.framework; do
    name="$(basename "$framework" .framework)"
    case "$name" in obs|libobs|OBS) libobs="$framework/$name"; break ;; esac
done
[[ -f "$libobs" ]] || { echo 'libOBS framework missing in official app'; exit 3; }
lipo "$libobs" -verify_arch "$arch"
bundle_id=io.github.chech0x.obs-lan-interpreter
payload="$work/root"
plug="$payload/Library/Application Support/obs-studio/plugins/obs-lan-interpreter.plugin"
bin="$plug/Contents/MacOS/obs-lan-interpreter"
resources="$plug/Contents/Resources"
mkdir -p "$(dirname "$bin")" "$resources" "$work/components"
cat >"$plug/Contents/Info.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "https://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>CFBundleIdentifier</key><string>$bundle_id</string>
<key>CFBundleExecutable</key><string>obs-lan-interpreter</string>
<key>CFBundleName</key><string>OBS LAN Interpreter</string>
<key>CFBundlePackageType</key><string>BNDL</string>
<key>CFBundleShortVersionString</key><string>$marketing_version</string>
<key>CFBundleVersion</key><string>$marketing_version</string>
$license_plist
</dict></plist>
EOF
plutil -lint "$plug/Contents/Info.plist"

native_sources=(obs/plugin.c)
native_flags=(-DOBS_LAN_NONBUNDLED_COMPANION=1)
if [[ -n "$native_payload" || "$thin_pkg" == 1 ]]; then
    [[ "$thin_pkg" == 1 || ( "$arch" == arm64 && -d "$native_payload" ) ]] || {
        echo 'The optional bundled companion requires an Apple Silicon payload directory.' >&2; exit 6;
    }
    native="$resources/native-runtime"
    # Build input must be a vetted relocatable runtime, not a venv pointing at a system Python.
    if [[ "$thin_pkg" == 1 ]]; then
        mkdir -p "$native/bootstrap"
        install -m 755 "$thin_pilot" "$native/pilot"
        cp pilot/ci_bootstrap/{bootstrap_lib.sh,runtime-bootstrap.sh,README.md} "$native/bootstrap/"
        cp "pilot/ci_bootstrap/$arch-wav-runtime.lock" "pilot/ci_bootstrap/$arch-argos-extra.lock" "$native/bootstrap/"
        clang -std=c11 -arch "$arch" -mmacosx-version-min=14.0 -O2 pilot/ci_bootstrap/owner.c -o "$native/bootstrap-owner"
        lipo "$native/bootstrap-owner" -verify_arch "$arch"
        native_flags+=(-DOBS_LAN_THIN_COMPANION=1)
        if [[ "$thin_receipt" == 1 ]]; then
            intel_receipt_args=(--arch "$arch")
            if [[ "$arch" == x86_64 ]]; then
                intel_receipt_args+=(--intel-build-dir "$OBS_LAN_CI_INTEL_BUILD_DIR")
            fi
            for executable in "$native/pilot" "$native/bootstrap-owner"; do
                otool -L "$executable" | tail -n +2 | awk '{print $1}' > "$work/thin-links"
                if grep -vE '^(/usr/lib/|/System/Library/)' "$work/thin-links"; then
                    echo 'Unexpected third-party library in the thin companion' >&2
                    exit 6
                fi
            done
            python3 -B pilot/thin_handoff.py build "$work" "$resources" \
                --libobs-source "$work/source/$top/libobs" --simde-source "$simde_include/simde" \
                "${intel_receipt_args[@]}"
        fi
    else
        ditto "$native_payload" "$native"
    fi
    mkdir -p "$native/scripts"
    if [[ "$arch" == arm64 ]]; then
        mkdir -p "$native/smart-turn"
        cp pilot/smart-turn/{score_pipe.py,whisper_features_upstream.py,LICENSE,LICENSE.pipecat-features,LICENSE.apache-2.0,smart-turn-v3.2-cpu.onnx} "$native/smart-turn/"
    fi
    cp pilot/{worker_macos.py,worker.py,transcript_recording.py,settings_contract.py,speech_gate.py,silero_gate.py,mac_assets.py,mac_translation.py,mac_argos.py,argos_assets.py,mac_model_state.py,supervise_macos.py,native_voice.py,native_argos.py,argos_overlay.py,wav_packet.py,MACOS-NOTICES.md} "$native/scripts/"
    lipo "$native/pilot" -verify_arch "$arch"
    if [[ "$thin_pkg" != 1 ]]; then
    [[ -x "$native/python/bin/python3.12" ]]
    lipo "$native/python/bin/python3.12" -verify_arch arm64
    # Fail before executing the staged runtime if binaries or resources escape the package.
    python3 - "$native" <<'PY'
from pathlib import Path
import sys
root = Path(sys.argv[1]).resolve()
for p in root.rglob("*"):
    if p.is_symlink() and not p.resolve(strict=True).is_relative_to(root):
        raise ValueError(f"Non-relocatable runtime link: {p.relative_to(root)}")
    if p.is_dir() and p.suffix in {".app", ".framework"}:
        raise ValueError(f"Nested bundle requires explicit signing rules: {p.relative_to(root)}")
PY
    "$native/python/bin/python3.12" -E -s -B - "$native" "$native_pkg_smoke" <<'PY'
from pathlib import Path
import platform, sys
root = Path(sys.argv[1]).resolve()
assert platform.machine() == "arm64" and sys.version_info[:2] == (3, 12)
assert Path(sys.prefix).resolve().is_relative_to(root / "python")
sys.path.insert(0, str(root / "scripts"))
from piper_tts import PiperVoice
from pywhispercpp.model import Model
import importlib.util, qrcode, webrtcvad
assert importlib.util.find_spec('imageio_ffmpeg') is None
from native_voice import checked_voice
if sys.argv[2] == "1":
    assert not any((root / leaf).exists() for leaf in ("voice", "models", "argos"))
else:
    assert checked_voice(root / "voice") is not None
PY
    fi
    native_flags+=(-DOBS_LAN_BUNDLED_COMPANION=1)
    native_sources+=(obs/native_macos.c)
fi
qt_ids=()
if [[ "$thin_pkg" == 1 ]]; then
    # Headers come from the version-matched upstream SDK; links come only from the host app.
    qt_archive="$(fetch_obs macos-qt6)"
    mkdir -p "$work/qt-sdk"
    tar -xJf "$qt_archive" -C "$work/qt-sdk"
    qt_core="$(find "$work/qt-sdk" -type d -name QtCore.framework -print -quit)"
    [[ -n "$qt_core" ]] || { echo 'No QtCore.framework in pinned OBS Qt SDK' >&2; exit 6; }
    qt_root="$(dirname "$qt_core")"
    qt_headers=()
    qt_links=()
    for qt in QtCore QtGui QtWidgets; do
        headers="$(find "$qt_root/$qt.framework/Versions" -type d -name Headers -print -quit)"
        [[ -n "$headers" && -f "$frameworks/$qt.framework/$qt" ]]
        qt_headers+=(-I"$headers")
        qt_binary="$frameworks/$qt.framework/$qt"
        lipo "$qt_binary" -verify_arch "$arch"
        qt_links+=("$qt_binary")
        id="$(otool -D "$qt_binary" | sed -n '2p')"
        [[ "$id" == @rpath/"$qt.framework"/Versions/*/"$qt" ]]
        qt_ids+=("$id")
    done
    native_objects=()
    for source in "${native_sources[@]}"; do
        object="$work/$(basename "$source" .c).o"
        clang -std=c11 -arch "$arch" -mmacosx-version-min=14.0 -O2 "${includes[@]}"             "${native_flags[@]}" -DOBS_LAN_MAC_DOCK=1 -c "$source" -o "$object"
        native_objects+=("$object")
    done
    clang++ -std=c++17 -arch "$arch" -mmacosx-version-min=14.0 -O2 -F"$qt_root" "${qt_headers[@]}"         -c obs/panel-macos.cpp -o "$work/panel-macos.o"
    clang++ -arch "$arch" -mmacosx-version-min=14.0 -bundle "${native_objects[@]}"         "$work/panel-macos.o" "$libobs" "${qt_links[@]}" -o "$bin"
else
    clang -std=c11 -arch "$arch" -mmacosx-version-min=13.0 -O2 -bundle "${includes[@]}" "${native_flags[@]}" "${native_sources[@]}" "$libobs" -o "$bin"
fi
if [[ "$(lipo -archs "$bin")" != "$arch" ]]; then echo 'Wrong plugin architecture' >&2; exit 4; fi
otool -L "$bin"
libid="$(otool -D "$libobs" | sed -n '2p')"
[[ "$libid" == @rpath/* ]] || { echo 'Unexpected libOBS install name' >&2; exit 5; }
otool -L "$bin" | grep -F "$libid"
if [[ "$thin_receipt" == 1 ]]; then
    otool -L "$bin" | tail -n +2 | awk '{print $1}' > "$work/plugin-links"
    while IFS= read -r linked; do
        if [[ "$linked" != "$libid" && "$linked" != /usr/lib/* && "$linked" != /System/Library/* ]]; then
            allowed=0
            for expected in "${qt_ids[@]}"; do
                if [[ "$linked" == "$expected" ]]; then allowed=1; break; fi
            done
            if [[ "$allowed" == 1 ]]; then continue; fi
            echo "Undeclared native plugin linkage: $linked" >&2
            exit 6
        fi
    done < "$work/plugin-links"
fi
if otool -L "$bin" | tail -n +2 | awk '{print $1}' | grep -vE '^(@rpath/|/usr/lib/|/System/Library/)' ; then
    echo 'Plugin contains a nonportable dynamic dependency' >&2
    exit 5
fi

codesign_args=(--force --sign "${APPLE_APPLICATION_IDENTITY:--}")
if [[ -n "${APPLE_APPLICATION_IDENTITY:-}" ]]; then codesign_args+=(--timestamp --options runtime); fi

if [[ -n "$native_payload" || "$thin_pkg" == 1 ]]; then
    # Sign the exact Mach-O payload files before sealing the plugin resource tree.
    while IFS= read -r -d '' binary; do
        if file -b "$binary" | grep -q 'Mach-O'; then
            codesign "${codesign_args[@]}" "$binary"
            codesign --verify --strict "$binary"
        fi
    done < <(find "$native" -type f -print0)
fi
codesign "${codesign_args[@]}" "$plug"
codesign --verify --strict "$plug"
# The host supplies its framework search path. Match it in the headless test.
clang -std=c11 -arch "$arch" -O2 "${includes[@]}" obs/smoke.c "$libobs" "-Wl,-rpath,$frameworks" -o "$work/smoke"
OBS_LAN_NATIVE_CAPTURE_ONLY=1 "$work/smoke" "$bin" "$resources"
if [[ "${OBS_LAN_MACOS_LIVE_CHECK:-0}" == 1 ]]; then
    [[ "$arch" == arm64 ]]
    bash pilot/check-macos.sh "$bin" "$resources" "$libobs" "$simde_include" "$work/source/$top/libobs" "$frameworks"
fi

if [[ "${OBS_LAN_MAC_TEST_ONLY:-0}" == 1 && "$native_pkg_smoke" != 1 ]]; then exit 0; fi

component="$work/components/obs-lan-interpreter.pkg"
pkgbuild --root "$payload" --install-location / --identifier "$bundle_id" --version "$marketing_version" "$component"
cat >"$work/distribution.xml" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<installer-gui-script minSpecVersion="1.0">
  <title>OBS LAN Interpreter</title>
  <options hostArchitectures="$arch" customize="never" allow-external-scripts="no"/>
  <domains enable_currentUserHome="true" enable_localSystem="false" enable_anywhere="false"/>
  <choices-outline><line choice="plugin"/></choices-outline>
  <choice id="plugin" title="OBS LAN Interpreter"><pkg-ref id="$bundle_id"/></choice>
  <pkg-ref id="$bundle_id" version="$marketing_version">obs-lan-interpreter.pkg</pkg-ref>
</installer-gui-script>
EOF
if [[ "$native_pkg_smoke" == 1 ]]; then
    out="$work/native-private.pkg"
else
    mkdir -p dist
    out="$PWD/dist/obs-lan-interpreter-v$asset_version-macos-$arch.pkg"
fi
pkg_args=(--distribution "$work/distribution.xml" --package-path "$work/components")
if [[ -n "${APPLE_INSTALLER_IDENTITY:-}" ]]; then pkg_args+=(--sign "$APPLE_INSTALLER_IDENTITY"); fi
productbuild "${pkg_args[@]}" "$out"
pkgutil --expand-full "$out" "$work/expanded"
if [[ "$native_pkg_smoke" == 1 ]]; then
    extracted="$(python3 -B pilot/verify_native_pkg.py "$work/expanded" "$marketing_version" "$thin_pkg" "$arch")"
    extracted_bin="$extracted/Contents/MacOS/obs-lan-interpreter"
    extracted_resources="$extracted/Contents/Resources"
    extracted_runtime="$extracted_resources/native-runtime"
    cmp "$bin" "$extracted_bin"
    codesign --verify --strict "$extracted"
    lipo "$extracted_bin" -verify_arch "$arch"
    lipo "$extracted_runtime/pilot" -verify_arch "$arch"
    OBS_LAN_NATIVE_CAPTURE_ONLY=1 "$work/smoke" "$extracted_bin" "$extracted_resources" "$extracted_runtime"
    if [[ "$thin_pkg" == 1 ]]; then
        lipo "$extracted_runtime/bootstrap-owner" -verify_arch "$arch"
        minimal="$(find "$work/qt-sdk" -name libqminimal.dylib -print -quit)"
        [[ -n "$minimal" ]] || { echo 'Pinned Qt SDK lacks the minimal platform; will not use a desktop.' >&2; exit 6; }
        lipo "$minimal" -verify_arch "$arch"
        clang++ -std=c++17 -arch "$arch" -mmacosx-version-min=14.0 -O2 -F"$qt_root"             "${qt_headers[@]}" "${includes[@]}" obs/smoke-panel-macos.cpp "$libobs" "${qt_links[@]}"             "-Wl,-rpath,$frameworks" -Wl,-export_dynamic -o "$work/smoke-panel"
        mkdir -p "$work/panel-home"
        env HOME="$work/panel-home" QT_QPA_PLATFORM=minimal QT_QPA_PLATFORM_PLUGIN_PATH="$(dirname "$minimal")"             OBS_LAN_NATIVE_CAPTURE_ONLY=1 /usr/bin/perl -e 'alarm shift; exec @ARGV or die $!'                 25 "$work/smoke-panel" "$extracted_bin" "$extracted_resources"
        echo "Verified scratch-only thin PKG size: $(wc -c < "$out" | tr -d ' ') bytes"
        driver="$OBS_LAN_CI_HOST_PYTHON"
    else
        driver="$extracted_runtime/python/bin/python3.12"
        lipo "$driver" -verify_arch arm64
        "$driver" -E -s -B pilot/check_extracted_runtime.py "$extracted_runtime" "$OBS_LAN_CI_NATIVE_VOICE_CACHE"
    fi
    if [[ "${OBS_LAN_CI_NATIVE_PKG_E2E:-0}" == 1 ]]; then
        [[ -f "${OBS_LAN_CI_NATIVE_BASE_WEIGHT:-}" ]] || exit 6
        clang -std=c11 -arch "$arch" -O2 -DOBS_LAN_FIXTURE_STAGED_FEED=1 "${includes[@]}" \
            pilot/feed-obs.c "$libobs" "-Wl,-rpath,$frameworks" -o "$work/extracted-feed"
        mkdir "$work/e2e"
        "$driver" -E -s -B pilot/ci_extracted/check.py \
            "$work/extracted-feed" "$extracted" "$work/e2e" \
            "$OBS_LAN_CI_NATIVE_VOICE_CACHE" "$OBS_LAN_CI_NATIVE_BASE_WEIGHT" "$thin_pkg"
    fi
    if [[ "$thin_receipt" == 1 ]]; then
        "$driver" -E -s -B pilot/thin_handoff.py verify "$work" "$extracted_resources" --pkg "$out" --arch "$arch"
    fi
    echo "Native $arch PKG expanded, home-relative plugin loaded, and relocated runtime passed."
    if [[ -n "${OBS_LAN_NATIVE_RELEASE_TAG:-}" ]]; then
        [[ "$thin_pkg" == 1 && "$thin_receipt" == 1 && "${OBS_LAN_CI_NATIVE_THIN_ARGOS:-0}" == 1 ]]
        "$driver" -E -s -B scripts/stage_native_pair.py "$out" \
            "$work/obs-lan-interpreter-$arch-test-source.tar.gz" \
            "${RUNNER_TEMP:?}/native-release" "macos-$arch"
    fi
    exit 0
fi
payload_bin="$(find "$work/expanded" -type f -path '*/obs-lan-interpreter.plugin/Contents/MacOS/obs-lan-interpreter' -print)"
[[ -n "$payload_bin" && "$(lipo -archs "$payload_bin")" == "$arch" ]]
cmp "$bin" "$payload_bin"

if [[ -n "${APPLE_NOTARY_KEY_FILE:-}" ]]; then
    xcrun notarytool submit "$out" --key "$APPLE_NOTARY_KEY_FILE" --key-id "$APPLE_NOTARY_KEY_ID" --issuer "$APPLE_NOTARY_ISSUER_ID" --wait
    xcrun stapler staple "$out"
    xcrun stapler validate "$out"
fi
python3 scripts/release.py checksum "$out"
