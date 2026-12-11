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
