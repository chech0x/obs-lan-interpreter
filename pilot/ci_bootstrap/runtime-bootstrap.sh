#!/bin/sh
# Private prototype. Not included in the production installer.
# Use: /bin/sh runtime-bootstrap.sh ABSOLUTE_PRIVATE_CACHE_DIRECTORY
# Stdout is the verified Python path only; errors go to the companion log.
set -eu
umask 077
PATH=/usr/bin:/bin:/usr/sbin:/sbin
export PATH
unset PYTHONHOME PYTHONPATH PIP_CONFIG_FILE
[ "$#" = 1 ] || exit 2
base="$1"
case "$base" in /*) ;; *) exit 2 ;; esac
case "$base" in /|*"/../"*|*"/.."|*"/./"*|*"/.") exit 2 ;; esac
[ "$(/usr/bin/uname -s)" = Darwin ] && [ "$(/usr/bin/uname -m)" = arm64 ] || exit 2
major=$(/usr/bin/sw_vers -productVersion | /usr/bin/cut -d . -f 1)
[ "$major" -ge 14 ] || { echo 'The pinned ARM64 wheel set requires macOS 14 or later.' >&2; exit 2; }
here="$(CDPATH= cd -- "$(/usr/bin/dirname -- "$0")" && pwd -P)"
. "$here/bootstrap_lib.sh"
lock="$here/arm64-wav-runtime.lock"
validate_lock "$lock" || { echo 'Invalid pinned runtime manifest.' >&2; exit 2; }
[ -d "$base" ] || /bin/mkdir -m 700 "$base"
[ ! -L "$base" ] &&
    [ "$(/usr/bin/stat -f '%u:%Lp' "$base")" = "$(/usr/bin/id -u):700" ] || {
        echo 'Runtime cache must be private and user-owned.' >&2; exit 2;
    }
dest="$base/wav-arm64-$(sha_of "$lock")"
if verify_cache "$dest"; then
    printf '%s\n' "$dest/python/bin/python3.12"
    exit 0
fi
if [ -e "$dest" ] || [ -L "$dest" ]; then
    echo 'Runtime cache needs repair under an exclusive owner lock. It was not overwritten.' >&2
    exit 3
fi
scratch=$(/usr/bin/mktemp -d "$base/.pending.XXXXXXXX")
cleanup() { /bin/rm -rf -- "$scratch"; }
trap cleanup EXIT
trap 'exit 130' HUP INT TERM
/bin/mkdir "$scratch/wheels" "$scratch/payload"
deadline=$(( $(/bin/date +%s) + 240 ))
download() {
    remaining=$(( deadline - $(/bin/date +%s) ))
    [ "$remaining" -gt 0 ] || return 1
    /usr/bin/curl -q --fail --silent --show-error --location \
        --proto '=https' --proto-redir '=https' --connect-timeout 10 \
        --max-time "$remaining" --max-filesize 536870912 -- "$2" >"$3" &&
        verify_file "$1" "$3"
}
{
    IFS=' ' read -r hash name url
    download "$hash" "$url" "$scratch/$name" || { echo 'Pinned CPython download or hash check failed.' >&2; exit 4; }
    /usr/bin/tar -tzf "$scratch/$name" >"$scratch/catalog"
    verify_tar_paths "$scratch/catalog" || { echo 'Unexpected runtime archive layout.' >&2; exit 4; }
    /usr/bin/tar -xzf "$scratch/$name" -C "$scratch/payload"
    while IFS=' ' read -r hash name url; do
        download "$hash" "$url" "$scratch/wheels/$name" || {
            echo "Pinned wheel failed integrity check: $name" >&2; exit 4;
        }
        printf './%s --hash=sha256:%s\n' "$name" "$hash"
    done >"$scratch/wheels/pinned.txt"
} <"$lock"
python="$scratch/payload/python/bin/python3.12"
[ -x "$python" ] || exit 4
"$python" -E -s -B - "$scratch/payload" <<'PY'
from pathlib import Path
import platform, sys
root = Path(sys.argv[1]).resolve(strict=True)
assert platform.machine() == "arm64" and sys.version_info[:3] == (3, 12, 16)
assert Path(sys.prefix).resolve().is_relative_to(root / "python")
for entry in (root/"python").rglob("*"):
    if entry.is_symlink():
        assert entry.resolve(strict=True).is_relative_to(root), entry
PY
(
    cd "$scratch/wheels"
    "$python" -E -s -B -m pip --isolated install --no-index --no-cache-dir \
        --only-binary=:all: --no-deps --no-compile --require-hashes -r pinned.txt >&2
)
"$python" -E -s -B -m pip --isolated check >&2
"$python" -E -s -B -c 'import certifi,numpy,onnxruntime,pywhispercpp.model,piper_tts,qrcode,PIL,webrtcvad'
payload_inventory "$scratch/payload" >"$scratch/payload/payload.sha256"
verify_cache "$scratch/payload"
"$python" -E -s -B - "$scratch/payload" "$dest" <<'PY'
import errno, os, sys
try:
    os.rename(sys.argv[1], sys.argv[2])
except OSError as e:
    if e.errno not in (errno.EEXIST, errno.ENOTEMPTY):
        raise
PY
verify_cache "$dest" || exit 5
printf '%s\n' "$dest/python/bin/python3.12"
