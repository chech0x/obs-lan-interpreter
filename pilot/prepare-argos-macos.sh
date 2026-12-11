#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
# Add Argos after installation. Base/Piper are reused if already prepared.
exec bash ./Preparar.command --base-only --with-argos "$@"
