# Exploratory repair evaluation with Qwen3.8-27B (D24)

Outside the paper's scope: not preregistered, seed 2027, Phase 5 test items, raw (not audit-corrected) semantic labels. Hosted models are shown on the same items for comparison. COVER-TD is reference-informed.

## Accuracy and SCR (%)

| Benchmark | Model | Pipeline | n | Exec | E0 | Sem | SCR [lo, hi] | Inc |
|---|---|---|---|---|---|---|---|---|
| cpbench101 | qwen38 | zero_shot | 91 | 72.5 | 46.2 | 31.9 | 27.5 [26.2, 31.0] | 4.8 |
| cpbench101 | qwen38 | drago | 91 | 93.4 | 54.9 | 37.4 | 29.2 [28.0, 32.0] | 4.0 |
| cpbench101 | haiku | zero_shot | 91 | 84.6 | 56.0 | 40.7 | 24.5 [23.5, 27.5] | 3.9 |
| cpbench101 | haiku | llm_diag | 91 | 97.8 | 61.5 | 41.8 | 28.3 [26.8, 32.1] | 5.4 |
| cpbench101 | haiku | drago | 91 | 91.2 | 60.4 | 41.8 | 26.9 [25.5, 30.9] | 5.5 |
| cpbench101 | haiku | cover_td | 91 | 85.7 | 42.9 | 33.0 | 16.7 [15.4, 23.1] | 7.7 |
| cpbench101 | sonnet | zero_shot | 91 | 93.4 | 65.9 | 45.1 | 26.8 [25.0, 31.7] | 6.7 |
| cpbench101 | sonnet | llm_diag | 91 | 96.7 | 68.1 | 44.0 | 31.0 [29.0, 35.5] | 6.5 |
| cpbench101 | sonnet | drago | 91 | 100.0 | 71.4 | 48.4 | 27.9 [26.2, 32.3] | 6.2 |
| cpbench101 | sonnet | cover_td | 91 | 90.1 | 70.3 | 53.8 | 18.3 [17.2, 23.4] | 6.2 |
| cpbench101 | gpt5 | zero_shot | 91 | 87.9 | 69.2 | 47.3 | 25.9 [23.8, 31.7] | 7.9 |
| cpbench101 | gpt5 | llm_diag | 91 | 100.0 | 72.5 | 46.2 | 31.1 [28.8, 36.4] | 7.6 |
| cpbench101 | gpt5 | drago | 91 | 100.0 | 74.7 | 48.4 | 30.2 [27.9, 35.3] | 7.4 |
| cpbench101 | gpt5 | cover_td | 91 | 98.9 | 74.7 | 57.1 | 18.8 [17.6, 23.5] | 5.9 |
| dcpbench_open | qwen38 | zero_shot | 148 | 71.6 | 62.2 | 50.0 | 14.9 [14.1, 19.6] | 5.4 |
| dcpbench_open | qwen38 | drago | 148 | 91.2 | 74.3 | 56.1 | 17.8 [16.4, 24.5] | 8.2 |
| dcpbench_open | haiku | zero_shot | 148 | 79.7 | 64.9 | 51.4 | 18.3 [17.7, 20.8] | 3.1 |
| dcpbench_open | haiku | llm_diag | 148 | 93.9 | 78.4 | 59.5 | 18.5 [17.2, 24.1] | 6.9 |
| dcpbench_open | haiku | drago | 148 | 93.9 | 77.7 | 58.1 | 20.4 [19.1, 25.2] | 6.1 |
| dcpbench_open | haiku | cover_td | 148 | 83.1 | 48.6 | 35.1 | 20.0 [18.1, 27.8] | 9.7 |
| dcpbench_open | sonnet | zero_shot | 148 | 92.6 | 86.5 | 64.2 | 21.5 [20.3, 25.8] | 5.5 |
| dcpbench_open | sonnet | llm_diag | 148 | 98.6 | 91.9 | 64.2 | 23.4 [21.3, 30.1] | 8.8 |
| dcpbench_open | sonnet | drago | 148 | 97.3 | 91.2 | 65.5 | 23.0 [21.5, 28.1] | 6.7 |
| dcpbench_open | sonnet | cover_td | 148 | 96.6 | 79.1 | 60.1 | 15.2 [13.7, 23.9] | 10.3 |
| dcpbench_open | gpt5 | zero_shot | 148 | 94.6 | 91.2 | 61.5 | 26.6 [24.4, 32.6] | 8.1 |
| dcpbench_open | gpt5 | llm_diag | 148 | 100.0 | 95.3 | 64.2 | 26.4 [24.1, 32.6] | 8.5 |
| dcpbench_open | gpt5 | drago | 148 | 98.6 | 96.6 | 65.5 | 26.0 [23.8, 32.2] | 8.4 |
| dcpbench_open | gpt5 | cover_td | 148 | 97.3 | 89.2 | 71.6 | 11.7 [10.6, 19.7] | 9.1 |

## Repair transitions vs own zero-shot start (Qwen)

| Benchmark | Pipeline | n | changed | W2R true | W2R spurious | R2W | ΔE0 (pp) | Δsem (pp) | gap (pp) [95% CI] |
|---|---|---|---|---|---|---|---|---|---|
| cpbench101 | drago | 91 | 25.3 | 5 | 3 | 0 | +8.8 | +5.5 | +3.3 [+0.0, +7.7] |
| dcpbench_open | drago | 148 | 21.6 | 9 | 9 | 0 | +12.2 | +6.1 | +6.1 [+2.7, +10.1] |

## Exact McNemar vs zero-shot (Qwen; Holm over Qwen tests per metric)

| Benchmark | Pipeline | Metric | fixes/breaks | p | p_holm |
|---|---|---|---|---|---|
| cpbench101 | drago | E0 | 8/0 | 0.00781 | 0.00781 |
| cpbench101 | drago | semantic | 5/0 | 0.0625 | 0.0625 |
| dcpbench_open | drago | E0 | 18/0 | 7.63e-06 | 1.53e-05 |
| dcpbench_open | drago | semantic | 9/0 | 0.00391 | 0.00781 |

## Relation classes among Qwen answer-correct artifacts (share)

| benchmark | pipeline | equivalent | over_constrained | under_constrained | mixed | inconclusive |
|---|---|---|---|---|---|---|
| cpbench101 | drago | 0.68 | 0.10 | 0.10 | 0.06 | 0.04 |
| cpbench101 | zero_shot | 0.69 | 0.10 | 0.10 | 0.05 | 0.05 |
| dcpbench_open | drago | 0.75 | 0.04 | 0.08 | 0.02 | 0.08 |
| dcpbench_open | zero_shot | 0.80 | 0.04 | 0.07 | 0.01 | 0.05 |

## Metric aliases

| Alias | Definition |
|---|---|
| Exec | Executable rate: share of artifacts that run and yield a result. CSP: the program runs in the sandbox and defines `model` and `outputs`. FOL: Z3 parses the SMT-LIB2 script (label is not `parse_error`). |
| E0 | Answer-level accuracy (the benchmarks' own criterion), share of all items. CSP: the reference model, with its output variables fixed to the candidate's returned values, is feasible, and for optimisation the candidate attains the reference optimum f*. An UNSAT or timed-out candidate is wrong unless the reference is UNSAT too. FOL: predicted label (True / False / Uncertain) equals the gold label. |
| answer-correct | An artifact with E0 = correct. |
| E2 | Feasible-set equivalence on the outputs: π(S_cand) = π(S_ref), where π projects onto the output keys (auxiliary variables existentially quantified). Checked in two directions, FP (a point in cand \ ref) and FN (a point in ref \ cand). |
| E1 | Optimal-set equivalence (optimisation only): the projected sets of optimal solutions are equal. |
| Sem | Semantic accuracy, share of all items that are answer-correct and semantically correct. CSP: relation `equivalent` (E2, and E1 for optimisation). FOL: probe-consistent theory. Inconclusive verdicts count as not semantic. |
| SCR | Spurious Correctness Rate = P(not semantically correct / answer-correct) = n_spurious / (n_answer_correct - n_inconclusive), i.e. over decided verdicts. |
| SCR [lo, hi] | Bounds on SCR: lo counts inconclusive verdicts as equivalent (n_spurious / n_answer_correct), hi counts them as non-equivalent ((n_spurious + n_inconclusive) / n_answer_correct). |
| 95% CI | Percentile bootstrap (1000 resamples, seed 2027) clustered by instance (all seeds of an instance move together). |
| Inc | Share of inconclusive semantic verdicts among answer-correct artifacts. |
| equivalent | No FP and no FN witness (and E1 holds for optimisation). |
| over_constrained | FN only: S_cand is a strict subset of S_ref (the candidate excludes valid solutions). |
| under_constrained | FP only: S_cand is a strict superset of S_ref (the candidate admits invalid solutions). |
| mixed | Both FP and FN witnesses. |
| under_or_mixed / over_or_mixed | FP (resp. FN) witness found, other direction undecided. Counted as not semantic. |
| objective_only | E2 holds but E1 fails: same feasible set, different optimal solutions. |
| initial / final | A repair record's starting artifact (the zero-shot artifact, same model and seed) and its returned artifact. |
| changed | Share of records whose final artifact differs from the initial one. |
| W2R true | Answer wrong -> right, and the final artifact is semantically correct. |
| W2R spurious | Answer wrong -> right, but the final artifact is not semantically correct. |
| W2R spurious share | W2R spurious / (W2R true + W2R spurious). |
| R2W | Answer right -> wrong (the repair broke a correct answer). |
| R2R still spurious / spurious->true / true->spurious | Answer right before and after; semantic status unchanged-wrong / fixed / broken. |
| ΔE0 / answer gain | E0(final) - E0(initial), in percentage points (pp). |
| Δsem / semantic gain | Sem(final) - Sem(initial), in pp. |
| gap | ΔE0 - Δsem, in pp, with a paired instance-clustered bootstrap 95% CI. gap > 0: the answer metric overstates the repair's real gain (H2). |
| fixes / breaks (wins / losses) | Exact McNemar on paired item-level correctness vs zero-shot: items correct only with the pipeline / only with zero-shot. |
| p, p_holm | Exact two-sided binomial p-value on the discordant pairs; Holm-Bonferroni adjusted over the stated family (preregistered models, all models, or Qwen only). |
| USD / item, calls / item | Mean nominal API cost and number of LLM calls per item (self-hosted Qwen: 0 USD). |
| † ($^\dagger$) | Reference-informed (COVER-TD: tests sampled from the reference). |
