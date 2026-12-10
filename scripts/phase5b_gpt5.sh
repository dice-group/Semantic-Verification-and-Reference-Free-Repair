#!/usr/bin/env bash
# GPT-5 extension of the Phase 5 runs (decisions.md D17). Stops at the first budget refusal (exit code 2).
set -u
PY=.venv/bin/python
run() { $PY scripts/run_pipeline.py --phase phase5b --split phase5 --models gpt5 --seeds 2027 "$@" \
        2>&1 | grep -v "HTTP Request" | grep -E "dry|estim|done|BUDGET|rror|batch"; return ${PIPESTATUS[0]}; }
case "${1:-main}" in
  main)
    run --pipeline zero_shot --benchmarks cpbench101 dcpbench_open folio proverqa_hard || exit $?
    run --pipeline drago --benchmarks cpbench101 dcpbench_open folio proverqa_hard || exit $?
    run --pipeline cover_td --benchmarks cpbench101 dcpbench_open || exit $?
    # same cells as Sonnet: no llm_diag on ProverQA (D15)
    run --pipeline llm_diag --benchmarks cpbench101 dcpbench_open folio || exit $? ;;
esac
echo "PHASE5B_${1:-main}_DONE"
