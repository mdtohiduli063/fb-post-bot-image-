#!/usr/bin/env bash
# One-click setup + start for the Bangla Quiz / Dhansa Facebook bot.
# - Installs ffmpeg if missing (Replit/Nix, Debian/Ubuntu, macOS Homebrew)
# - Installs Python dependencies
# - Launches the bot (continuous loop by default; pass --once for a single post)

set -euo pipefail

cd "$(dirname "$0")"

green() { printf '\033[1;32m%s\033[0m\n' "$*"; }
yellow() { printf '\033[1;33m%s\033[0m\n' "$*"; }
red() { printf '\033[1;31m%s\033[0m\n' "$*"; }

green "==> 1/3  Checking ffmpeg"
if ! command -v ffmpeg >/dev/null 2>&1; then
    yellow "ffmpeg not found. Trying to install..."
    if command -v nix-env >/dev/null 2>&1; then
        nix-env -iA nixpkgs.ffmpeg || true
    elif command -v apt-get >/dev/null 2>&1; then
        sudo apt-get update -y && sudo apt-get install -y ffmpeg
    elif command -v brew >/dev/null 2>&1; then
        brew install ffmpeg
    elif command -v dnf >/dev/null 2>&1; then
        sudo dnf install -y ffmpeg
    elif command -v pacman >/dev/null 2>&1; then
        sudo pacman -S --noconfirm ffmpeg
    else
        red "No supported package manager found. Please install ffmpeg manually."
        exit 1
    fi
fi
ffmpeg -version | head -n 1

green "==> 2/3  Installing Python dependencies"
PY="${PYTHON:-python3}"
if ! command -v "$PY" >/dev/null 2>&1; then
    PY=python
fi

pip_install() {
    # Try a few install strategies to handle PEP 668 (externally-managed)
    # environments such as Replit's Nix-provided Python.
    "$PY" -m pip install --quiet "$@" 2>/dev/null \
        || "$PY" -m pip install --quiet --user "$@" 2>/dev/null \
        || "$PY" -m pip install --quiet --break-system-packages "$@"
}

# Fast path: if all deps already import successfully, skip pip entirely.
if "$PY" - <<'PYEOF' 2>/dev/null
import importlib, sys
for m in ("requests","PIL","schedule","dotenv","google.generativeai","tenacity","uharfbuzz","freetype"):
    importlib.import_module(m)
PYEOF
then
    yellow "Python dependencies already satisfied."
else
    pip_install -r requirements.txt
fi

green "==> 3/3  Starting bot"
if [ ! -f .env ] && [ -z "${GEMINI_API_KEY:-}" ]; then
    yellow "Tip: set GEMINI_API_KEY (and FB_PAGE_ID / FB_ACCESS_TOKEN if not in config.json)"
    yellow "     either as env vars or in a .env file in this directory."
fi
exec "$PY" main.py "$@"
