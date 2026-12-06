#!/usr/bin/env bash
# Cache MuScriptor's small transcription model (MuScriptor/muscriptor-small, ~400 MB), which player analysis uses to
# pick the lead instrument's notes out of the take (services/improv/lead.py). Run once, before starting the app: the
# app only loads it from the cache and never downloads it. Without it, the analysis falls back to Basic Pitch.
#
# The weights are gated (CC BY-NC 4.0, non-commercial): first accept the license at
# https://huggingface.co/MuScriptor/muscriptor-small, then log in (hf auth login) or set HF_TOKEN.
#   bash scripts/download_muscriptor_model.sh
set -euo pipefail
cd "$(dirname "$0")/.."
HF_HUB_OFFLINE=0 PYTHONPATH="$PWD" python - <<'PY'
from huggingface_hub import snapshot_download
from services.improv.lead import REPO
path = snapshot_download(REPO, allow_patterns=["model.safetensors", "config.json"])  # online for this step only
print(f"MuScriptor model {REPO} cached in {path}")
PY
