#!/bin/zsh
set -eu
cd "$(dirname "$0")"
export PATH="/opt/homebrew/bin:/usr/local/bin:/Applications/Ollama.app/Contents/Resources:$HOME/.local/bin:$PATH"
if ! command -v uv >/dev/null; then
  for binary in /Library/Frameworks/Python.framework/Versions/*/bin/uv(N); do
    export PATH="${binary:h}:$PATH"
  done
fi
uv sync --locked
exec .venv/bin/python run.py "$@"
