#!/usr/bin/env sh
# Launch SelectionDesk from source (requires: pip install -r requirements.txt)
cd "$(dirname "$0")" || exit 1
exec python3 selection_desk.py "$@"
