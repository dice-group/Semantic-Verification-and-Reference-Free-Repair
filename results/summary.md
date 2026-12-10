# Results summary (audited)

SCR numbers below are RAW unless marked audit-corrected (see the Audit section). Files: results/main_table.csv, prop1_table.csv, transitions.csv, ranking.csv, significance.csv, multi_instance.csv, cost_table.csv.

## Metric aliases

| Alias | Definition |
|---|---|
| Exec | Executable rate: share of artifacts that run and yield a result. CSP: the program runs in the sandbox and defines `model` and `outputs`. FOL: Z3 parses the SMT-LIB2 script (label is not `parse_error`). |
| E0 | Answer-level accuracy (the benchmarks' own criterion), share of all items. CSP: the reference model, with its output variables fixed to the candidate's returned values, is feasible, and for optimisation the candidate attains the reference optimum f*. An UNSAT or timed-out candidate is wrong unless the reference is UNSAT too. FOL: predicted label (True / False / Uncertain) equals the gold label. |
| answer-correct | An artifact with E0 = correct. |
| E2 | Feasible-set equivalence on the outputs: π(S_cand) = π(S_ref), where π projects onto the output keys (auxiliary variables existentially quantified). Checked in two directions, FP (a point in cand \ ref) and FN (a point in ref \ cand). |
| E1 | Optimal-set equivalence (optimisation only): the projected sets of optimal solutions are equal. |
| E3 | Objective-order agreement (optional): no pair of reference-feasible points ordered differently by the two objectives. Always `bounded`. |
| Sem | Semantic accuracy, share of all items that are answer-correct and semantically correct. CSP: relation `equivalent` (E2, and E1 for optimisation). FOL: probe-consistent theory. Inconclusive verdicts count as not semantic. |
| SCR | Spurious Correctness Rate = P(not semantically correct / answer-correct) = n_spurious / (n_answer_correct - n_inconclusive), i.e. over decided verdicts. |
| SCR [lo, hi] | Bounds on SCR: lo counts inconclusive verdicts as equivalent (n_spurious / n_answer_correct), hi counts them as non-equivalent ((n_spurious + n_inconclusive) / n_answer_correct). |
| 95% CI | Percentile bootstrap (1000 resamples, seed 2027) clustered by instance (all seeds of an instance move together). |
| SCR_nc | FOL noise-corrected SCR = max(0, (SCR - α) / (1 - α)), α = item-level false-alarm rate of the probe formalizer on gold FOLIO theories (`results/noise_floor_summary.json`). |
| SCR_aud | Audit-corrected SCR = SCR x share of `candidate_error` among the audited spurious cases of the benchmark (Phase 6, D20). |
| Inc | Share of inconclusive semantic verdicts among answer-correct artifacts. |
| evidence | `certified` (complete enumeration / direct UNSAT proof, or a checkable non-equivalence witness), `bounded` (enumeration hit the solution or time limit; all FOL probe verdicts), `inconclusive` (solver timeout, no verdict). |
| equivalent | No FP and no FN witness (and E1 holds for optimisation). |
| over_constrained | FN only: S_cand is a strict subset of S_ref (the candidate excludes valid solutions). |
| under_constrained | FP only: S_cand is a strict superset of S_ref (the candidate admits invalid solutions). |
| mixed | Both FP and FN witnesses. |
| under_or_mixed / over_or_mixed | FP (resp. FN) witness found, other direction undecided. Counted as not semantic. |
| objective_only | E2 holds but E1 fails: same feasible set, different optimal solutions. |
| empty_candidate | The candidate model is UNSAT while the reference is not. |
| probe_consistent / probe_inconsistent | FOL: every conclusive probe (sibling conclusion or intermediate fact with a known gold label, formalized into the artifact's signature) gets its gold label / at least one does not. |
| domain_only / ordering_only | CSP sensitivity flags. domain_only: the two models become E2-equivalent once both are restricted to the intersection of their declared output bounds (the difference is only a bound, often absent from the statement). ordering_only: every constraint violated by the witness is a symmetry-breaking ordering. |
| Prop. 1 | Proposition 1: under the answer criterion, every non-empty over-constrained satisfaction model is scored correct; reported as the share of answer-correct satisfaction artifacts that are over_constrained. |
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
| Kendall τ | Rank correlation between the pipeline x model rankings under E0 and under Sem (H3: τ < 1). |
| hidden-only / E2-only / both | DCP-Bench-Open multi-instance lens: answer-correct artifacts that fail a hidden data instance only / are E2 non-equivalent only / both. |
| P, R, F1 (detection) | Precision, recall, F1 of a pipeline's own diagnostic (DRAGO operator, LLM self-review, COVER verifier) on its initial artifact. Positive = not semantically correct (answer-wrong included); in the answer-correct scope, positive = spurious. Inconclusive verdicts excluded. |
| flag-all F1 | F1 of the trivial detector that flags every artifact = 2 * prevalence / (1 + prevalence). |
| localization accuracy / precision | CSP over-constrained or mixed true positives only. Accuracy: share whose diagnosis names at least one candidate constraint violated by the FN witness. Precision: mean share of named identifiers that are violated (identifier-level, upper bound). |
| USD / item, calls / item | Mean nominal API cost and number of LLM calls per item (self-hosted Qwen: 0 USD). |
| † ($^\dagger$) | Reference-informed (COVER-TD: tests sampled from the reference). |
| ‡ ($^\ddagger$) | Oracle upper bound (COVER with an E2 verifier against the reference); harness check only. |
| § ($^\S$) | Model added after the preregistration (GPT-5, D17); not used for hypothesis verdicts. |

## Audit (Phase 6; decisions.md D20)
- 130 cases labelled by two annotators; Cohen's kappa = 0.40; 40 disagreements, disagreements resolved by bill. Labels: audit/labels.csv; audit/agreement.json.
- Spurious cases (n = 100): candidate_error 62, equivalent_after_all 38.
- Equivalent controls (n = 30): equivalent_after_all 28, candidate_error 2 (checker false-negative estimate 6.7%).
- harness_bug rate: 0.0% (gate threshold 5%: not triggered).
- reference_error cases: 0.
- Share of candidate_error among audited spurious cases: CP-Bench 72.5%, DCP-Bench-Open 71.1%, FOLIO 45.5%, ProverQA-hard 9.1%.
- Audit-corrected zero-shot SCR (raw x share; the share is pooled over the audited models and pipelines):
  - CP-Bench / Gemma 4: raw 29.8% -> audit-corrected 21.6%
  - CP-Bench / GPT-5$^\S$: raw 25.9% -> audit-corrected 18.8%
  - CP-Bench / Haiku 4.5: raw 24.5% -> audit-corrected 17.8%
  - CP-Bench / Qwen3.8: raw 31.4% -> audit-corrected 22.8%
  - CP-Bench / Sonnet 4.6: raw 26.8% -> audit-corrected 19.4%
  - DCP-Bench-Open / Gemma 4: raw 19.2% -> audit-corrected 13.6%
  - DCP-Bench-Open / GPT-5$^\S$: raw 26.6% -> audit-corrected 18.9%
  - DCP-Bench-Open / Haiku 4.5: raw 18.3% -> audit-corrected 13.0%
  - DCP-Bench-Open / Qwen3.8: raw 12.9% -> audit-corrected 9.2%
  - DCP-Bench-Open / Sonnet 4.6: raw 21.5% -> audit-corrected 15.3%
  - FOLIO / Gemma 4: raw 12.5% -> audit-corrected 5.7%
  - FOLIO / GPT-5$^\S$: raw 12.9% -> audit-corrected 5.8%
  - FOLIO / Haiku 4.5: raw 21.3% -> audit-corrected 9.7%
  - FOLIO / Qwen3.8: raw 13.6% -> audit-corrected 6.2%
  - FOLIO / Sonnet 4.6: raw 10.2% -> audit-corrected 4.6%
  - ProverQA-hard / Gemma 4: raw 24.1% -> audit-corrected 2.2%
  - ProverQA-hard / GPT-5$^\S$: raw 25.0% -> audit-corrected 2.3%
  - ProverQA-hard / Haiku 4.5: raw 18.3% -> audit-corrected 1.7%
  - ProverQA-hard / Qwen3.8: raw 21.6% -> audit-corrected 2.0%
  - ProverQA-hard / Sonnet 4.6: raw 21.2% -> audit-corrected 1.9%
- H1 main part after audit correction (point estimate > 10%, preregistered models): **supported** (CP-Bench, DCP-Bench-Open).

## H1: SCR > 10% on at least one formalism; higher on CSP satisfaction and on FOL `Unknown` items
- CP-Bench / Gemma 4 (zero-shot): SCR = 29.8% [28.6, 32.7], 95% CI (15.5–43.1), E0 = 53.8%, semantic = 36.3%, inconclusive = 4.1%
- CP-Bench / GPT-5$^\S$ (zero-shot): SCR = 25.9% [23.8, 31.7], 95% CI (14.3–37.5), E0 = 69.2%, semantic = 47.3%, inconclusive = 7.9%
- CP-Bench / Haiku 4.5 (zero-shot): SCR = 24.5% [23.5, 27.5], 95% CI (12.8–36.4), E0 = 56.0%, semantic = 40.7%, inconclusive = 3.9%
- CP-Bench / Qwen3.8 (zero-shot): SCR = 31.4% [29.7, 35.1], 95% CI (16.2–48.5), E0 = 40.7%, semantic = 26.4%, inconclusive = 5.4%
- CP-Bench / Sonnet 4.6 (zero-shot): SCR = 26.8% [25.0, 31.7], 95% CI (16.1–38.9), E0 = 65.9%, semantic = 45.1%, inconclusive = 6.7%
- DCP-Bench-Open / Gemma 4 (zero-shot): SCR = 19.2% [18.7, 21.3], 95% CI (10.4–29.5), E0 = 50.7%, semantic = 39.9%, inconclusive = 2.7%
- DCP-Bench-Open / GPT-5$^\S$ (zero-shot): SCR = 26.6% [24.4, 32.6], 95% CI (19.5–34.1), E0 = 91.2%, semantic = 61.5%, inconclusive = 8.1%
- DCP-Bench-Open / Haiku 4.5 (zero-shot): SCR = 18.3% [17.7, 20.8], 95% CI (10.7–26.9), E0 = 64.9%, semantic = 51.4%, inconclusive = 3.1%
- DCP-Bench-Open / Qwen3.8 (zero-shot): SCR = 12.9% [12.5, 15.6], 95% CI (5.5–21.8), E0 = 43.2%, semantic = 36.5%, inconclusive = 3.1%
- DCP-Bench-Open / Sonnet 4.6 (zero-shot): SCR = 21.5% [20.3, 25.8], 95% CI (14.4–29.2), E0 = 86.5%, semantic = 64.2%, inconclusive = 5.5%
- FOLIO / Gemma 4 (zero-shot): SCR = 12.5% [11.4, 20.1], 95% CI (7.6–18.7), E0 = 84.2%, semantic = 67.2%, inconclusive = 8.7%, noise-corrected = 11.5%
- FOLIO / GPT-5$^\S$ (zero-shot): SCR = 12.9% [11.8, 20.3], 95% CI (7.8–18.7), E0 = 86.4%, semantic = 68.9%, inconclusive = 8.5%, noise-corrected = 11.8%
- FOLIO / Haiku 4.5 (zero-shot): SCR = 21.3% [18.8, 30.4], 95% CI (14.5–29.4), E0 = 78.0%, semantic = 54.2%, inconclusive = 11.6%, noise-corrected = 20.4%
- FOLIO / Qwen3.8 (zero-shot): SCR = 13.6% [12.4, 20.9], 95% CI (8.0–20.2), E0 = 72.9%, semantic = 57.6%, inconclusive = 8.5%, noise-corrected = 12.6%
- FOLIO / Sonnet 4.6 (zero-shot): SCR = 10.2% [9.4, 17.4], 95% CI (5.4–15.4), E0 = 84.2%, semantic = 69.5%, inconclusive = 8.1%, noise-corrected = 9.2%
- ProverQA-hard / Gemma 4 (zero-shot): SCR = 24.1% [24.1, 24.1], 95% CI (17.1–31.2), E0 = 68.5%, semantic = 52.0%, inconclusive = 0.0%, noise-corrected = 23.2%
- ProverQA-hard / GPT-5$^\S$ (zero-shot): SCR = 25.0% [25.0, 25.0], 95% CI (17.4–32.5), E0 = 62.0%, semantic = 46.5%, inconclusive = 0.0%, noise-corrected = 24.1%
- ProverQA-hard / Haiku 4.5 (zero-shot): SCR = 18.3% [18.3, 18.3], 95% CI (11.9–25.0), E0 = 71.0%, semantic = 58.0%, inconclusive = 0.0%, noise-corrected = 17.4%
- ProverQA-hard / Qwen3.8 (zero-shot): SCR = 21.6% [21.6, 21.6], 95% CI (14.6–29.1), E0 = 69.5%, semantic = 54.5%, inconclusive = 0.0%, noise-corrected = 20.7%
- ProverQA-hard / Sonnet 4.6 (zero-shot): SCR = 21.2% [21.2, 21.2], 95% CI (14.3–28.5), E0 = 68.5%, semantic = 54.0%, inconclusive = 0.0%, noise-corrected = 20.3%
- H1 (main part, SCR > 10% with CI lower bound > 10% somewhere): **supported** (CP-Bench, DCP-Bench-Open, FOLIO, ProverQA-hard).
- Exploratory models (Gemma 4, GPT-5$^\S$, Qwen3.8; not preregistered): zero-shot SCR CI lower bound > 10% on CP-Bench, DCP-Bench-Open, ProverQA-hard.
- Sub-claims below pool the preregistered models only.
- CSP sat vs opt (zero-shot, pooled): opt: 43.4%, sat: 11.3%
  - Sub-claim 'SCR higher on CSP satisfaction than optimisation': **refuted** (optimisation SCR is inflated by feasible-set differences on objective-valued outputs and objective-only mismatches; see the E1-only and domain-only sensitivity below).
- FOL by gold label (zero-shot, pooled): False: 9.4%, True: 10.5%, Uncertain: 28.3%
  - Sub-claim 'SCR higher on FOL Uncertain items': **supported**.
- CSP sensitivity (zero-shot): SCR counting neither bound-only (`domain_only`) nor ordering-only (symmetry-breaking) differences as spurious:
  - CP-Bench / Gemma 4: 23.4% (11/47; raw 14)
    - optimisation only, E1 (optimal-set) failures: 2/18
  - CP-Bench / GPT-5$^\S$: 20.7% (12/58; raw 15)
    - optimisation only, E1 (optimal-set) failures: 2/22
  - CP-Bench / Haiku 4.5: 20.4% (10/49; raw 12)
    - optimisation only, E1 (optimal-set) failures: 2/21
  - CP-Bench / Qwen3.8: 25.7% (9/35; raw 11)
    - optimisation only, E1 (optimal-set) failures: 1/14
  - CP-Bench / Sonnet 4.6: 19.6% (11/56; raw 15)
    - optimisation only, E1 (optimal-set) failures: 1/21
  - DCP-Bench-Open / Gemma 4: 16.4% (12/73; raw 14)
    - optimisation only, E1 (optimal-set) failures: 0/24
  - DCP-Bench-Open / GPT-5$^\S$: 25.8% (32/124; raw 33)
    - optimisation only, E1 (optimal-set) failures: 2/45
  - DCP-Bench-Open / Haiku 4.5: 16.1% (15/93; raw 17)
    - optimisation only, E1 (optimal-set) failures: 1/34
  - DCP-Bench-Open / Qwen3.8: 11.3% (7/62; raw 8)
    - optimisation only, E1 (optimal-set) failures: 0/23
  - DCP-Bench-Open / Sonnet 4.6: 20.7% (25/121; raw 26)
    - optimisation only, E1 (optimal-set) failures: 1/42

## H2: repair answer gains exceed semantic gains; a share of W2R transitions is spurious
- CP-Bench / Gemma 4 / COVER-oracle$^\ddagger$: ΔE0 = +15.4 pp, Δsem = +15.4 pp, gap = +0.0 pp CI [-4.4, +4.4]; W2R = 12 true + 2 spurious; R2W = 0
- CP-Bench / Gemma 4 / COVER-TD$^\dagger$: ΔE0 = +18.7 pp, Δsem = +14.3 pp, gap = +4.4 pp CI [+1.1, +8.8]; W2R = 13 true + 4 spurious; R2W = 0
- CP-Bench / Gemma 4 / DRAGO: ΔE0 = +4.4 pp, Δsem = +2.2 pp, gap = +2.2 pp CI [+0.0, +5.5]; W2R = 2 true + 2 spurious; R2W = 0
- CP-Bench / Gemma 4 / DRAGO (3 rounds): ΔE0 = +6.6 pp, Δsem = +3.3 pp, gap = +3.3 pp CI [+0.0, +7.7]; W2R = 3 true + 3 spurious; R2W = 0
- CP-Bench / Gemma 4 / LLM-diag: ΔE0 = +7.7 pp, Δsem = +7.7 pp, gap = +0.0 pp CI [-5.5, +5.5]; W2R = 6 true + 3 spurious; R2W = 2
- CP-Bench / GPT-5$^\S$ / COVER-TD$^\dagger$: ΔE0 = +14.3 pp, Δsem = +12.1 pp, gap = +2.2 pp CI [-3.3, +7.7]; W2R = 9 true + 5 spurious; R2W = 1
- CP-Bench / GPT-5$^\S$ / DRAGO: ΔE0 = +5.5 pp, Δsem = +1.1 pp, gap = +4.4 pp CI [+1.1, +8.8]; W2R = 1 true + 4 spurious; R2W = 0
- CP-Bench / GPT-5$^\S$ / LLM-diag: ΔE0 = +3.3 pp, Δsem = -1.1 pp, gap = +4.4 pp CI [+0.0, +9.9]; W2R = 1 true + 4 spurious; R2W = 2
- CP-Bench / Haiku 4.5 / COVER-oracle$^\ddagger$: ΔE0 = +14.3 pp, Δsem = +12.1 pp, gap = +2.2 pp CI [+0.0, +5.5]; W2R = 11 true + 2 spurious; R2W = 0
- CP-Bench / Haiku 4.5 / COVER-TD$^\dagger$: ΔE0 = +17.6 pp, Δsem = +13.2 pp, gap = +4.4 pp CI [+1.1, +8.8]; W2R = 12 true + 4 spurious; R2W = 0
- CP-Bench / Haiku 4.5 / DRAGO: ΔE0 = +4.4 pp, Δsem = +1.1 pp, gap = +3.3 pp CI [+0.0, +7.7]; W2R = 1 true + 3 spurious; R2W = 0
- CP-Bench / Haiku 4.5 / LLM-diag: ΔE0 = +5.5 pp, Δsem = +1.1 pp, gap = +4.4 pp CI [-1.1, +11.0]; W2R = 2 true + 5 spurious; R2W = 2
- CP-Bench / Qwen3.8 / COVER-oracle$^\ddagger$: ΔE0 = +3.3 pp, Δsem = +5.5 pp, gap = -2.2 pp CI [-5.5, +0.0]; W2R = 3 true + 0 spurious; R2W = 0
- CP-Bench / Qwen3.8 / COVER-TD$^\dagger$: ΔE0 = +5.5 pp, Δsem = +3.3 pp, gap = +2.2 pp CI [+0.0, +5.5]; W2R = 3 true + 2 spurious; R2W = 0
- CP-Bench / Qwen3.8 / DRAGO: ΔE0 = +6.6 pp, Δsem = +5.5 pp, gap = +1.1 pp CI [+0.0, +3.3]; W2R = 5 true + 1 spurious; R2W = 0
- CP-Bench / Qwen3.8 / DRAGO (3 rounds): ΔE0 = +6.6 pp, Δsem = +5.5 pp, gap = +1.1 pp CI [+0.0, +3.3]; W2R = 5 true + 1 spurious; R2W = 0
- CP-Bench / Qwen3.8 / LLM-diag: ΔE0 = +11.0 pp, Δsem = +8.8 pp, gap = +2.2 pp CI [+0.0, +5.5]; W2R = 8 true + 2 spurious; R2W = 0
- CP-Bench / Sonnet 4.6 / COVER-TD$^\dagger$: ΔE0 = +20.9 pp, Δsem = +19.8 pp, gap = +1.1 pp CI [-4.4, +6.6]; W2R = 15 true + 4 spurious; R2W = 0
- CP-Bench / Sonnet 4.6 / DRAGO: ΔE0 = +5.5 pp, Δsem = +3.3 pp, gap = +2.2 pp CI [+0.0, +5.5]; W2R = 3 true + 2 spurious; R2W = 0
- CP-Bench / Sonnet 4.6 / LLM-diag: ΔE0 = +2.2 pp, Δsem = -1.1 pp, gap = +3.3 pp CI [+0.0, +7.7]; W2R = 1 true + 2 spurious; R2W = 1
- DCP-Bench-Open / Gemma 4 / COVER-oracle$^\ddagger$: ΔE0 = +66.7 pp, Δsem = +66.7 pp, gap = +0.0 pp CI [+0.0, +0.0]; W2R = 2 true + 0 spurious; R2W = 0
- DCP-Bench-Open / Gemma 4 / COVER-TD$^\dagger$: ΔE0 = +17.6 pp, Δsem = +16.2 pp, gap = +1.4 pp CI [-2.7, +5.4]; W2R = 21 true + 6 spurious; R2W = 1
- DCP-Bench-Open / Gemma 4 / DRAGO: ΔE0 = +11.5 pp, Δsem = +9.5 pp, gap = +2.0 pp CI [+0.0, +4.1]; W2R = 14 true + 3 spurious; R2W = 0
- DCP-Bench-Open / Gemma 4 / DRAGO (3 rounds): ΔE0 = +11.5 pp, Δsem = +9.5 pp, gap = +2.0 pp CI [+0.0, +4.1]; W2R = 14 true + 3 spurious; R2W = 0
- DCP-Bench-Open / Gemma 4 / LLM-diag: ΔE0 = +12.8 pp, Δsem = +10.8 pp, gap = +2.0 pp CI [+0.0, +4.7]; W2R = 17 true + 3 spurious; R2W = 1
- DCP-Bench-Open / GPT-5$^\S$ / COVER-TD$^\dagger$: ΔE0 = +14.2 pp, Δsem = +16.2 pp, gap = -2.0 pp CI [-5.4, +1.4]; W2R = 19 true + 2 spurious; R2W = 0
- DCP-Bench-Open / GPT-5$^\S$ / DRAGO: ΔE0 = +5.4 pp, Δsem = +4.1 pp, gap = +1.4 pp CI [+0.0, +3.4]; W2R = 6 true + 2 spurious; R2W = 0
- DCP-Bench-Open / GPT-5$^\S$ / LLM-diag: ΔE0 = +4.1 pp, Δsem = +2.7 pp, gap = +1.4 pp CI [-1.4, +4.1]; W2R = 5 true + 3 spurious; R2W = 2
- DCP-Bench-Open / Haiku 4.5 / COVER-TD$^\dagger$: ΔE0 = +25.0 pp, Δsem = +18.2 pp, gap = +6.8 pp CI [+2.7, +11.5]; W2R = 26 true + 11 spurious; R2W = 0
- DCP-Bench-Open / Haiku 4.5 / DRAGO: ΔE0 = +12.8 pp, Δsem = +6.8 pp, gap = +6.1 pp CI [+2.7, +10.1]; W2R = 10 true + 9 spurious; R2W = 0
- DCP-Bench-Open / Haiku 4.5 / LLM-diag: ΔE0 = +13.5 pp, Δsem = +8.1 pp, gap = +5.4 pp CI [+1.4, +10.1]; W2R = 13 true + 10 spurious; R2W = 3
- DCP-Bench-Open / Qwen3.8 / COVER-oracle$^\ddagger$: ΔE0 = +7.4 pp, Δsem = +6.8 pp, gap = +0.7 pp CI [-2.0, +3.4]; W2R = 8 true + 3 spurious; R2W = 0
- DCP-Bench-Open / Qwen3.8 / COVER-TD$^\dagger$: ΔE0 = +6.8 pp, Δsem = +4.1 pp, gap = +2.7 pp CI [-0.7, +6.1]; W2R = 5 true + 5 spurious; R2W = 0
- DCP-Bench-Open / Qwen3.8 / DRAGO: ΔE0 = +10.1 pp, Δsem = +7.4 pp, gap = +2.7 pp CI [+0.0, +5.4]; W2R = 11 true + 4 spurious; R2W = 0
- DCP-Bench-Open / Qwen3.8 / DRAGO (3 rounds): ΔE0 = +10.1 pp, Δsem = +7.4 pp, gap = +2.7 pp CI [+0.0, +5.4]; W2R = 11 true + 4 spurious; R2W = 0
- DCP-Bench-Open / Qwen3.8 / LLM-diag: ΔE0 = +15.5 pp, Δsem = +10.8 pp, gap = +4.7 pp CI [+1.4, +8.1]; W2R = 17 true + 7 spurious; R2W = 1
- DCP-Bench-Open / Sonnet 4.6 / COVER-TD$^\dagger$: ΔE0 = +20.3 pp, Δsem = +16.2 pp, gap = +4.1 pp CI [-1.4, +9.5]; W2R = 19 true + 11 spurious; R2W = 0
- DCP-Bench-Open / Sonnet 4.6 / DRAGO: ΔE0 = +4.7 pp, Δsem = +1.4 pp, gap = +3.4 pp CI [+0.7, +6.1]; W2R = 2 true + 5 spurious; R2W = 0
- DCP-Bench-Open / Sonnet 4.6 / LLM-diag: ΔE0 = +5.4 pp, Δsem = +0.0 pp, gap = +5.4 pp CI [+1.4, +9.5]; W2R = 3 true + 7 spurious; R2W = 2
- FOLIO / Gemma 4 / DRAGO: ΔE0 = +6.2 pp, Δsem = +4.5 pp, gap = +1.7 pp CI [+0.0, +4.0]; W2R = 9 true + 3 spurious; R2W = 1
- FOLIO / Gemma 4 / DRAGO (3 rounds): ΔE0 = +6.2 pp, Δsem = +4.5 pp, gap = +1.7 pp CI [+0.0, +4.0]; W2R = 9 true + 3 spurious; R2W = 1
- FOLIO / Gemma 4 / LLM-diag: ΔE0 = +5.1 pp, Δsem = +4.5 pp, gap = +0.6 pp CI [-1.1, +2.8]; W2R = 9 true + 2 spurious; R2W = 2
- FOLIO / GPT-5$^\S$ / DRAGO: ΔE0 = +2.8 pp, Δsem = +2.8 pp, gap = -0.0 pp CI [+0.0, +0.0]; W2R = 6 true + 0 spurious; R2W = 1
- FOLIO / GPT-5$^\S$ / LLM-diag: ΔE0 = -1.1 pp, Δsem = -1.1 pp, gap = +0.0 pp CI [-2.3, +2.3]; W2R = 3 true + 0 spurious; R2W = 5
- FOLIO / Haiku 4.5 / DRAGO: ΔE0 = +8.5 pp, Δsem = +7.3 pp, gap = +1.1 pp CI [+0.0, +2.8]; W2R = 15 true + 2 spurious; R2W = 2
- FOLIO / Haiku 4.5 / LLM-diag: ΔE0 = +2.8 pp, Δsem = +9.0 pp, gap = -6.2 pp CI [-10.7, -2.3]; W2R = 16 true + 0 spurious; R2W = 11
- FOLIO / Qwen3.8 / DRAGO: ΔE0 = +12.4 pp, Δsem = +7.9 pp, gap = +4.5 pp CI [+1.7, +7.9]; W2R = 14 true + 8 spurious; R2W = 0
- FOLIO / Qwen3.8 / DRAGO (3 rounds): ΔE0 = +12.4 pp, Δsem = +7.9 pp, gap = +4.5 pp CI [+1.7, +7.9]; W2R = 14 true + 8 spurious; R2W = 0
- FOLIO / Qwen3.8 / LLM-diag: ΔE0 = +5.1 pp, Δsem = +2.3 pp, gap = +2.8 pp CI [-1.7, +7.3]; W2R = 23 true + 11 spurious; R2W = 25
- FOLIO / Sonnet 4.6 / DRAGO: ΔE0 = +3.4 pp, Δsem = +4.5 pp, gap = -1.1 pp CI [-2.8, +0.0]; W2R = 9 true + 0 spurious; R2W = 3
- FOLIO / Sonnet 4.6 / LLM-diag: ΔE0 = -4.5 pp, Δsem = -5.6 pp, gap = +1.1 pp CI [-2.3, +5.1]; W2R = 13 true + 2 spurious; R2W = 23
- ProverQA-hard / Gemma 4 / DRAGO: ΔE0 = +5.0 pp, Δsem = +4.0 pp, gap = +1.0 pp CI [+0.0, +2.5]; W2R = 8 true + 2 spurious; R2W = 0
- ProverQA-hard / Gemma 4 / DRAGO (3 rounds): ΔE0 = +5.0 pp, Δsem = +4.0 pp, gap = +1.0 pp CI [+0.0, +2.5]; W2R = 8 true + 2 spurious; R2W = 0
- ProverQA-hard / Gemma 4 / LLM-diag: ΔE0 = +3.0 pp, Δsem = +2.0 pp, gap = +1.0 pp CI [-1.5, +3.5]; W2R = 7 true + 4 spurious; R2W = 5
- ProverQA-hard / GPT-5$^\S$ / DRAGO: ΔE0 = +8.0 pp, Δsem = +5.0 pp, gap = +3.0 pp CI [+1.0, +5.5]; W2R = 10 true + 6 spurious; R2W = 0
- ProverQA-hard / Haiku 4.5 / DRAGO: ΔE0 = +8.0 pp, Δsem = +5.0 pp, gap = +3.0 pp CI [+1.0, +5.5]; W2R = 11 true + 6 spurious; R2W = 1
- ProverQA-hard / Haiku 4.5 / LLM-diag: ΔE0 = -11.0 pp, Δsem = -10.0 pp, gap = -1.0 pp CI [-4.5, +3.0]; W2R = 4 true + 7 spurious; R2W = 33
- ProverQA-hard / Qwen3.8 / DRAGO: ΔE0 = +2.5 pp, Δsem = +2.5 pp, gap = +0.0 pp CI [+0.0, +0.0]; W2R = 5 true + 0 spurious; R2W = 0
- ProverQA-hard / Qwen3.8 / DRAGO (3 rounds): ΔE0 = +2.5 pp, Δsem = +2.5 pp, gap = +0.0 pp CI [+0.0, +0.0]; W2R = 5 true + 0 spurious; R2W = 0
- ProverQA-hard / Qwen3.8 / LLM-diag: ΔE0 = -17.0 pp, Δsem = -11.5 pp, gap = -5.5 pp CI [-8.5, -2.5]; W2R = 10 true + 0 spurious; R2W = 44
- ProverQA-hard / Sonnet 4.6 / DRAGO: ΔE0 = +6.0 pp, Δsem = +3.5 pp, gap = +2.5 pp CI [+0.5, +4.5]; W2R = 9 true + 5 spurious; R2W = 2
- H2: **supported** (gap CI excludes 0 in 8/19 repair configurations; 95 of 279 W2R transitions are spurious).
  - Audit-corrected: 55.6 of 279 W2R transitions expected spurious (19.9%); the gap scales by the benchmark's candidate_error share (sign and significance unchanged, share uncertainty not propagated).
- Including added models: **supported** (gap CI excludes 0 in 14/56 repair configurations; 217 of 737 W2R transitions are spurious).
  - Audit-corrected: 125.1 of 737 W2R transitions expected spurious (17.0%); the gap scales by the benchmark's candidate_error share (sign and significance unchanged, share uncertainty not propagated).

## H3: method rankings change (Kendall τ < 1) on at least one benchmark
- CP-Bench (preregistered models): τ = 0.84 over 8 configurations; top under E0: drago/sonnet, top under semantic: cover_td/sonnet
- DCP-Bench-Open (preregistered models): τ = 0.91 over 8 configurations; top under E0: llm_diag/sonnet, top under semantic: drago/sonnet
- FOLIO (preregistered models): τ = 0.47 over 6 configurations; top under E0: drago/sonnet, top under semantic: drago/sonnet
- ProverQA-hard (preregistered models): τ = 0.80 over 5 configurations; top under E0: drago/haiku, top under semantic: drago/haiku
- CP-Bench (all models): τ = 0.88 over 22 configurations; top under E0: drago/gpt5, top under semantic: cover_td/gpt5
- DCP-Bench-Open (all models): τ = 0.90 over 22 configurations; top under E0: drago/gpt5, top under semantic: cover_td/gpt5
- FOLIO (all models): τ = 0.67 over 17 configurations; top under E0: drago/gemma4, top under semantic: drago/sonnet
- ProverQA-hard (all models): τ = 0.70 over 15 configurations; top under E0: drago/haiku, top under semantic: drago/haiku
- H3 (preregistered models): **supported**; including added models: **supported**.

## H4 (optional): reference-free detection
- Not run (Phase 8, only on request).

## Proposition 1 (CSP satisfaction, answer-correct, zero-shot)
- CP-Bench / Gemma 4: 3 of 31 answer-correct satisfaction artifacts are strictly over-constrained (9.7%).
- CP-Bench / GPT-5$^\S$: 4 of 41 answer-correct satisfaction artifacts are strictly over-constrained (9.8%).
- CP-Bench / Haiku 4.5: 3 of 30 answer-correct satisfaction artifacts are strictly over-constrained (10.0%).
- CP-Bench / Qwen3.8: 3 of 23 answer-correct satisfaction artifacts are strictly over-constrained (13.0%).
- CP-Bench / Sonnet 4.6: 3 of 39 answer-correct satisfaction artifacts are strictly over-constrained (7.7%).
- DCP-Bench-Open / Gemma 4: 5 of 51 answer-correct satisfaction artifacts are strictly over-constrained (9.8%).
- DCP-Bench-Open / GPT-5$^\S$: 14 of 90 answer-correct satisfaction artifacts are strictly over-constrained (15.6%).
- DCP-Bench-Open / Haiku 4.5: 3 of 62 answer-correct satisfaction artifacts are strictly over-constrained (4.8%).
- DCP-Bench-Open / Qwen3.8: 1 of 41 answer-correct satisfaction artifacts are strictly over-constrained (2.4%).
- DCP-Bench-Open / Sonnet 4.6: 8 of 86 answer-correct satisfaction artifacts are strictly over-constrained (9.3%).

## Multi-instance lens (DCP-Bench-Open)
- Gemma 4 / COVER-TD$^\dagger$: 20/69 answer-correct artifacts fail a hidden instance; overlap with E2 non-equivalence: 4 both, 16 hidden-only, 8 E2-only.
- Gemma 4 / DRAGO: 7/59 answer-correct artifacts fail a hidden instance; overlap with E2 non-equivalence: 3 both, 4 hidden-only, 9 E2-only.
- Gemma 4 / DRAGO (3 rounds): 7/60 answer-correct artifacts fail a hidden instance; overlap with E2 non-equivalence: 3 both, 4 hidden-only, 9 E2-only.
- Gemma 4 / LLM-diag: 6/60 answer-correct artifacts fail a hidden instance; overlap with E2 non-equivalence: 2 both, 4 hidden-only, 10 E2-only.
- Gemma 4 / Zero-shot: 5/45 answer-correct artifacts fail a hidden instance; overlap with E2 non-equivalence: 2 both, 3 hidden-only, 8 E2-only.
- GPT-5$^\S$ / COVER-TD$^\dagger$: 21/90 answer-correct artifacts fail a hidden instance; overlap with E2 non-equivalence: 4 both, 17 hidden-only, 8 E2-only.
- GPT-5$^\S$ / DRAGO: 5/97 answer-correct artifacts fail a hidden instance; overlap with E2 non-equivalence: 2 both, 3 hidden-only, 25 E2-only.
- GPT-5$^\S$ / LLM-diag: 6/96 answer-correct artifacts fail a hidden instance; overlap with E2 non-equivalence: 3 both, 3 hidden-only, 24 E2-only.
- GPT-5$^\S$ / Zero-shot: 4/91 answer-correct artifacts fail a hidden instance; overlap with E2 non-equivalence: 2 both, 2 hidden-only, 24 E2-only.
- Haiku 4.5 / COVER-TD$^\dagger$: 20/51 answer-correct artifacts fail a hidden instance; overlap with E2 non-equivalence: 6 both, 14 hidden-only, 5 E2-only.
- Haiku 4.5 / DRAGO: 8/80 answer-correct artifacts fail a hidden instance; overlap with E2 non-equivalence: 4 both, 4 hidden-only, 13 E2-only.
- Haiku 4.5 / LLM-diag: 8/81 answer-correct artifacts fail a hidden instance; overlap with E2 non-equivalence: 4 both, 4 hidden-only, 12 E2-only.
- Haiku 4.5 / Zero-shot: 6/68 answer-correct artifacts fail a hidden instance; overlap with E2 non-equivalence: 2 both, 4 hidden-only, 11 E2-only.
- Qwen3.8 / COVER-oracle$^\ddagger$: 19/52 answer-correct artifacts fail a hidden instance; overlap with E2 non-equivalence: 5 both, 14 hidden-only, 3 E2-only.
- Qwen3.8 / COVER-TD$^\dagger$: 19/52 answer-correct artifacts fail a hidden instance; overlap with E2 non-equivalence: 6 both, 13 hidden-only, 3 E2-only.
- Qwen3.8 / DRAGO: 7/50 answer-correct artifacts fail a hidden instance; overlap with E2 non-equivalence: 5 both, 2 hidden-only, 5 E2-only.
- Qwen3.8 / DRAGO (3 rounds): 7/51 answer-correct artifacts fail a hidden instance; overlap with E2 non-equivalence: 5 both, 2 hidden-only, 5 E2-only.
- Qwen3.8 / LLM-diag: 8/57 answer-correct artifacts fail a hidden instance; overlap with E2 non-equivalence: 6 both, 2 hidden-only, 6 E2-only.
- Qwen3.8 / Zero-shot: 5/40 answer-correct artifacts fail a hidden instance; overlap with E2 non-equivalence: 3 both, 2 hidden-only, 4 E2-only.
- Sonnet 4.6 / COVER-TD$^\dagger$: 42/85 answer-correct artifacts fail a hidden instance; overlap with E2 non-equivalence: 8 both, 34 hidden-only, 7 E2-only.
- Sonnet 4.6 / DRAGO: 8/93 answer-correct artifacts fail a hidden instance; overlap with E2 non-equivalence: 4 both, 4 hidden-only, 18 E2-only.
- Sonnet 4.6 / LLM-diag: 7/94 answer-correct artifacts fail a hidden instance; overlap with E2 non-equivalence: 3 both, 4 hidden-only, 19 E2-only.
- Sonnet 4.6 / Zero-shot: 8/88 answer-correct artifacts fail a hidden instance; overlap with E2 non-equivalence: 4 both, 4 hidden-only, 16 E2-only.

## Significance (exact McNemar vs zero-shot, Holm-corrected)
- CP-Bench / Gemma 4 / COVER-oracle$^\ddagger$ / E0: fixes 13, breaks 18, p_holm = n/a (all models: 1)
- CP-Bench / Gemma 4 / COVER-oracle$^\ddagger$ / semantic: fixes 10, breaks 8, p_holm = n/a (all models: 1)
- CP-Bench / Gemma 4 / COVER-TD$^\dagger$ / E0: fixes 14, breaks 16, p_holm = n/a (all models: 1)
- CP-Bench / Gemma 4 / COVER-TD$^\dagger$ / semantic: fixes 8, breaks 7, p_holm = n/a (all models: 1)
- CP-Bench / Gemma 4 / DRAGO / E0: fixes 5, breaks 0, p_holm = n/a (all models: 1)
- CP-Bench / Gemma 4 / DRAGO / semantic: fixes 3, breaks 0, p_holm = n/a (all models: 1)
- CP-Bench / Gemma 4 / DRAGO (3 rounds) / E0: fixes 6, breaks 0, p_holm = n/a (all models: 1)
- CP-Bench / Gemma 4 / DRAGO (3 rounds) / semantic: fixes 3, breaks 0, p_holm = n/a (all models: 1)
- CP-Bench / Gemma 4 / LLM-diag / E0: fixes 9, breaks 2, p_holm = n/a (all models: 1)
- CP-Bench / Gemma 4 / LLM-diag / semantic: fixes 7, breaks 0, p_holm = n/a (all models: 0.625)
- CP-Bench / GPT-5$^\S$ / COVER-TD$^\dagger$ / E0: fixes 9, breaks 4, p_holm = n/a (all models: 1)
- CP-Bench / GPT-5$^\S$ / COVER-TD$^\dagger$ / semantic: fixes 12, breaks 3, p_holm = n/a (all models: 1)
- CP-Bench / GPT-5$^\S$ / DRAGO / E0: fixes 5, breaks 0, p_holm = n/a (all models: 1)
- CP-Bench / GPT-5$^\S$ / DRAGO / semantic: fixes 1, breaks 0, p_holm = n/a (all models: 1)
- CP-Bench / GPT-5$^\S$ / LLM-diag / E0: fixes 5, breaks 2, p_holm = n/a (all models: 1)
- CP-Bench / GPT-5$^\S$ / LLM-diag / semantic: fixes 1, breaks 2, p_holm = n/a (all models: 1)
- CP-Bench / Haiku 4.5 / COVER-oracle$^\ddagger$ / E0: fixes 4, breaks 19, p_holm = 0.0364 (all models: 0.109)
- CP-Bench / Haiku 4.5 / COVER-oracle$^\ddagger$ / semantic: fixes 5, breaks 13, p_holm = 0.963 (all models: 1)
- CP-Bench / Haiku 4.5 / COVER-TD$^\dagger$ / E0: fixes 4, breaks 16, p_holm = 0.142 (all models: 0.437)
- CP-Bench / Haiku 4.5 / COVER-TD$^\dagger$ / semantic: fixes 5, breaks 12, p_holm = 1 (all models: 1)
- CP-Bench / Haiku 4.5 / DRAGO / E0: fixes 4, breaks 0, p_holm = 0.875 (all models: 1)
- CP-Bench / Haiku 4.5 / DRAGO / semantic: fixes 1, breaks 0, p_holm = 1 (all models: 1)
- CP-Bench / Haiku 4.5 / LLM-diag / E0: fixes 7, breaks 2, p_holm = 0.898 (all models: 1)
- CP-Bench / Haiku 4.5 / LLM-diag / semantic: fixes 4, breaks 3, p_holm = 1 (all models: 1)
- CP-Bench / Qwen3.8 / COVER-oracle$^\ddagger$ / E0: fixes 13, breaks 13, p_holm = n/a (all models: 1)
- CP-Bench / Qwen3.8 / COVER-oracle$^\ddagger$ / semantic: fixes 11, breaks 7, p_holm = n/a (all models: 1)
- CP-Bench / Qwen3.8 / COVER-TD$^\dagger$ / E0: fixes 14, breaks 12, p_holm = n/a (all models: 1)
- CP-Bench / Qwen3.8 / COVER-TD$^\dagger$ / semantic: fixes 9, breaks 7, p_holm = n/a (all models: 1)
- CP-Bench / Qwen3.8 / DRAGO / E0: fixes 7, breaks 0, p_holm = n/a (all models: 0.562)
- CP-Bench / Qwen3.8 / DRAGO / semantic: fixes 5, breaks 0, p_holm = n/a (all models: 1)
- CP-Bench / Qwen3.8 / DRAGO (3 rounds) / E0: fixes 7, breaks 0, p_holm = n/a (all models: 0.562)
- CP-Bench / Qwen3.8 / DRAGO (3 rounds) / semantic: fixes 5, breaks 0, p_holm = n/a (all models: 1)
- CP-Bench / Qwen3.8 / LLM-diag / E0: fixes 11, breaks 0, p_holm = n/a (all models: 0.0449)
- CP-Bench / Qwen3.8 / LLM-diag / semantic: fixes 8, breaks 0, p_holm = n/a (all models: 0.344)
- CP-Bench / Sonnet 4.6 / COVER-TD$^\dagger$ / E0: fixes 9, breaks 5, p_holm = 1 (all models: 1)
- CP-Bench / Sonnet 4.6 / COVER-TD$^\dagger$ / semantic: fixes 12, breaks 4, p_holm = 0.845 (all models: 1)
- CP-Bench / Sonnet 4.6 / DRAGO / E0: fixes 5, breaks 0, p_holm = 0.553 (all models: 1)
- CP-Bench / Sonnet 4.6 / DRAGO / semantic: fixes 3, breaks 0, p_holm = 1 (all models: 1)
- CP-Bench / Sonnet 4.6 / LLM-diag / E0: fixes 3, breaks 1, p_holm = 1 (all models: 1)
- CP-Bench / Sonnet 4.6 / LLM-diag / semantic: fixes 1, breaks 2, p_holm = 1 (all models: 1)
- DCP-Bench-Open / Gemma 4 / COVER-oracle$^\ddagger$ / E0: fixes 0, breaks 0, p_holm = n/a (all models: 1)
- DCP-Bench-Open / Gemma 4 / COVER-oracle$^\ddagger$ / semantic: fixes 0, breaks 0, p_holm = n/a (all models: 1)
- DCP-Bench-Open / Gemma 4 / COVER-TD$^\dagger$ / E0: fixes 35, breaks 21, p_holm = n/a (all models: 1)
- DCP-Bench-Open / Gemma 4 / COVER-TD$^\dagger$ / semantic: fixes 27, breaks 16, p_holm = n/a (all models: 1)
- DCP-Bench-Open / Gemma 4 / DRAGO / E0: fixes 18, breaks 0, p_holm = n/a (all models: 0.000412)
- DCP-Bench-Open / Gemma 4 / DRAGO / semantic: fixes 15, breaks 0, p_holm = n/a (all models: 0.0036)
- DCP-Bench-Open / Gemma 4 / DRAGO (3 rounds) / E0: fixes 19, breaks 0, p_holm = n/a (all models: 0.000214)
- DCP-Bench-Open / Gemma 4 / DRAGO (3 rounds) / semantic: fixes 15, breaks 0, p_holm = n/a (all models: 0.0036)
- DCP-Bench-Open / Gemma 4 / LLM-diag / E0: fixes 21, breaks 0, p_holm = n/a (all models: 5.53e-05)
- DCP-Bench-Open / Gemma 4 / LLM-diag / semantic: fixes 17, breaks 0, p_holm = n/a (all models: 0.000931)
- DCP-Bench-Open / GPT-5$^\S$ / COVER-TD$^\dagger$ / E0: fixes 8, breaks 11, p_holm = n/a (all models: 1)
- DCP-Bench-Open / GPT-5$^\S$ / COVER-TD$^\dagger$ / semantic: fixes 21, breaks 6, p_holm = n/a (all models: 0.278)
- DCP-Bench-Open / GPT-5$^\S$ / DRAGO / E0: fixes 8, breaks 0, p_holm = n/a (all models: 0.297)
- DCP-Bench-Open / GPT-5$^\S$ / DRAGO / semantic: fixes 6, breaks 0, p_holm = n/a (all models: 1)
- DCP-Bench-Open / GPT-5$^\S$ / LLM-diag / E0: fixes 8, breaks 2, p_holm = n/a (all models: 1)
- DCP-Bench-Open / GPT-5$^\S$ / LLM-diag / semantic: fixes 5, breaks 1, p_holm = n/a (all models: 1)
- DCP-Bench-Open / Haiku 4.5 / COVER-TD$^\dagger$ / E0: fixes 12, breaks 36, p_holm = 0.0122 (all models: 0.0344)
- DCP-Bench-Open / Haiku 4.5 / COVER-TD$^\dagger$ / semantic: fixes 9, breaks 33, p_holm = 0.00516 (all models: 0.0147)
- DCP-Bench-Open / Haiku 4.5 / DRAGO / E0: fixes 19, breaks 0, p_holm = 7.63e-05 (all models: 0.000214)
- DCP-Bench-Open / Haiku 4.5 / DRAGO / semantic: fixes 10, breaks 0, p_holm = 0.0352 (all models: 0.0977)
- DCP-Bench-Open / Haiku 4.5 / LLM-diag / E0: fixes 23, breaks 3, p_holm = 0.00167 (all models: 0.0044)
- DCP-Bench-Open / Haiku 4.5 / LLM-diag / semantic: fixes 15, breaks 3, p_holm = 0.113 (all models: 0.339)
- DCP-Bench-Open / Qwen3.8 / COVER-oracle$^\ddagger$ / E0: fixes 33, breaks 19, p_holm = n/a (all models: 1)
- DCP-Bench-Open / Qwen3.8 / COVER-oracle$^\ddagger$ / semantic: fixes 27, breaks 18, p_holm = n/a (all models: 1)
- DCP-Bench-Open / Qwen3.8 / COVER-TD$^\dagger$ / E0: fixes 33, breaks 20, p_holm = n/a (all models: 1)
- DCP-Bench-Open / Qwen3.8 / COVER-TD$^\dagger$ / semantic: fixes 24, breaks 19, p_holm = n/a (all models: 1)
- DCP-Bench-Open / Qwen3.8 / DRAGO / E0: fixes 15, breaks 0, p_holm = n/a (all models: 0.00311)
- DCP-Bench-Open / Qwen3.8 / DRAGO / semantic: fixes 11, breaks 0, p_holm = n/a (all models: 0.0508)
- DCP-Bench-Open / Qwen3.8 / DRAGO (3 rounds) / E0: fixes 17, breaks 0, p_holm = n/a (all models: 0.000809)
- DCP-Bench-Open / Qwen3.8 / DRAGO (3 rounds) / semantic: fixes 12, breaks 0, p_holm = n/a (all models: 0.0259)
- DCP-Bench-Open / Qwen3.8 / LLM-diag / E0: fixes 25, breaks 0, p_holm = n/a (all models: 3.64e-06)
- DCP-Bench-Open / Qwen3.8 / LLM-diag / semantic: fixes 17, breaks 0, p_holm = n/a (all models: 0.000931)
- DCP-Bench-Open / Sonnet 4.6 / COVER-TD$^\dagger$ / E0: fixes 9, breaks 20, p_holm = 0.553 (all models: 1)
- DCP-Bench-Open / Sonnet 4.6 / COVER-TD$^\dagger$ / semantic: fixes 13, breaks 19, p_holm = 1 (all models: 1)
- DCP-Bench-Open / Sonnet 4.6 / DRAGO / E0: fixes 7, breaks 0, p_holm = 0.172 (all models: 0.562)
- DCP-Bench-Open / Sonnet 4.6 / DRAGO / semantic: fixes 2, breaks 0, p_holm = 1 (all models: 1)
- DCP-Bench-Open / Sonnet 4.6 / LLM-diag / E0: fixes 10, breaks 2, p_holm = 0.386 (all models: 1)
- DCP-Bench-Open / Sonnet 4.6 / LLM-diag / semantic: fixes 3, breaks 3, p_holm = 1 (all models: 1)
- FOLIO / Gemma 4 / DRAGO / E0: fixes 12, breaks 1, p_holm = n/a (all models: 0.14)
- FOLIO / Gemma 4 / DRAGO / semantic: fixes 9, breaks 1, p_holm = n/a (all models: 0.838)
- FOLIO / Gemma 4 / DRAGO (3 rounds) / E0: fixes 12, breaks 1, p_holm = n/a (all models: 0.14)
- FOLIO / Gemma 4 / DRAGO (3 rounds) / semantic: fixes 9, breaks 1, p_holm = n/a (all models: 0.838)
- FOLIO / Gemma 4 / LLM-diag / E0: fixes 11, breaks 2, p_holm = n/a (all models: 0.741)
- FOLIO / Gemma 4 / LLM-diag / semantic: fixes 9, breaks 1, p_holm = n/a (all models: 0.838)
- FOLIO / GPT-5$^\S$ / DRAGO / E0: fixes 6, breaks 1, p_holm = n/a (all models: 1)
- FOLIO / GPT-5$^\S$ / DRAGO / semantic: fixes 6, breaks 1, p_holm = n/a (all models: 1)
- FOLIO / GPT-5$^\S$ / LLM-diag / E0: fixes 3, breaks 5, p_holm = n/a (all models: 1)
- FOLIO / GPT-5$^\S$ / LLM-diag / semantic: fixes 5, breaks 7, p_holm = n/a (all models: 1)
- FOLIO / Haiku 4.5 / DRAGO / E0: fixes 17, breaks 2, p_holm = 0.0122 (all models: 0.0344)
- FOLIO / Haiku 4.5 / DRAGO / semantic: fixes 15, breaks 2, p_holm = 0.0399 (all models: 0.113)
- FOLIO / Haiku 4.5 / LLM-diag / E0: fixes 16, breaks 11, p_holm = 1 (all models: 1)
- FOLIO / Haiku 4.5 / LLM-diag / semantic: fixes 26, breaks 10, p_holm = 0.159 (all models: 0.465)
- FOLIO / Qwen3.8 / DRAGO / E0: fixes 22, breaks 0, p_holm = n/a (all models: 2.86e-05)
- FOLIO / Qwen3.8 / DRAGO / semantic: fixes 14, breaks 0, p_holm = n/a (all models: 0.00696)
- FOLIO / Qwen3.8 / DRAGO (3 rounds) / E0: fixes 22, breaks 0, p_holm = n/a (all models: 2.86e-05)
- FOLIO / Qwen3.8 / DRAGO (3 rounds) / semantic: fixes 14, breaks 0, p_holm = n/a (all models: 0.00696)
- FOLIO / Qwen3.8 / LLM-diag / E0: fixes 34, breaks 25, p_holm = n/a (all models: 1)
- FOLIO / Qwen3.8 / LLM-diag / semantic: fixes 25, breaks 21, p_holm = n/a (all models: 1)
- FOLIO / Sonnet 4.6 / DRAGO / E0: fixes 9, breaks 3, p_holm = 0.876 (all models: 1)
- FOLIO / Sonnet 4.6 / DRAGO / semantic: fixes 9, breaks 1, p_holm = 0.279 (all models: 0.838)
- FOLIO / Sonnet 4.6 / LLM-diag / E0: fixes 15, breaks 23, p_holm = 1 (all models: 1)
- FOLIO / Sonnet 4.6 / LLM-diag / semantic: fixes 14, breaks 24, p_holm = 1 (all models: 1)
- ProverQA-hard / Gemma 4 / DRAGO / E0: fixes 10, breaks 0, p_holm = n/a (all models: 0.0859)
- ProverQA-hard / Gemma 4 / DRAGO / semantic: fixes 8, breaks 0, p_holm = n/a (all models: 0.344)
- ProverQA-hard / Gemma 4 / DRAGO (3 rounds) / E0: fixes 10, breaks 0, p_holm = n/a (all models: 0.0859)
- ProverQA-hard / Gemma 4 / DRAGO (3 rounds) / semantic: fixes 8, breaks 0, p_holm = n/a (all models: 0.344)
- ProverQA-hard / Gemma 4 / LLM-diag / E0: fixes 11, breaks 5, p_holm = n/a (all models: 1)
- ProverQA-hard / Gemma 4 / LLM-diag / semantic: fixes 8, breaks 4, p_holm = n/a (all models: 1)
- ProverQA-hard / GPT-5$^\S$ / DRAGO / E0: fixes 16, breaks 0, p_holm = n/a (all models: 0.00159)
- ProverQA-hard / GPT-5$^\S$ / DRAGO / semantic: fixes 10, breaks 0, p_holm = n/a (all models: 0.0977)
- ProverQA-hard / Haiku 4.5 / DRAGO / E0: fixes 17, breaks 1, p_holm = 0.00261 (all models: 0.0071)
- ProverQA-hard / Haiku 4.5 / DRAGO / semantic: fixes 11, breaks 1, p_holm = 0.102 (all models: 0.292)
- ProverQA-hard / Haiku 4.5 / LLM-diag / E0: fixes 11, breaks 33, p_holm = 0.0189 (all models: 0.0567)
- ProverQA-hard / Haiku 4.5 / LLM-diag / semantic: fixes 4, breaks 24, p_holm = 0.0036 (all models: 0.0099)
- ProverQA-hard / Qwen3.8 / DRAGO / E0: fixes 5, breaks 0, p_holm = n/a (all models: 1)
- ProverQA-hard / Qwen3.8 / DRAGO / semantic: fixes 5, breaks 0, p_holm = n/a (all models: 1)
- ProverQA-hard / Qwen3.8 / DRAGO (3 rounds) / E0: fixes 5, breaks 0, p_holm = n/a (all models: 1)
- ProverQA-hard / Qwen3.8 / DRAGO (3 rounds) / semantic: fixes 5, breaks 0, p_holm = n/a (all models: 1)
- ProverQA-hard / Qwen3.8 / LLM-diag / E0: fixes 10, breaks 44, p_holm = n/a (all models: 0.000193)
- ProverQA-hard / Qwen3.8 / LLM-diag / semantic: fixes 12, breaks 35, p_holm = n/a (all models: 0.0555)
- ProverQA-hard / Sonnet 4.6 / DRAGO / E0: fixes 14, breaks 2, p_holm = 0.0544 (all models: 0.163)
- ProverQA-hard / Sonnet 4.6 / DRAGO / semantic: fixes 9, breaks 2, p_holm = 0.785 (all models: 1)

## Semantic error detection and localization (not preregistered; decisions.md D19)
Signals read from the repair pipelines' own diagnostics on their initial artifact; no extra LLM call. Files: results/detection.csv, results/localization.csv, results/detection_artifacts.csv.
- Pooled over benchmarks and models, all artifacts:
  - DRAGO diagnostic operator: P 74.8, R 80.5, F1 77.5 (flag-all F1 66.4; n = 1200)
  - LLM self-review: P 68.9, R 66.6, F1 67.7 (flag-all F1 66.4; n = 1200)
  - COVER verifier (reference-informed): P 100.0, R 91.2, F1 95.4 (flag-all F1 81.7; n = 463)
- Pooled over benchmarks and models, answer-correct artifacts (spurious):
  - DRAGO diagnostic operator: P 33.3, R 56.6, F1 42.0 (flag-all F1 32.1; n = 747)
  - LLM self-review: P 17.9, R 27.3, F1 21.6 (flag-all F1 32.1; n = 747)
  - COVER verifier (reference-informed): P 100.0, R 47.2, F1 64.2 (flag-all F1 33.5; n = 179)
- Localization, DRAGO diagnostic operator: accuracy 0.0, precision 0.0 (n = 4; identifier-level, upper bound)
- Localization, LLM self-review: accuracy 100.0, precision 12.1 (n = 2; identifier-level, upper bound)
- Localization, COVER verifier (reference-informed): accuracy 85.7, precision 85.7 (n = 7; identifier-level, upper bound)
