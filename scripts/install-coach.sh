#!/bin/zsh
# install-coach.sh — build the live call coach (optional) and put meetscribe-coach on your PATH.
set -euo pipefail
ROOT="${0:a:h:h}"
DEST="${MEETSCRIBE_BIN_DIR:-$HOME/.local/bin}"

command -v claude  >/dev/null 2>&1 || echo "NOTE: the coach needs the claude CLI, signed in."
command -v python3 >/dev/null 2>&1 || { echo "python3 is required"; exit 1; }

echo "==> Building the on-device transcriber (a few minutes the first time)"
(cd "$ROOT/coach/ears" && swift build -c release)

mkdir -p "$DEST"
ln -sfn "$ROOT/coach/menubar.sh" "$DEST/meetscribe-coach"
echo "Installed: $DEST/meetscribe-coach"
echo "The SwiftBar plugin shows the coach's menu items once this link exists"
echo "(re-run scripts/install-launchers.sh if you installed the plugin earlier)."
