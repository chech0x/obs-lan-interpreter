#!/usr/bin/env bash
# Independent native CT2 test before any Rust build, Whisper compile or OBS setup.
set -euo pipefail
cd "$(dirname "$0")/.."
[[ "${GITHUB_ACTIONS:-}" == true && "$(uname -s)" == Darwin && "$(uname -m)" == x86_64 ]]
[[ "$(/usr/sbin/sysctl -in sysctl.proc_translated 2>/dev/null || true)" != 1 ]]
umask 077
scratch="$(mktemp -d "${RUNNER_TEMP:?}/obs-intel-argos.XXXXXXXX")"
trap 'rm -rf -- "$scratch"' EXIT
source pilot/ci_bootstrap/bootstrap_lib.sh
lock=pilot/ci_bootstrap/x86_64-wav-runtime.lock
validate_lock "$lock" x86_64
download() {
    /usr/bin/curl -q --fail --silent --show-error --location --proto '=https' --proto-redir '=https' \
        --connect-timeout 10 --max-time 120 --max-filesize 536870912 "$3" >"$scratch/$2"
    verify_file "$1" "$scratch/$2"
}
read -r sha file url <"$lock"
download "$sha" "$file" "$url"
/usr/bin/tar -tzf "$scratch/$file" >"$scratch/archive-catalog"
verify_tar_paths "$scratch/archive-catalog"
/usr/bin/tar -xzf "$scratch/$file" -C "$scratch"
py="$scratch/python/bin/python3.12"
lipo "$py" -verify_arch x86_64
read -r sha file url < <(/usr/bin/awk '$2 ~ /^certifi-/ {print $0; exit}' "$lock")
[[ "$file" == certifi-*.whl ]]
download "$sha" "$file" "$url"
printf './%s --hash=sha256:%s\n' "$file" "$sha" >"$scratch/certifi.lock"
(cd "$scratch"; "$py" -E -s -B -m pip --isolated install --no-index --no-deps \
    --require-hashes -r certifi.lock)
mkdir "$scratch/home" "$scratch/oracle"
HOME="$scratch/home" "$py" -E -s -B pilot/intel_argos_oracle.py "$scratch/oracle"
