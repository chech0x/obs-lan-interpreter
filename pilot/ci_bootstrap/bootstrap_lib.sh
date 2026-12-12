#!/bin/sh
# Helpers for the Apple Silicon first-use prototype. Called with a fixed package lock.
validate_lock() {
    target="${2:-arm64}"
    case "$target" in arm64) triplet=aarch64;; x86_64) triplet=x86_64;; *) return 1;; esac
    LC_ALL=C /usr/bin/awk -v target="$target" -v triplet="$triplet" '
        function bad() { failures=1; exit }
        NF != 3 || length($1) != 64 || $1 ~ /[^a-f0-9]/ { bad() }
        seen[$2]++ { bad() }
        NR == 1 && ($2 != "python-" target ".tar.gz" ||
            $3 != "https://github.com/astral-sh/python-build-standalone/releases/download/20261208/cpython-3.12.16%2B20261208-" triplet "-apple-darwin-install_only.tar.gz") { bad() }
        NR > 1 && ($2 !~ /^[A-Za-z0-9._+-]+\.whl$/ ||
            $2 ~ /^imageio[_-]ffmpeg/ ||
            ($2 !~ /-none-any\.whl$/ && $2 !~ ("-macosx_[0-9]+_[0-9]+_(" target "|universal2)[.]whl$")) ||
            index($3, "https://files.pythonhosted.org/packages/") != 1 ||
            substr($3, length($3)-length($2)) != "/" $2) { bad() }
        END { if (failures || NR < 2) exit 1 }
    ' "$1"
}

sha_of() {
    digest_line=$(/usr/bin/shasum -a 256 "$1") || return 1
    printf '%s\n' "$digest_line" | /usr/bin/awk '{print $1}'
}

verify_file() {
    [ "${#1}" -eq 64 ] && [ -f "$2" ] && [ ! -L "$2" ] &&
        [ "$(sha_of "$2")" = "$1" ]
}

payload_inventory() {
    (cd "$1" || exit 1
     tmp=$(/usr/bin/mktemp -d "${TMPDIR:-/tmp}/obs-runtime-inventory.XXXXXXXX") || exit 1
     trap '/bin/rm -rf -- "$tmp"' EXIT
     /usr/bin/find python -type f -exec /usr/bin/shasum -a 256 {} + >"$tmp/inventory" || exit 1
     /usr/bin/find python -type l -exec /bin/sh -c '
         for link in "$@"; do
             target=$(/usr/bin/readlink "$link") || exit 1
             printf "symlink %s -> %s\n" "$link" "$target"
         done' sh {} + >>"$tmp/inventory" || exit 1
     [ -s "$tmp/inventory" ] || exit 1
     LC_ALL=C /usr/bin/sort "$tmp/inventory")
}

verify_cache() {
    [ -d "$1" ] && [ ! -L "$1" ] &&
        [ -x "$1/python/bin/python3.12" ] &&
        [ -s "$1/payload.sha256" ] && [ ! -L "$1/payload.sha256" ] &&
        payload_inventory "$1" | /usr/bin/cmp -s - "$1/payload.sha256"
}

verify_tar_paths() {
    LC_ALL=C /usr/bin/awk '
        $0 !~ /^python(\/|$)/ || $0 ~ /(^|\/)\.\.(\/|$)/ { failures=1; exit }
        END { if (failures || NR < 2) exit 1 }
    ' "$1"
}

# Used by the Intel package bootstrap before any network or warm-cache access.
# No path or digest is accepted from ambient test or caller environment.
resolve_intel_wheel() (
    set -eu
    root="$1/intel-wheel"
    name=pywhispercpp-1.5.1-cp312-cp312-macosx_14_0_x86_64.whl
    pin="$root/wheel.sha256"
    wheel="$root/$name"
    [ -d "$root" ] && [ ! -L "$root" ] &&
        [ -f "$pin" ] && [ ! -L "$pin" ] &&
        [ -f "$wheel" ] && [ ! -L "$wheel" ] || exit 2
    [ "$(/usr/bin/wc -l <"$pin" | /usr/bin/tr -d ' ')" = 1 ] || exit 2
    IFS=' ' read -r digest declared extra <"$pin"
    [ "$declared" = "$name" ] && [ -z "$extra" ] && verify_file "$digest" "$wheel" || exit 2
    printf '%s\n' "$digest"
)
