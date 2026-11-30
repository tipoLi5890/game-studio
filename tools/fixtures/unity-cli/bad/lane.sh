#!/usr/bin/env bash
# unity test "$PROJECT" --mode EditMode --output "$OUT"
rc=0; unity test "$PROJECT" --mode EditMode \
  --output "$OUT" --timeout 600 --fake-sh-flag || rc=$?
