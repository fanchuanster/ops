#!/usr/bin/env bash
set -euo pipefail

stage=$1
out=${GITHUB_OUTPUT:-/dev/null}

hold() {
  gh pr edit "$PR" --repo "$REPO" --add-label needs-human
  gh pr comment "$PR" --repo "$REPO" --body "@fanchuanster needs your decision: $1 Remove the needs-human label to release the hold."
}

git fetch -q origin "$REF"
head=$(git rev-parse "origin/$REF")

if gh pr view "$PR" --repo "$REPO" --json labels -q '.labels[].name' | grep -qx needs-human; then
  echo "clean=false" >> "$out"
  exit 0
fi

if [ "$head" != "$SHA" ]; then
  echo "clean=false" >> "$out"
  if [ "$ROUND" -lt "$MAX_ROUNDS" ]; then
    gh workflow run pr-pipeline.yml --repo "$REPO" --ref "$REF" -f pr="$PR" -f round=$((ROUND + 1)) \
      || hold "fixes were pushed but the next round could not be started (run $GITHUB_RUN_ID); re-run the PR pipeline."
  else
    hold "the PR still needed fixes after $MAX_ROUNDS rounds of review, tests and fixes (run $GITHUB_RUN_ID)."
  fi
  exit 0
fi

if [ "$stage" = review ]; then
  echo "clean=true" >> "$out"
  exit 0
fi

hold "checks failed in run $GITHUB_RUN_ID and no fix was pushed."
