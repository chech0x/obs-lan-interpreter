#!/bin/sh
# Helpers for the Apple Silicon first-use prototype. Called with a fixed package lock.
validate_lock() {
    LC_ALL=C /usr/bin/awk '
        function bad() { failures=1; exit }
        NF != 3 || length($1) != 64 || $1 ~ /[^a-f0-9]/ { bad() }
        seen[$2]++ { bad() }
        NR == 1 && ($2 != "python-arm64.tar.gz" ||
            $3 != "https://github.com/astral-sh/python-build-standalone/releases/download/20261208/cpython-3.12.16%2B20261208-aarch64-apple-darwin-install_only.tar.gz") { bad() }
        NR > 1 && ($2 !~ /^[A-Za-z0-9._+-]+\.whl$/ ||
            $2 ~ /^imageio[_-]ffmpeg/ ||
            index($3, "https://files.pythonhosted.org/packages/") != 1 ||
            substr($3, length($3)-length($2)) != "/" $2) { bad() }
        END { if (failures || NR < 2) exit 1 }
    ' "$1"
}

sha_of() {
    /usr/bin/shasum -a 256 "$1" | /usr/bin/awk '{print $1}'
}

verify_file() {
    [ -f "$2" ] && [ ! -L "$2" ] && [ "$(sha_of "$2")" = "$1" ]
}

payload_inventory() {
    (cd "$1" || exit 1
     {
         /usr/bin/find python -type f -exec /usr/bin/shasum -a 256 {} +
         /usr/bin/find python -type l -exec /bin/sh -c '
             for link in "$@"; do
                 target=$(/usr/bin/readlink "$link") || exit 1
                 printf "symlink %s -> %s\n" "$link" "$target"
             done' sh {} +
     } | LC_ALL=C /usr/bin/sort)
}

verify_cache() {
    [ -d "$1" ] && [ ! -L "$1" ] &&
        [ -x "$1/python/bin/python3.12" ] &&
        [ -f "$1/payload.sha256" ] && [ ! -L "$1/payload.sha256" ] &&
        payload_inventory "$1" | /usr/bin/cmp -s - "$1/payload.sha256"
}

verify_tar_paths() {
    LC_ALL=C /usr/bin/awk '
        $0 !~ /^python(\/|$)/ || $0 ~ /(^|\/)\.\.(\/|$)/ { failures=1; exit }
        END { if (failures || NR < 2) exit 1 }
    ' "$1"
}
