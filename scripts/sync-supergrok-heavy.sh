#!/usr/bin/env bash
set -euo pipefail

SOURCE_REPO="https://github.com/Sovereignty-One/SuperGrok-Heavy-4-2-Skeleton.git"
SOURCE_REMOTE="supergrok-heavy"
SOURCE_BRANCH="main"
TARGET_PREFIX="vendor/supergrok-heavy-4-2-skeleton"

if git rev-parse --is-inside-work-tree; then
  :
else
  git_status=$?
  printf 'status=FAIL_RECOVERABLE\n' >&2
  printf '%s\n' 'reason=Run this script from inside the Sovereignty-AI-Studio Git worktree.' >&2
  printf '%s\n' 'next=Change to the intended repository root and rerun; no subtree changes were made.' >&2
  exit "$git_status"
fi

if git remote | grep -Fxq "${SOURCE_REMOTE}"; then
  printf 'Using existing remote %s: ' "${SOURCE_REMOTE}"
  git remote get-url "${SOURCE_REMOTE}"
else
  git remote add "${SOURCE_REMOTE}" "${SOURCE_REPO}"
  printf 'Added remote %s: %s\n' "${SOURCE_REMOTE}" "${SOURCE_REPO}"
fi

git fetch "${SOURCE_REMOTE}" "${SOURCE_BRANCH}"

if git log --oneline -- "${TARGET_PREFIX}" | grep -q .; then
  echo "Updating ${TARGET_PREFIX} from ${SOURCE_REMOTE}/${SOURCE_BRANCH} using git subtree pull"
  git subtree pull --prefix="${TARGET_PREFIX}" "${SOURCE_REMOTE}" "${SOURCE_BRANCH}" --squash
else
  echo "Adding ${TARGET_PREFIX} from ${SOURCE_REMOTE}/${SOURCE_BRANCH} using git subtree add"
  git subtree add --prefix="${TARGET_PREFIX}" "${SOURCE_REMOTE}" "${SOURCE_BRANCH}" --squash
fi

echo "SuperGrok Heavy sync complete. Review changes, run checks, then open a pull request."
