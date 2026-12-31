#!/usr/bin/env bash
# Check the messages of the commits in BASE..HEAD, and TITLE if set (a squash merge
# makes it the commit message). Same tool and version as .pre-commit-config.yaml.
set -euo pipefail

message=$(mktemp)
trap 'rm -f "$message"' EXIT

check() {
  uvx --from conventional-pre-commit==4.5.0 conventional-pre-commit "$message"
}

# A new branch or a force push leaves no usable base: check the tip only.
range="$BASE..$HEAD"
git cat-file -e "$BASE^{commit}" 2>/dev/null || range="$HEAD^!"

failed=0
commits=$(git rev-list --no-merges "$range")
for sha in $commits; do
  git log -1 --format=%B "$sha" >"$message"
  check || failed=1
done
if [[ -n "${TITLE:-}" ]]; then
  printf '%s\n' "$TITLE" >"$message"
  check || failed=1
fi
exit "$failed"
