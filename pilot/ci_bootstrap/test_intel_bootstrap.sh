#!/bin/sh
set -eu
here="$(CDPATH= cd -- "$(/usr/bin/dirname -- "$0")" && pwd -P)"
. "$here/bootstrap_lib.sh"

validate_lock "$here/x86_64-wav-runtime.lock" x86_64
! validate_lock "$here/x86_64-wav-runtime.lock" arm64
validate_lock "$here/arm64-wav-runtime.lock" arm64
! validate_lock "$here/arm64-wav-runtime.lock" x86_64
test "$(/usr/bin/wc -l < "$here/x86_64-wav-runtime.lock" | tr -d ' ')" = 22
test "$(/usr/bin/wc -l < "$here/x86_64-argos-extra.lock" | tr -d ' ')" = 9
! grep -iE 'arm64|pywhispercpp|imageio[_-]ffmpeg' "$here/x86_64-wav-runtime.lock"
grep -q 'onnxruntime-1.23.2-cp312-cp312-macosx_13_0_x86_64.whl' "$here/x86_64-wav-runtime.lock"
grep -q 'ctranslate2-4.9.2-cp312-cp312-macosx_11_0_x86_64.whl' "$here/x86_64-argos-extra.lock"
echo 'Intel runtime and optional Argos pins validated; wrong-architecture locks rejected.'

scratch="$(/usr/bin/mktemp -d "${TMPDIR:-/tmp}/obs-intel-resource-test.XXXXXXXX")"
cleanup() { /bin/rm -rf -- "$scratch"; }
trap cleanup EXIT
name=pywhispercpp-1.5.1-cp312-cp312-macosx_14_0_x86_64.whl
/bin/mkdir "$scratch/intel-wheel"
printf 'fixture-only bytes' >"$scratch/intel-wheel/$name"
sha="$(sha_of "$scratch/intel-wheel/$name")"
# Even obsolete test overrides cannot supply a missing packaged manifest.
export ONLY_CI_INTEL_WHEEL="$scratch/intel-wheel/$name" ONLY_CI_INTEL_WHEEL_SHA="$sha"
if resolve_intel_wheel "$scratch"; then echo "Invalid Intel input was accepted" >&2; exit 1; fi
printf '%s  ../%s\n' "$sha" "$name" >"$scratch/intel-wheel/wheel.sha256"
if resolve_intel_wheel "$scratch"; then echo "Invalid Intel input was accepted" >&2; exit 1; fi
printf '%s  %s\n' "$sha" "$name" >"$scratch/intel-wheel/wheel.sha256"
test "$(resolve_intel_wheel "$scratch")" = "$sha"
printf 'tampered' >> "$scratch/intel-wheel/$name"
if resolve_intel_wheel "$scratch"; then echo "Invalid Intel input was accepted" >&2; exit 1; fi
echo 'Intel bootstrap requires the sealed fixed member; path overrides and altered bytes rejected.'
