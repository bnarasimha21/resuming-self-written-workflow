#!/usr/bin/env bash
# Tool-calling agent runs: the LLM picks the tools. 10 runs per setup, 2 at a time.
# Needs `temporal server start-dev` running for C-tools. Takes about 40 minutes.
set -euo pipefail
cd "$(dirname "$0")/.."
PY=.venv/bin/python

for setup in A-tools C-tools; do
  $PY -m experiments.crash_runner --setup "$setup" --points after_droplet_api,after_dns_api --per-point 5 --parallel 2
done
$PY -m scripts.cleanup
$PY -m experiments.report
