"""Single source of truth for the metric aliases used in results/*summary.md and README.md.

`glossary_md()` renders the definitions as a Markdown table; summaries embed it so every alias they print is defined
next to the numbers. README.md mirrors the full table (regenerate it with `python -m rwm.analysis.glossary`).
"""
from __future__ import annotations

# (alias, definition). Order = reading order of the summaries.
METRICS: list[tuple[str, str]] = [
    # ---- answer level
    ("Exec", "Executable rate: share of artifacts that run and yield a result. CSP: the program runs in the sandbox "
             "and defines `model` and `outputs`. FOL: Z3 parses the SMT-LIB2 script (label is not `parse_error`)."),
    ("E0", "Answer-level accuracy (the benchmarks' own criterion), share of all items. CSP: the reference model, with "
           "its output variables fixed to the candidate's returned values, is feasible, and for optimisation the "
           "candidate attains the reference optimum f*. An UNSAT or timed-out candidate is wrong unless the reference "
           "is UNSAT too. FOL: predicted label (True / False / Uncertain) equals the gold label."),
    ("answer-correct", "An artifact with E0 = correct."),
    # ---- semantic levels
    ("E2", "Feasible-set equivalence on the outputs: π(S_cand) = π(S_ref), where π projects onto the output keys "
           "(auxiliary variables existentially quantified). Checked in two directions, FP (a point in cand \\ ref) "
           "and FN (a point in ref \\ cand)."),
    ("E1", "Optimal-set equivalence (optimisation only): the projected sets of optimal solutions are equal."),
    ("E3", "Objective-order agreement (optional): no pair of reference-feasible points ordered differently by the two "
           "objectives. Always `bounded`."),
    ("Sem", "Semantic accuracy, share of all items that are answer-correct and semantically correct. CSP: relation "
            "`equivalent` (E2, and E1 for optimisation). FOL: probe-consistent theory. Inconclusive verdicts count as "
            "not semantic."),
    ("SCR", "Spurious Correctness Rate = P(not semantically correct | answer-correct) = n_spurious / (n_answer_correct "
            "- n_inconclusive), i.e. over decided verdicts."),
    ("SCR [lo, hi]", "Bounds on SCR: lo counts inconclusive verdicts as equivalent (n_spurious / n_answer_correct), "
                     "hi counts them as non-equivalent ((n_spurious + n_inconclusive) / n_answer_correct)."),
    ("95% CI", "Percentile bootstrap (1000 resamples, seed 2027) clustered by instance (all seeds of an instance move "
               "together)."),
    ("SCR_nc", "FOL noise-corrected SCR = max(0, (SCR - α) / (1 - α)), α = item-level false-alarm rate of the probe "
               "formalizer on gold FOLIO theories (`results/noise_floor_summary.json`)."),
    ("SCR_aud", "Audit-corrected SCR = SCR x share of `candidate_error` among the audited spurious cases of the "
                "benchmark (Phase 6, D20)."),
    ("Inc", "Share of inconclusive semantic verdicts among answer-correct artifacts."),
    ("evidence", "`certified` (complete enumeration / direct UNSAT proof, or a checkable non-equivalence witness), "
                 "`bounded` (enumeration hit the solution or time limit; all FOL probe verdicts), `inconclusive` "
                 "(solver timeout, no verdict)."),
    # ---- relation classes
    ("equivalent", "No FP and no FN witness (and E1 holds for optimisation)."),
    ("over_constrained", "FN only: S_cand is a strict subset of S_ref (the candidate excludes valid solutions)."),
    ("under_constrained", "FP only: S_cand is a strict superset of S_ref (the candidate admits invalid solutions)."),
    ("mixed", "Both FP and FN witnesses."),
    ("under_or_mixed / over_or_mixed", "FP (resp. FN) witness found, other direction undecided. Counted as not "
                                       "semantic."),
    ("objective_only", "E2 holds but E1 fails: same feasible set, different optimal solutions."),
    ("empty_candidate", "The candidate model is UNSAT while the reference is not."),
    ("probe_consistent / probe_inconsistent", "FOL: every conclusive probe (sibling conclusion or intermediate fact "
                                              "with a known gold label, formalized into the artifact's signature) "
                                              "gets its gold label / at least one does not."),
    ("domain_only / ordering_only", "CSP sensitivity flags. domain_only: the two models become E2-equivalent once "
                                    "both are restricted to the intersection of their declared output bounds (the "
                                    "difference is only a bound, often absent from the statement). ordering_only: "
                                    "every constraint violated by the witness is a symmetry-breaking ordering."),
    ("Prop. 1", "Proposition 1: under the answer criterion, every non-empty over-constrained satisfaction model is "
                "scored correct; reported as the share of answer-correct satisfaction artifacts that are "
                "over_constrained."),
    # ---- repair transitions (each repair pipeline vs its own zero-shot starting artifact)
    ("initial / final", "A repair record's starting artifact (the zero-shot artifact, same model and seed) and its "
                        "returned artifact."),
    ("changed", "Share of records whose final artifact differs from the initial one."),
    ("W2R true", "Answer wrong -> right, and the final artifact is semantically correct."),
    ("W2R spurious", "Answer wrong -> right, but the final artifact is not semantically correct."),
    ("W2R spurious share", "W2R spurious / (W2R true + W2R spurious)."),
    ("R2W", "Answer right -> wrong (the repair broke a correct answer)."),
    ("R2R still spurious / spurious->true / true->spurious", "Answer right before and after; semantic status "
                                                             "unchanged-wrong / fixed / broken."),
    ("ΔE0 / answer gain", "E0(final) - E0(initial), in percentage points (pp)."),
    ("Δsem / semantic gain", "Sem(final) - Sem(initial), in pp."),
    ("gap", "ΔE0 - Δsem, in pp, with a paired instance-clustered bootstrap 95% CI. gap > 0: the answer metric "
            "overstates the repair's real gain (H2)."),
    # ---- tests and rankings
    ("fixes / breaks (wins / losses)", "Exact McNemar on paired item-level correctness vs zero-shot: items correct "
                                       "only with the pipeline / only with zero-shot."),
    ("p, p_holm", "Exact two-sided binomial p-value on the discordant pairs; Holm-Bonferroni adjusted over the "
                  "stated family (preregistered models, all models, or Qwen only)."),
    ("Kendall τ", "Rank correlation between the pipeline x model rankings under E0 and under Sem (H3: τ < 1)."),
    # ---- other lenses
    ("hidden-only / E2-only / both", "DCP-Bench-Open multi-instance lens: answer-correct artifacts that fail a "
                                     "hidden data instance only / are E2 non-equivalent only / both."),
    ("P, R, F1 (detection)", "Precision, recall, F1 of a pipeline's own diagnostic (DRAGO operator, LLM "
                             "self-review, COVER verifier) on its initial artifact. Positive = not semantically "
                             "correct (answer-wrong included); in the answer-correct scope, positive = spurious. "
                             "Inconclusive verdicts excluded."),
    ("flag-all F1", "F1 of the trivial detector that flags every artifact = 2 * prevalence / (1 + prevalence)."),
    ("localization accuracy / precision", "CSP over-constrained or mixed true positives only. Accuracy: share whose "
                                          "diagnosis names at least one candidate constraint violated by the FN "
                                          "witness. Precision: mean share of named identifiers that are violated "
                                          "(identifier-level, upper bound)."),
    ("USD / item, calls / item", "Mean nominal API cost and number of LLM calls per item (self-hosted Qwen: 0 USD)."),
    # ---- markers
    ("† ($^\\dagger$)", "Reference-informed (COVER-TD: tests sampled from the reference)."),
    ("‡ ($^\\ddagger$)", "Oracle upper bound (COVER with an E2 verifier against the reference); harness check only."),
    ("§ ($^\\S$)", "Model added after the preregistration (GPT-5, D17); not used for hypothesis verdicts."),
]

QWEN_KEYS = ["Exec", "E0", "answer-correct", "E2", "E1", "Sem", "SCR", "SCR [lo, hi]", "95% CI", "Inc", "equivalent",
             "over_constrained", "under_constrained", "mixed", "under_or_mixed / over_or_mixed", "objective_only",
             "initial / final", "changed", "W2R true", "W2R spurious", "W2R spurious share", "R2W",
             "R2R still spurious / spurious->true / true->spurious", "ΔE0 / answer gain", "Δsem / semantic gain", "gap",
             "fixes / breaks (wins / losses)", "p, p_holm", "USD / item, calls / item", "† ($^\\dagger$)"]


def glossary_md(keys: list[str] | None = None, heading: str = "## Metric aliases") -> str:
    rows = [(a, d) for a, d in METRICS if keys is None or a in keys]
    out = [heading, "", "| Alias | Definition |", "|---|---|"]
    out += [f"| {a} | {d.replace('|', '/')} |" for a, d in rows]
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    print(glossary_md())
