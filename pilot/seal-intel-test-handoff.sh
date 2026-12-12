#!/usr/bin/env bash
# Delivery-only closure for the existing native Intel test. Never stage plaintext as an artifact.
set -euo pipefail
[[ "${GITHUB_EVENT_NAME:-}" == push && "${GITHUB_REF:-}" == refs/heads/test/interpreter-intel-smoke &&
   "$(uname -sm)" == 'Darwin x86_64' && "${OBS_LAN_CI_NATIVE_THIN_PKG:-}" == 1 &&
   "${OBS_LAN_CI_THIN_SOURCE_RECEIPT:-}" == 1 && "${OBS_LAN_CI_NATIVE_THIN_ARGOS:-}" == 1 ]]
umask 077
work="${1:?verified private scratch package directory required}"
cert="$work/handoff-public.crt"
printf '%s' "${OBS_LAN_CI_INTEL_HANDOFF_CERT_B64:?temporary public recipient required}" | /usr/bin/base64 -D >"$cert"
openssl_bin="$(brew --prefix openssl@3)/bin/openssl"
"$openssl_bin" x509 -in "$cert" -noout -checkend 0
files=(native-private.pkg native-private.pkg.sha256 obs-lan-interpreter-x86_64-test-source.tar.gz obs-lan-interpreter-x86_64-test-source.tar.gz.sha256)
(cd "$work" && /usr/bin/shasum -a 256 -c -- "${files[1]}" "${files[3]}")
sealed="${RUNNER_TEMP:?}/obs-interpreter-intel-test.cms"
[[ ! -e "$sealed" ]]
/usr/bin/tar -C "$work" -cf - "${files[@]}" |
    "$openssl_bin" cms -encrypt -aes-256-gcm -binary -outform DER -recip "$cert" -out "$sealed"
[[ -s "$sealed" ]]
"$openssl_bin" cms -cmsout -inform DER -in "$sealed" -out /dev/null
echo 'Intel package and exact corresponding sources verified and encrypted to the one-time recipient.'
