#!/usr/bin/env bash
# Exploratory Qwen3.8-27B repair evaluation (decisions.md D24). Resumable; CSP first, then FOL.
set -u
PY=.venv/bin/python
run() { $PY scripts/run_pipeline.py --phase phase10_qwen --split phase5 --models qwen38 --seeds 2027 "$@" \
        2>&1 | grep -v "HTTP Request" | grep -E "dry|estim|done|BUDGET|rror|: [0-9]+/"; return ${PIPESTATUS[0]}; }
BENCH_SETS=("cpbench101 dcpbench_open")  # CSP only (user request 2026-11-09); add "folio proverqa_hard" for FOL
for B in "${BENCH_SETS[@]}"; do
  for P in zero_shot drago llm_diag cover_td; do
    run --pipeline $P --benchmarks $B || exit $?
  done
done
$PY scripts/evaluate_runs.py --pipelines zero_shot llm_diag drago cover_td --models qwen38 \
    --benchmarks ${BENCH_SETS[*]} --semantic --probes --phase phase10_qwen --workers 6 \
    2>&1 | grep -v "HTTP Request" | grep -E "evaluating|probing|rror"
echo PHASE10_QWEN_DONE
