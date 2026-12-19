#!/usr/bin/env bash
# Start OxyLedger with the Python environment stored in this project folder.
set -euo pipefail
cd "$(dirname "$0")"
exec .venv/bin/python src/main.py
