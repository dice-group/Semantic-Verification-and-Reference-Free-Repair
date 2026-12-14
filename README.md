# Semantic-Verification-and-Reference-Free-Repair

Code and data for *Beyond the Answer: Semantic Verification and Reference-Free Repair of LLM-Generated Formal Models*.

LLM-to-solver pipelines are usually scored on the answer the solver returns. This repository measures how often an
answer-correct formalization is **not semantically equivalent** to the intended problem (Spurious Correctness Rate,
`SCR = P(not equivalent | answer-correct)`), and whether this changes the conclusions drawn about repair methods
(DRAGO, COVER, LLM self-repair).

- **CSP** (CP-Bench, DCP-Bench-Open): exact projection-based equivalence of the candidate CPMpy model against the
  reference (E2 feasible-set, E1 optimal-set), with certified / bounded / inconclusive evidence, witnesses and
  relation classes (over-, under-constrained, mixed, objective-only, …).
- **FOL** (FOLIO corrected, ProverQA-hard): SMT-LIB2 theories labelled with Z3, semantic check by theory probing,
  with a noise floor measured on gold theories.


## Status (2026-12-10)

Phases 0–8 are complete: full runs (Haiku 4.5, Sonnet 4.6, Qwen3.8, Gemma4), two-annotator audit, analysis.


## Setup

Python 3.11, managed with [uv](https://github.com/astral-sh/uv).

```bash
uv sync
cp .env.example .env        # then fill ANTHROPIC_API_KEY (and HF_TOKEN)
```

All experiment knobs (models, budget caps, solver limits, enabled benchmarks and pipelines) are in
`config/experiment.yaml`. Model strings are never hard-coded elsewhere.

### University AI Gateway experimental models

The experimental `sonnet55`, `haiku55`, `qwen38_gateway`, and `gemma4` model IDs use the university's
OpenAI-compatible AI Gateway. Set its endpoint URL and API key in `.env`; keep the key private:

```bash
AI_GATEWAY_API_BASE=<gateway OpenAI-compatible base URL>
AI_GATEWAY_API_KEY=<gateway API key>
```

The configured Sonnet 5.5 and Haiku 5.5 rates are USD 2.00 / 10.00 and USD 0.10 / 0.50 per million input/output
tokens, respectively. Qwen 3.8 and Gemma 4 are configured at the user-provided zero rates. For WARD with the
university-gateway Haiku 5.5 target, use `--models haiku55`; it uses gateway Sonnet 5.5 as adjudicator and does not
need `ANTHROPIC_API_KEY`.

## Data

Versions and checksums are recorded in `data/MANIFEST.json`. The raw benchmark repositories under `data/raw/` are
recorded as gitlinks (pinned commits, no `.gitmodules`), so after a fresh clone fetch them by hand:

```bash
git clone https://github.com/kostis-init/CP-Bench data/raw/cpbench
git -C data/raw/cpbench checkout 92ba7dc197669e102dd8afa391da8abaa192f786
git clone https://github.com/DCP-Bench/DCP-Bench-Open data/raw/dcpbench               # release v0.3.0
git -C data/raw/dcpbench checkout 3f7e121301e0ea4565e20d8ee0660e799686c194
git clone https://github.com/dslab-uniud/Fixing-FOLIO-and-MALLS data/raw/folio_fixed
git -C data/raw/folio_fixed checkout fd3e6069e3f89382d1b28223f3961f0791872f55
```

ProverQA (`data/raw/hf/opendatalab__ProverQA`, revision `e2561be`) is committed in the repository.

| Benchmark | Raw files read | Test items |
|---|---|---|
| CP-Bench (101) | `data/raw/cpbench/data/` | 91 |
| DCP-Bench-Open v0.3.0 | `data/raw/dcpbench/dataset/<problem>/` (164 problems) | 148 |
| FOLIO (corrected, Brunello et al.) | `data/raw/folio_fixed/core/dataset/datasets/folio/dataset_rawpairs.jsonl` | 177 |
| ProverQA-hard | `data/raw/hf/opendatalab__ProverQA/dev/hard.json` (fixed 200-item subsample) | 200 |

The original FOLIO (`data/raw/folio_github`) is kept for reference only and is not used for evaluation.

Problems are loaded directly from the raw files by `src/rwm/csp/loader.py` and `src/rwm/fol/loader.py`.
`data/processed/` holds only derived files:

- `refs.jsonl`: the extracted CSP reference models (output keys, sat/opt, optimum, auxiliaries), one line per
  CP-Bench and DCP-Bench-Open problem (265); produced by `scripts/extract_refs.py`.
- `ref_outputs_manual.yaml`: manual extraction patches; `ref_selfcheck.jsonl`: self-consistency check of the
  extraction (`scripts/selfcheck_refs.py`).
- `splits.json`: dev (10%) / test split of every benchmark. Only the test split is reported.

## Reproducing the results

```bash
make test       # synthetic CSP equivalence pairs, FOL label function, no-leakage check on every prompt
make results    # results/*.csv, results/summary.md (~40 min)
```

`make results` reads `runs/` and preserves rows from the existing `results/artifact_level.csv` when no matching run
row is available; fresh run data replaces an existing row with the same benchmark, instance, model, pipeline, seed,
and side. Every LLM call is cached in `runs/llm_cache.sqlite` (keyed by model, messages, parameters and seed), so
re-running the pipelines from the cache is free and deterministic. `runs/` is git-ignored.

Running the pipelines from scratch (costs API credit; every run is dry-run-estimated and stopped at the budget caps
of `config/experiment.yaml`; spend is tracked in `runs/cost_ledger.json`):

```bash
bash scripts/phase5.sh main     # zero-shot, DRAGO, LLM-diag on the four benchmarks (Haiku, Sonnet)
bash scripts/phase5.sh cover    # COVER-TD on CP-Bench and DCP-Bench-Open
python scripts/evaluate_runs.py --pipelines zero_shot llm_diag drago cover_td cover_oracle \
    --benchmarks cpbench101 dcpbench_open folio proverqa_hard --semantic --probes --phase phase5 --workers 6
make results
```

Other entry points:

| Script | Purpose |
|---|---|
| `scripts/run_pipeline.py` | one pipeline × benchmarks × models × seeds, resumable, with budget checks |
| `scripts/evaluate_runs.py` | E0, semantic levels and FOL probes for stored artifacts |
| `scripts/noise_floor.py` | probe-formalizer noise floor on gold FOLIO theories |
| `scripts/make_audit.py` (`make audit`) | samples the audit cases → `audit/sheet.html`, `audit/labels.csv` |
| `python -m rwm.audit.agreement` | Cohen's κ and audit shares → `audit/agreement.json` |
| `scripts/show_case.py` | prints one evaluated artifact |

## Repository layout

```
config/experiment.yaml   models, budget, solver limits, benchmarks, pipelines
src/rwm/
  llm/        litellm / OpenAI client, sqlite cache, cost tracking
  sandbox/    subprocess execution of generated code (timeout, memory limit, no network)
  csp/        loaders, reference extraction, E0 answer check, E2/E1 equivalence, relation classes
  fol/        loaders, SMT-LIB2 / Z3 label function, theory probes, gold-FOL parser
  pipelines/  zero_shot, llm_diag, drago (+ drago_rules, 3-round variant), cover_td (+ IR, oracle mode), prompts
  ward/       WARD / WARD-S: witness-adjudicated repair and selection (Phase 9, exploratory)
  analysis/   SCR, transitions, rankings, statistics, detection metrics
  audit/      case sampling, HTML sheet export, agreement
scripts/      CLI entry points (one per phase)
tests/        pytest suites
data/         raw benchmarks, processed references and splits, MANIFEST.json
runs/         artifacts, evaluations, LLM cache, cost ledger (git-ignored)
results/      aggregated CSVs and summary.md
audit/        audit sheet, labels of both annotators, agreement
```

## Metric aliases

Definitions of every alias printed in `results/summary.md`.
Source of truth: `src/rwm/analysis/glossary.py` (print it with `python -m rwm.analysis.glossary`).



## Pipelines

| Pipeline | Description |
|---|---|
| `zero_shot` | one generation call (CP-Bench prompt + output contract for CSP; DRAGO-style SMT-LIB2 prompt for FOL) |
| `llm_diag` | DRAGO's LLM-diagnostic baseline: self-review + one rewrite, every rewrite accepted |
| `drago` | re-implementation of DRAGO: deterministic diagnosis, evidence-gated acceptance, one round |
| `cover_td` | re-implementation of COVER, test-driven mode; tests sampled from the reference (reference-informed), CSP only |
| `cover_oracle` | COVER with an E2 oracle verifier; harness sanity check only |
| `drago3` | DRAGO with three rounds (analysis variant) |
| `ward_target`, `ward_select` | WARD (Phase 9, exploratory): witness-adjudicated repair of the zero-shot program, and selection over the pool |

## Running the repair pipelines

Every repair pipeline starts from the **zero-shot artifact of the same model and seed**. If it is missing,
the pipeline generates it first, and that generation call is cached. The stored record keeps both the
`initial_artifact` and the final `artifact`, so each repair can be scored against its own starting point.

**1. Pick models and check the budget.** Models are referenced by their `id` in `config/experiment.yaml`
(`haiku`, `sonnet`, `gpt5`, `qwen38`). Before spending anything, estimate the cost:

```bash
python scripts/run_pipeline.py --phase myrun --pipeline drago --benchmarks cpbench101 \
    --models haiku --split phase5 --estimate-only
```

Each run first does a dry run on 3 instances and extrapolates the cost. It refuses to start above
`max_usd_per_phase`. Spend is added to `runs/cost_ledger.json` under the `--phase` label.

**2. Generate the zero-shot starting point, then the repairs.** All runs are resumable: records already in
`runs/artifacts/<pipeline>/<benchmark>/<model>__<seed>.jsonl` are skipped.

```bash
B="cpbench101 dcpbench_open folio proverqa_hard"
python scripts/run_pipeline.py --phase myrun --split phase5 --models haiku sonnet --seeds 2027 --pipeline zero_shot --benchmarks $B
python scripts/run_pipeline.py --phase myrun --split phase5 --models haiku sonnet --seeds 2027 --pipeline drago     --benchmarks $B
python scripts/run_pipeline.py --phase myrun --split phase5 --models haiku sonnet --seeds 2027 --pipeline llm_diag  --benchmarks $B
python scripts/run_pipeline.py --phase myrun --split phase5 --models haiku sonnet --seeds 2027 --pipeline drago3    --benchmarks $B
# CSP only; reference-informed (test cases sampled from the reference): label it as such in any comparison
python scripts/run_pipeline.py --phase myrun --split phase5 --models haiku sonnet --seeds 2027 --pipeline cover_td  --benchmarks cpbench101 dcpbench_open
python scripts/run_pipeline.py --phase myrun --split test   --models haiku        --seeds 2027 --pipeline cover_oracle --benchmarks cpbench101
```

Pipelines that do not support a benchmark skip it (COVER is CSP only). `--split` can be `dev`, `test`, `phase5`
(test, with the fixed 200-item ProverQA subsample) or `all`. `--limit N` keeps the first N items, which is
useful for smoke tests.

**3. Score final and initial artifacts.** The evaluator scores both sides of every record:

- CSP: E0 always, plus E2/E1 equivalence with `--semantic`. This step uses the solver only.
- FOL: E0 always, plus theory probing with `--probes`. Probing calls the Sonnet probe formalizer, which costs
  credit.

```bash
python scripts/evaluate_runs.py --pipelines zero_shot drago llm_diag drago3 cover_td cover_oracle \
    --benchmarks $B --semantic --probes --phase myrun --workers 6
```

**4. Analyse.** `make results` computes repair transitions in `results/transitions.csv`:

- wrong-to-right (W2R) transitions, split into true and spurious;
- right-to-wrong (R2W) transitions;
- answer gain vs semantic gain, with bootstrap CIs.

It also writes the McNemar tests vs zero-shot (`results/significance.csv`) and the ranking stability
(`results/ranking.csv`). To inspect a single repair:

```bash
python scripts/show_case.py drago cpbench101 haiku 2027 <instance_id>   # one artifact with its verdicts
```

### WARD and WARD-S (Phase 9, exploratory)

WARD never sees the reference. It builds a pool of candidate programs and extracts witnesses from their
disagreements. An LLM adjudicator (Sonnet by default; gateway Sonnet 5.5 for Qwen WARD, prompt P2, 3 votes)
judges each witness. WARD then repairs or selects a program. 

The pools reuse cached zero-shot, DRAGO and LLM-diag artifacts, so run step 2 first.

```bash
python scripts/run_ward.py --items dev --limit 3 --models haiku --dry                         # cost probe
python scripts/run_ward.py --items dev --limit 3 --models qwen38 --dry                        # Qwen target, gateway Sonnet 5.5 adjudicator
python scripts/run_ward.py --items pilot --models haiku sonnet                                # WARD (pool: zero-shot)
python scripts/run_ward.py --items pilot --models haiku sonnet --tag _norepair \
    --ablation '{"no_repair": true}'                                                           # selection only
python scripts/run_ward.py --items pilot --models haiku sonnet --pool same  --tag _same \
    --ablation '{"no_repair": true}'                                                           # WARD-S, same-model pool
python scripts/run_ward.py --items pilot --models haiku sonnet --pool cross --tag _cross \
    --ablation '{"no_repair": true}'                                                           # WARD-S, cross-model pool
python scripts/evaluate_runs.py --pipelines ward_target ward_select ward_select_norepair ward_select_same \
    ward_select_cross --benchmarks cpbench101 dcpbench_open --semantic --workers 6
python scripts/ward_compare.py --items pilot        # adds model rows in results/phase9a/ward_compare.csv
```

The pools are:

- `zs`: zero-shot of the target model, a fresh zero-shot sample (seed 2028) and the other model's zero-shot.
- `same`: DRAGO, LLM-diag and a fresh zero-shot, all from the target model.
- `cross`: DRAGO and a fresh zero-shot from the target model, plus DRAGO from the other model.

Full logs (witnesses, verdicts, patches, acceptance decisions) are written to `runs/ward/`.

## Supplementary Material

We report all additional results (` transition count`, `ranking`, `audit and benchmark defects`, `cost`) with the corresponding tables in `supplementary_material.pdf` file.


## Citation / References

If you use this work, please cite the Semantic Verification and Reference-free Repair project or related papers.

