#!/usr/bin/env bash
set -euo pipefail
umask 077
OUT="${RUNNER_TEMP:?}/obs-apple-signing"
mkdir -p "$OUT"
for name in APPLE_CERTIFICATES_P12_BASE64 APPLE_CERTIFICATE_PASSWORD APPLE_APPLICATION_IDENTITY APPLE_INSTALLER_IDENTITY APPLE_NOTARY_KEY_BASE64 APPLE_NOTARY_KEY_ID APPLE_NOTARY_ISSUER_ID; do
    [[ -n "${!name:-}" ]] || { echo "Missing configured signing secret: $name" >&2; exit 1; }
done
python3 - "$OUT" <<'PY'
import base64
import os
import pathlib
import sys
out = pathlib.Path(sys.argv[1])
for name, filename in (("APPLE_CERTIFICATES_P12_BASE64", "identities.p12"), ("APPLE_NOTARY_KEY_BASE64", "notary.p8")):
    data = "".join(os.environ[name].split())
    (out / filename).write_bytes(base64.b64decode(data, validate=True))
PY
password="$(openssl rand -hex 32)"
keychain="$OUT/build.keychain-db"
security create-keychain -p "$password" "$keychain"
security set-keychain-settings -lut 21600 "$keychain"
security unlock-keychain -p "$password" "$keychain"
security import "$OUT/identities.p12" -k "$keychain" -P "$APPLE_CERTIFICATE_PASSWORD" -T /usr/bin/codesign -T /usr/bin/productbuild
security set-key-partition-list -S apple-tool:,apple: -s -k "$password" "$keychain" >/dev/null
security list-keychains -d user -s "$keychain" "$(security default-keychain -d user | tr -d '" ' )"
export APPLE_NOTARY_KEY_FILE="$OUT/notary.p8"
cleanup() {
    security delete-keychain "$keychain" >/dev/null 2>&1 || true
    rm -rf "$OUT"
}
trap cleanup EXIT
bash obs/package-macos.sh "$@"
