#!/usr/bin/env bash
# Every measured run in the experiment, in order, 2 at a time.
# Needs `temporal server start-dev` running for setup C. Takes about 2 hours.
set -euo pipefail
cd "$(dirname "$0")/.."
PY=.venv/bin/python

for setup in A B B+ C; do
  $PY -m experiments.crash_runner --setup "$setup" --per-point 5 --parallel 2
done
$PY -m experiments.crash_runner --setup B-merged --points after_droplet_api --per-point 10 --parallel 2
$PY -m scripts.cleanup
$PY -m experiments.report
