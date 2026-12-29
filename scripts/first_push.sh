#!/usr/bin/env bash
set -euo pipefail

EXPECTED_REMOTE="https://github.com/diomondd/Project-Bloom-beta.git"

if ! git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  git init -b main
fi

if git remote get-url origin >/dev/null 2>&1; then
  CURRENT_REMOTE="$(git remote get-url origin)"
  if [[ "$CURRENT_REMOTE" != "$EXPECTED_REMOTE" ]]; then
    echo "origin points to '$CURRENT_REMOTE', expected '$EXPECTED_REMOTE'. Refusing to overwrite it." >&2
    exit 1
  fi
else
  git remote add origin "$EXPECTED_REMOTE"
fi

if ! git rev-parse --verify HEAD >/dev/null 2>&1; then
  git add -A
  git commit -m "chore: initialize Project Bloom 2.6 Draft 0.8"
else
  echo "A commit already exists; refusing to create the initial commit automatically." >&2
  exit 1
fi

git push -u origin main
