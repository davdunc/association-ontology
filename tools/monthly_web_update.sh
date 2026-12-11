#!/usr/bin/env bash
# Monthly web update: export the reviewed graph (active, tier A/B only) to davidduncan.org and rebuild.
# Runs from the systemd user timer assoc-ontology-web.timer (first Sunday of the month, 17:00 CT).
# Publishing to S3 happens only when the operator has enabled it:
#   touch ~/.config/assoc-ontology/publish-enabled
set -euo pipefail
ONT="$HOME/Projects/association-ontology"
SITE="$HOME/Projects/davidduncan.org"
cd "$ONT"
.venv/bin/python -m assoc_ontology.cli export-web "$SITE/content/extra/associations/graph.json"
cd "$SITE"
make html
if [[ -f "$HOME/.config/assoc-ontology/publish-enabled" ]]; then
  make s3_upload
  echo "published to s3://davidduncan.org/"
else
  echo "built only: publishing not enabled (touch ~/.config/assoc-ontology/publish-enabled)"
fi
