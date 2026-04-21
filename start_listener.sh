#!/usr/bin/env bash
# Start the Claude Code Listener chat webhook server.
# Mirrors the start_listener() block in DOE-Internal/start.sh so the Control
# Centre can start/stop it via the standard per-agent flow.
set -e

DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$DIR"

# Prefer the shared platform venv if it exists, else a local venv.
if [ -n "$DOE_SHARED_VENV" ] && [ -d "$DOE_SHARED_VENV" ]; then
    source "$DOE_SHARED_VENV/bin/activate"
elif [ -d "../venv" ]; then
    source "../venv/bin/activate"
elif [ -d "venv" ]; then
    source "venv/bin/activate"
fi

# Load .env so LLM_BACKEND, CHAT_API_KEY, etc. are visible to the process.
if [ -f .env ]; then
    set -a; source .env; set +a
fi

mkdir -p .tmp
LOG_FILE="$DIR/.tmp/listener.log"

export PORT="${PORT:-8001}"
export CLAUDE_WORKSPACE="${CLAUDE_WORKSPACE:-$DIR/../workspace}"

cd execution
exec python chat_webhook.py
