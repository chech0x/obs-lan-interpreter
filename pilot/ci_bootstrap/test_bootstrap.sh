#!/bin/sh
set -eu
here="$(CDPATH= cd -- "$(/usr/bin/dirname -- "$0")" && pwd -P)"
. "$here/bootstrap_lib.sh"
scratch=$(/usr/bin/mktemp -d)
trap 'rm -rf -- "$scratch"' EXIT

validate_lock "$here/arm64-wav-runtime.lock"
test "$(/usr/bin/wc -l < "$here/arm64-wav-runtime.lock" | tr -d ' ')" = "19"
cp "$here/arm64-wav-runtime.lock" "$scratch/bad"
head -n 2 "$scratch/bad" >>"$scratch/duplicate"
cat "$scratch/bad" >>"$scratch/duplicate"
! validate_lock "$scratch/duplicate"
sed 's,https://files.pythonhosted.org/,https://example.test/,' "$scratch/bad" >"$scratch/mirror"
! validate_lock "$scratch/mirror"
mkdir -p "$scratch/payload/python/bin"
printf '#!/bin/sh\nexit 0\n' >"$scratch/payload/python/bin/python3.12"
chmod +x "$scratch/payload/python/bin/python3.12"
ln -s python3.12 "$scratch/payload/python/bin/python"
payload_inventory "$scratch/payload" >"$scratch/payload/payload.sha256"
verify_cache "$scratch/payload"
rm "$scratch/payload/python/bin/python"
ln -s /bin/sh "$scratch/payload/python/bin/python"
! verify_cache "$scratch/payload"
printf 'python/\npython/bin/python3.12\n' >"$scratch/paths"
verify_tar_paths "$scratch/paths"
printf 'python/../../script\n' >>"$scratch/paths"
! verify_tar_paths "$scratch/paths"
printf 'fixture\n' >"$scratch/hash"
verify_file "$(sha_of "$scratch/hash")" "$scratch/hash"
! verify_file '000' "$scratch/hash"
echo 'Bootstrap stock-tool policy fixtures passed.'
