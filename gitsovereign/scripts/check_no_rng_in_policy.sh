#!/usr/bin/env bash
# Detect non-cryptographic RNG in policy/evidence paths with visible recovery.
set -Eeuo pipefail

DIRS=(backend/policy backend/evidence)
existing=()
for dir in "${DIRS[@]}"; do
  if [[ -d "$dir" ]]; then existing+=("$dir"); fi
done

if (( ${#existing[@]} == 0 )); then
  printf '%s\n' 'status=NOT_RUN'
  printf '%s\n' 'reason=Neither backend/policy nor backend/evidence exists in this checkout.'
  printf '%s\n' 'next=Restore the expected policy/evidence directories or update the check scope explicitly.'
  exit 3
fi

if matches="$(grep -rnE 'Math\.random|^[[:space:]]*(import random|from random import)' "${existing[@]}")"; then
  printf '%s\n' "$matches" >&2
  printf '%s\n' 'status=DENY_WITH_RECOVERY' >&2
  printf '%s\n' 'reason=Non-cryptographic randomness was found in a policy/evidence path.' >&2
  printf '%s\n' 'next=Replace the listed use with the approved cryptographic source and rerun the check.' >&2
  exit 4
else
  grep_status=$?
  if [[ "$grep_status" -eq 1 ]]; then
    printf '%s\n' 'status=PASS'
    printf '%s\n' 'result=No non-cryptographic RNG in policy/evidence paths.'
  else
    printf 'status=FAIL_RECOVERABLE\n' >&2
    printf 'reason=grep exited %s while scanning policy/evidence paths.\n' "$grep_status" >&2
    printf '%s\n' 'next=Inspect the visible filesystem or permission error and rerun.' >&2
    exit "$grep_status"
  fi
fi
