#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

arch="${1:?x86_64 or arm64 required}"
asset_version="${2:?package filename version required}"
[[ "$arch" == x86_64 || "$arch" == arm64 ]] || exit 2
[[ "$(uname -m)" == "$arch" ]] || { echo 'Runner architecture mismatch' >&2; exit 2; }
[[ "$asset_version" =~ ^[0-9][A-Za-z0-9._-]{0,128}$ ]] || exit 2
# Apple bundle/package metadata uses a numeric marketing version, not a suffix.
marketing_version="$(printf '%s\n' "$asset_version" | grep -oE '^[0-9]+\.[0-9]+\.[0-9]+')"
version="$(python3 -c 'import json; print(json.load(open("obs/buildspec.json"))["version"])')"
archive="$(python3 scripts/fetch_obs.py source)"
dmg="$(python3 scripts/fetch_obs.py "macos-$arch")"
work="$(mktemp -d "${RUNNER_TEMP:-/tmp}/obs-lan-macos.XXXXXXXX")"
mount="$work/volume"
mounted=0
cleanup() {
    if (( mounted )); then hdiutil detach "$mount" >/dev/null || true; fi
    rm -rf "$work"
}
trap cleanup EXIT
mkdir -p "$mount" "$work/source" dist
top="obs-studio-$version-sources"
tar -xzf "$archive" -C "$work/source" "$top/libobs"
# Match the prebuilt dependencies pinned in OBS's own CMakePresets.json.
deps="$(python3 scripts/fetch_obs.py macos-deps)"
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
</dict></plist>
EOF
plutil -lint "$plug/Contents/Info.plist"
clang -std=c11 -arch "$arch" -mmacosx-version-min=13.0 -O2 -bundle "${includes[@]}" obs/plugin.c "$libobs" -o "$bin"
if [[ "$(lipo -archs "$bin")" != "$arch" ]]; then echo 'Wrong plugin architecture' >&2; exit 4; fi
otool -L "$bin"
libid="$(otool -D "$libobs" | sed -n '2p')"
[[ "$libid" == @rpath/* ]] || { echo 'Unexpected libOBS install name' >&2; exit 5; }
otool -L "$bin" | grep -F "$libid"
if otool -L "$bin" | tail -n +2 | awk '{print $1}' | grep -vE '^(@rpath/|/usr/lib/|/System/Library/)' ; then
    echo 'Plugin contains a nonportable dynamic dependency' >&2
    exit 5
fi

codesign_args=(--force --sign "${APPLE_APPLICATION_IDENTITY:--}")
if [[ -n "${APPLE_APPLICATION_IDENTITY:-}" ]]; then codesign_args+=(--timestamp --options runtime); fi
codesign "${codesign_args[@]}" "$plug"
codesign --verify --strict "$plug"
# The host supplies its framework search path. Match it in the headless test.
clang -std=c11 -arch "$arch" -O2 "${includes[@]}" obs/smoke.c "$libobs" "-Wl,-rpath,$frameworks" -o "$work/smoke"
"$work/smoke" "$bin" "$resources"
if [[ "${OBS_LAN_MACOS_LIVE_CHECK:-0}" == 1 ]]; then
    [[ "$arch" == arm64 ]]
    bash pilot/check-macos.sh "$bin" "$resources" "$libobs" "$simde_include" "$work/source/$top/libobs" "$frameworks"
fi

if [[ "${OBS_LAN_MAC_TEST_ONLY:-0}" == 1 ]]; then exit 0; fi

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
out="$PWD/dist/obs-lan-interpreter-v$asset_version-macos-$arch.pkg"
pkg_args=(--distribution "$work/distribution.xml" --package-path "$work/components")
if [[ -n "${APPLE_INSTALLER_IDENTITY:-}" ]]; then pkg_args+=(--sign "$APPLE_INSTALLER_IDENTITY"); fi
productbuild "${pkg_args[@]}" "$out"
pkgutil --expand-full "$out" "$work/expanded"
payload_bin="$(find "$work/expanded" -type f -path '*/obs-lan-interpreter.plugin/Contents/MacOS/obs-lan-interpreter' -print)"
[[ -n "$payload_bin" && "$(lipo -archs "$payload_bin")" == "$arch" ]]
cmp "$bin" "$payload_bin"

if [[ -n "${APPLE_NOTARY_KEY_FILE:-}" ]]; then
    xcrun notarytool submit "$out" --key "$APPLE_NOTARY_KEY_FILE" --key-id "$APPLE_NOTARY_KEY_ID" --issuer "$APPLE_NOTARY_ISSUER_ID" --wait
    xcrun stapler staple "$out"
    xcrun stapler validate "$out"
fi
python3 scripts/release.py checksum "$out"
