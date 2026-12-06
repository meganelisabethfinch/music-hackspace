#!/usr/bin/env bash
# Fetch the WASABI data used by player analysis into wasabi/ (git-ignored), or into $WASABI_DIR.
#   - wsim-tools:     artist embeddings, tag prompts, encoder (~130 MB)
#   - WasabiDataset:  similarity graphs: chord-profile and within-genre dissimilarity (~220 MB)
set -euo pipefail
cd "$(dirname "$0")/.."
DIR="${WASABI_DIR:-wasabi}"
mkdir -p "$DIR"

fetch() {  # repo url, folder
  if [ -d "$DIR/$2/.git" ]; then
    echo "ok: $DIR/$2 already there"
  else
    echo "cloning $1 -> $DIR/$2"
    git clone --depth 1 "$1" "$DIR/$2"
  fi
}
fetch https://github.com/gfazekas-decpbh/wsim-tools.git wsim-tools
fetch https://github.com/gfazekas-decpbh/WasabiDataset.git WasabiDataset
echo "WASABI data ready in $DIR"
echo "The CLAP model is a separate step: bash scripts/download_clap_model.sh"
