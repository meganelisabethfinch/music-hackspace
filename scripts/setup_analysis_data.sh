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

# CLAP sound model (~600 MB) into the Hugging Face cache, so the app also works with HF_HUB_OFFLINE=1
if python -c "import huggingface_hub" 2>/dev/null; then
  echo "caching CLAP model laion/clap-htsat-unfused"
  HF_HUB_OFFLINE=0 python -c "from huggingface_hub import snapshot_download as s; s('laion/clap-htsat-unfused')" >/dev/null
  echo "CLAP model cached"
else
  echo "skip CLAP cache: install requirements-analysis.txt first, then re-run this script"
fi
