#!/usr/bin/env bash
# Copie les clips de la simulation (record.mjs) dans guide/public et calcule leurs durées.
#   bash docs/tiktok-demo/prepare.sh <dossier OUT de record.mjs>
set -euo pipefail
OUT="${1:?dossier des clips (OUT de record.mjs)}"
PUB="$(dirname "$0")/guide/public"
mkdir -p "$PUB"
cp "$OUT"/[1-4]-*.webm "$OUT"/*.marks.json "$PUB"/
{
  echo "{"
  first=1
  for f in "$PUB"/[1-4]-*.webm; do
    n="$(basename "$f" .webm)"
    d="$(ffprobe -v error -show_entries format=duration -of csv=p=0 "$f")"
    [ $first -eq 1 ] || echo ","
    printf '  "%s": %s' "$n" "$d"
    first=0
  done
  echo; echo "}"
} > "$PUB/clips.json"
cat "$PUB/clips.json"
