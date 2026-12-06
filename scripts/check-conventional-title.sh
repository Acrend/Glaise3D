#!/bin/sh
# Checks that a pull-request title follows the Conventional Commits convention
# used by this repository. Pull requests are squash-merged, so the title becomes
# the commit on `main` and a line of the notes of the next release.
#
#   scripts/check-conventional-title.sh "feat(ui): add the model viewer"
#   PR_TITLE="fix: keep the queue order after a restart" scripts/check-conventional-title.sh
#
# Convention: https://www.conventionalcommits.org/en/v1.0.0/
# Project rules: docs/src/content/docs/contributing/workflow.md
set -eu

TYPES="feat|fix|perf|refactor|docs|test|build|ci|chore|revert"
MAX_LENGTH=100

title="${1:-${PR_TITLE:-}}"

fail() {
  printf 'Invalid title: %s\n\n' "$title" >&2
  printf 'Problem: %s\n\n' "$1" >&2
  cat >&2 <<HELP
Expected:  <type>(<optional scope>)<optional !>: <subject>
Types:     $(printf '%s' "$TYPES" | tr '|' ' ')
Scope:     lowercase letters, digits and dashes, for example (ui) or (worker-sdk)
Breaking:  add ! before the colon, for example  feat(protocol)!: rename job states
Examples:  feat(server): keep the queue order after a restart
           fix(ui): keep the selected export after a refresh
           docs: explain the hardware tiers
HELP
  exit 1
}

if [ -z "$title" ]; then
  echo "usage: $0 \"<pull request title>\"   (or set PR_TITLE)" >&2
  exit 2
fi

if ! printf '%s\n' "$title" | grep -Eq "^(${TYPES})(\([a-z0-9][a-z0-9-]*\))?!?: [^[:space:]].*$"; then
  fail "it does not match <type>(<scope>): <subject>"
fi

if [ "${#title}" -gt "$MAX_LENGTH" ]; then
  fail "it is ${#title} characters long, the limit is ${MAX_LENGTH}"
fi

case "$title" in
  *.) fail "the subject must not end with a period" ;;
esac

printf 'OK: %s\n' "$title"
