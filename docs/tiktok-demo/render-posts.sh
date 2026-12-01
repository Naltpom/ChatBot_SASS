#!/usr/bin/env bash
# Rend les 3 vidéos d'exemple (10 s, 1080x1920) et leur ajoute un fond sonore synthétique (aucune musique protégée).
#   bash docs/tiktok-demo/render-posts.sh   [BROWSER=/chemin/chrome-headless-shell]
set -euo pipefail
cd "$(dirname "$0")/guide"
OUT=../out
mkdir -p "$OUT"
BR=${BROWSER:+--browser-executable=$BROWSER}
i=0
for id in Post1-DirectPost Post2-Retake Post3-Draft; do
  i=$((i + 1))
  npx remotion render src/index.ts "$id" "$OUT/$id-silent.mp4" $BR --log=error
  f=$((220 + i * 55))
  ffmpeg -y -loglevel error -i "$OUT/$id-silent.mp4" \
    -f lavfi -i "sine=frequency=$f:duration=10" -f lavfi -i "sine=frequency=$((f * 3 / 2)):duration=10" \
    -filter_complex "[1][2]amix=inputs=2,volume=0.12,afade=t=in:d=1,afade=t=out:st=9:d=1[a]" \
    -map 0:v -map "[a]" -c:v copy -c:a aac -b:a 128k -shortest "$OUT/$id.mp4"
  rm "$OUT/$id-silent.mp4"
done
ls -la "$OUT"/Post*.mp4
