#!/usr/bin/env bash
# Cache Demucs's 6-stem separation model (adefossez/HTDemucs-6s, ~105 MB), which player analysis uses to keep only
# the player's instrument before transcribing (services/improv/stems.py; "Stem separation" in the site menu). Run
# once, before starting the app: the app only loads it from the cache and never downloads it.
#   bash scripts/download_demucs_model.sh
set -euo pipefail
cd "$(dirname "$0")/.."
HF_HUB_OFFLINE=0 PYTHONPATH="$PWD" python - <<'PY'
from huggingface_hub import hf_hub_download
import yaml
from services.improv.stems import MODEL, REPO
with open(hf_hub_download(REPO, f"{MODEL}.yaml")) as f:  # online for this step only
    sigs = yaml.safe_load(f)["models"]
for sig in sigs:
    hf_hub_download(REPO, f"{sig}.safetensors")
print(f"Demucs model {MODEL} cached ({REPO})")
PY
