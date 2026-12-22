#!/usr/bin/env bash
# Link the lab skills for Claude Code (default) or Codex (--codex).
# They stay links into this folder, so a `git pull` here updates them.
# A lab made with `lab.py init` pins its own copy of the kit; `lab.py upgrade` refreshes it.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
case "${1:---claude}" in
  --claude) dest="${CLAUDE_SKILLS_DIR:-$HOME/.claude/skills}" ;;
  --codex) dest="${CODEX_SKILLS_DIR:-${CODEX_HOME:-$HOME/.codex}/skills}" ;;
  *) echo "usage: ./install.sh [--claude|--codex]" >&2; exit 2 ;;
esac
mkdir -p "$dest"
for s in lab lab-director lab-decider lab-runner lab-critic lab-scout lab-steward lab-writer; do
  if [ -e "$dest/$s" ] && [ ! -L "$dest/$s" ]; then
    echo "skipped $s: $dest/$s exists and is not a link; move it away and run this again"
    continue
  fi
  ln -sfn "$here/skills/$s" "$dest/$s"
  echo "linked $dest/$s"
done
# v1's skills, if an older install linked them here
for old in lab-experiment lab-tracker; do
  if [ -L "$dest/$old" ] && [ ! -e "$dest/$old" ]; then
    rm "$dest/$old"
    echo "removed the broken v1 link $dest/$old (v1 is tag v1.0.0; \`lab.py migrate\` moves a v1 lab to v2)"
  fi
done
command -v python3 >/dev/null || echo "note: the lab needs python3 (3.9 or newer)"
if [ "${1:---claude}" = "--claude" ]; then
  command -v claude >/dev/null || echo "note: without the claude CLI, \`lab.py spawn\` can't start agents"
fi
command -v node >/dev/null || echo "note: without node, the dashboard's page test is skipped"
