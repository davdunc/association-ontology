#!/usr/bin/env bash
# Monthly web update: export the public graph (vocab.ACCOUNTABLE_RULE) into davidduncan.org and build.
# Run by the systemd user timer assoc-ontology-web.timer (first Sunday of the month, 17:00 CT).
# Uploads only when the operator has enabled it (touch "$FLAG"); otherwise it builds locally.
# Follow-up (FAL-55): publish through the site's GitLab CI deploy, not make s3_upload.
set -euo pipefail
ONT="$(cd "$(dirname "$0")/.." && pwd)"
SITE="${ASSOC_SITE_DIR:-$ONT/../davidduncan.org}"
FLAG="${XDG_CONFIG_HOME:-$HOME/.config}/assoc-ontology/publish-enabled"
"$ONT/.venv/bin/assoc-ontology" --root "$ONT/data" export-web "$SITE/content/extra/associations/graph.json"
if [[ -f "$FLAG" ]]; then
  make -C "$SITE" s3_upload   # s3_upload depends on publish: one production build
  echo "published to s3://davidduncan.org/"
else
  make -C "$SITE" html
  echo "built only: publishing not enabled (touch $FLAG)"
fi
