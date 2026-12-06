#!/usr/bin/env bash
# Cache the CLAP sound model (laion/clap-htsat-unfused, ~600 MB) used by player analysis (services/improv/sound.py)
# in the Hugging Face cache. Run once, before starting the app: the app only loads it from the cache and never
# downloads it (so /complete's analysis doesn't stall on a download). Needs the packages in requirements.txt.
#   bash scripts/download_clap_model.sh
set -euo pipefail
cd "$(dirname "$0")/.."
HF_HUB_OFFLINE=0 PYTHONPATH="$PWD" python - <<'PY'
from huggingface_hub import snapshot_download
from services.improv.sound import MODEL
path = snapshot_download(MODEL)  # online for this step only, whatever .env says
print(f"CLAP model {MODEL} cached in {path}")
PY
