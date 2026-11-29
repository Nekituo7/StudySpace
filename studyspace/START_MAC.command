#!/bin/bash
set -e
cd "$(dirname "$0")"
if ! .venv-local/bin/python -c 'import sys; assert sys.version_info >= (3,11)' 2>/dev/null; then
  python3 -m venv .venv-local
fi
if ! .venv-local/bin/python -c 'import flask, waitress' 2>/dev/null; then
  .venv-local/bin/python -m pip install -r requirements.txt
fi
open http://127.0.0.1:8000
.venv-local/bin/python app.py
