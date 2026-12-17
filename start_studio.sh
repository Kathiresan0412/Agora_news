#!/usr/bin/env bash
# ========================================================
# AI Tamil News Reels Studio Launcher
# ========================================================

set -e
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

VENV_PYTHON="$SCRIPT_DIR/.venv/bin/python"

if [ ! -f "$VENV_PYTHON" ]; then
    echo "Creating virtual environment..."
    python3 -m venv "$SCRIPT_DIR/.venv"
    "$VENV_PYTHON" -m pip install --upgrade pip
    "$VENV_PYTHON" -m pip install -r "$SCRIPT_DIR/requirements.txt"
fi

APP_PORT="${PORT:-5001}"
if [ -f "$SCRIPT_DIR/.env" ]; then
    ENV_PORT=$(grep -E '^PORT=' "$SCRIPT_DIR/.env" | tail -n 1 | cut -d'=' -f2 | tr -d '[:space:]"'\''')
    if [ -n "$ENV_PORT" ]; then
        APP_PORT="$ENV_PORT"
    fi
fi

# Stop any previous Studio process already holding the port so start.command always launches cleanly
EXISTING_PIDS=$(lsof -tiTCP:"$APP_PORT" -sTCP:LISTEN 2>/dev/null || true)
if [ -n "$EXISTING_PIDS" ]; then
    echo "🔄 Stopping existing Studio server on port $APP_PORT (PID: $EXISTING_PIDS)..."
    kill -TERM $EXISTING_PIDS 2>/dev/null || true
    for _ in 1 2 3 4 5; do
        if ! lsof -tiTCP:"$APP_PORT" -sTCP:LISTEN >/dev/null 2>&1; then
            break
        fi
        sleep 1
    done
    REMAINING_PIDS=$(lsof -tiTCP:"$APP_PORT" -sTCP:LISTEN 2>/dev/null || true)
    if [ -n "$REMAINING_PIDS" ]; then
        kill -KILL $REMAINING_PIDS 2>/dev/null || true
        sleep 1
    fi
fi

echo "=========================================================="
echo "🎬 Starting AI Tamil News Reels Studio"
echo "💻 Studio URL: http://localhost:$APP_PORT"
echo "🎙️ Voice:      Tamil Male Anchor (Anbu)"
echo "📱 Output:     1080x1920 (9:16 Vertical Facebook Reels)"
echo "=========================================================="

exec "$VENV_PYTHON" app.py
