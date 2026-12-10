#!/usr/bin/env bash
# Phase 5 full runs (design: docs/preregistration.md). Stops at the first budget refusal (exit code 2).
set -u
PY=.venv/bin/python
run() { $PY scripts/run_pipeline.py --phase phase5 --split phase5 --models haiku sonnet --seeds 2027 "$@" \
        2>&1 | grep -v "HTTP Request" | grep -E "dry|estim|done|BUDGET|rror"; return ${PIPESTATUS[0]}; }
case "${1:-main}" in
  main)
    run --pipeline zero_shot --benchmarks cpbench101 dcpbench_open folio proverqa_hard || exit $?
    run --pipeline drago --benchmarks cpbench101 dcpbench_open folio proverqa_hard || exit $?
    run --pipeline llm_diag --benchmarks cpbench101 dcpbench_open folio proverqa_hard || exit $? ;;
  cover)
    run --pipeline cover_td --benchmarks cpbench101 dcpbench_open || exit $? ;;
esac
echo "PHASE5_${1:-main}_DONE"
