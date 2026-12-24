#!/usr/bin/env bash
# One update on your own computer (Linux or Mac), without GitHub Actions.
# Makes ./radar-site/index.html. Starts from the published state if it can be reached.
# Needs python3 with numpy, about 4 GB of disk and 6 GB of memory. Sets up no timer.
set -euo pipefail
cd "$(dirname "$0")/../.."
OUT="${1:-radar-site}"; BASE="${RADAR_BASE:-https://andyqian017-spec.github.io/pin-radar}"
mkdir -p "$OUT"
for f in latest.json health.json runs.json judge.json vectors.json daily.json; do
  [ -s "$OUT/$f" ] || curl -fsSL --max-time 60 -o "$OUT/$f" "$BASE/$f" || rm -f "$OUT/$f"
done
python3 packages/radar/collect.py --out "$OUT"
if bash packages/radar/model.sh; then
  python3 packages/radar/judge.py --data "$OUT" --budget "${BUDGET:-300}"
  pkill -f 'llama-server.*--port 808[01]' || true
else
  echo "No model: ranking by rules alone."
fi
python3 packages/radar/rank.py --data "$OUT" --out "$OUT/index.html" --top 15
cp packages/radar/static/* "$OUT/"
echo "Open $OUT/index.html"
