#!/bin/sh
# Copies the shared engine into every skill folder (so each skill works on its own),
# then installs the skills for Claude Code:  sh install.sh [target_dir]
set -e
cd "$(dirname "$0")"
TARGET="${1:-$HOME/.claude/skills}"
for d in india-*; do cp common/india_market.py "$d/"; done
mkdir -p "$TARGET"
cp -r india-* "$TARGET/"
echo "Installed $(ls -d india-* | wc -l) skills into $TARGET"
