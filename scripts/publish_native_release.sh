#!/usr/bin/env bash
# Runs only after all native providers in a single tag run have passed.
set -euo pipefail
[[ "${GITHUB_EVENT_NAME:?}" == push && "${GITHUB_REF:?}" == "refs/tags/${TAG:?}" ]]
[[ "$(git rev-parse HEAD)" == "${GITHUB_SHA:?}" ]]
python3 -B scripts/native_candidate.py candidate --tag "$TAG" --commit "$GITHUB_SHA" \
    --run "${GITHUB_RUN_ID:?}" --output SHA256SUMS.txt
mkdir release-delivery
while read -r _hash name; do
    # The gate above validated safe names, uniqueness and file contents.
    artifact="$(find candidate -type f -name "$name" -print)"
    cp -- "$artifact" "release-delivery/$name"
done < SHA256SUMS.txt
cp -- SHA256SUMS.txt release-delivery/
(cd release-delivery && sha256sum --check SHA256SUMS.txt)
(
    cd release-delivery
    sha256sum -- * | LC_ALL=C sort -k2
) > expected-assets.txt

# Never overwrite or replace an existing release or its files.
existing="$(gh api --paginate "repos/$GITHUB_REPOSITORY/releases" --jq ".[] | select(.tag_name == \"$TAG\") | .id")"
[[ -z "$existing" ]] || { echo "Release or draft already exists for $TAG" >&2; exit 1; }
opts=()
if [[ "$PRERELEASE" == true ]]; then opts+=(--prerelease --latest=false); fi
gh release create "$TAG" release-delivery/* --repo "$GITHUB_REPOSITORY" --verify-tag --draft "${opts[@]}" \
    --title "OBS LAN Interpreter $TAG" --generate-notes \
    --notes 'Paquetes nativos para Windows x64, macOS Apple Silicon y macOS Intel. Whisper y Argos descargan sus modelos en el primer uso; no se incluyen pesos en el instalador. Incluye fuentes correspondientes y SHA256SUMS.txt. Los instaladores macOS no están notarizados.'

id="$(gh api --paginate "repos/$GITHUB_REPOSITORY/releases" --jq ".[] | select(.tag_name == \"$TAG\" and .draft == true) | .id")"
[[ "$id" =~ ^[0-9]+$ ]]
gh api --paginate "repos/$GITHUB_REPOSITORY/releases/$id/assets" \
    --jq '.[] | select(.state == "uploaded") | [(.digest | ltrimstr("sha256:")), .name] | join("  ")' \
    | LC_ALL=C sort -k2 > remote-assets.txt
diff -u expected-assets.txt remote-assets.txt
gh release edit "$TAG" --repo "$GITHUB_REPOSITORY" --draft=false
gh api "repos/$GITHUB_REPOSITORY/releases/$id" --jq '.html_url'
