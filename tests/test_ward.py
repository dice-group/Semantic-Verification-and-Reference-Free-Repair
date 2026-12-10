"""WARD tests: no reference access (§9.1), acceptance properties P1-P4 (§9.3.6), noisy-adjudicator violation rate."""
from __future__ import annotations

import ast
import itertools
import random
from pathlib import Path

import pytest

from rwm.ward.acceptance import Facts, decide, violations

WARD_DIR = Path(__file__).resolve().parents[1] / "src" / "rwm" / "ward"
FORBIDDEN_MODULES = ("rwm.csp.evaluate", "rwm.csp.extract_ref", "rwm.csp.loader", "rwm.csp.answer_check",
                     "rwm.fol.loader", "rwm.fol.gold_fol", "rwm.analysis", "rwm.audit", "rwm.pilot9a")
FORBIDDEN_TOKENS = ("refs.jsonl", "ref_source", "ref_code", "ref_optimum", "references(", "ref_outputs_manual")


def test_ward_never_imports_reference_code():
    for path in WARD_DIR.glob("*.py"):
        tree = ast.parse(path.read_text())
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module] + [f"{node.module}.{a.name}" for a in node.names]
            for n in names:
                assert not n.startswith(FORBIDDEN_MODULES), f"{path.name} imports {n}"
        text = path.read_text()
        for tok in FORBIDDEN_TOKENS:
            assert tok not in text, f"{path.name} mentions {tok}"


def test_public_item_drops_reference_fields():
    from rwm.ward.loop import public
    item = {"benchmark": "b", "instance_id": "i", "description": "d", "data_code": "", "print_keys": ["x"],
            "ref_source": "SECRET", "instances": [], "is_opt": False}
    assert "SECRET" not in repr(public(item))


# ------------------------------------------------------------------------------------- synthetic set semantics
# Models are finite sets of projected points over a small universe; this isolates the decision logic from solvers.

U = [(a, b) for a in range(4) for b in range(4)]


def facts(ref: set, old: set, new: set, A: list, N: list, adjudicate) -> Facts:
    rem, add = old - new, new - old
    f = Facts(well_formed=bool(new), A=A, N=N, in_old={p: p in old for p in A + N},
              in_new={p: p in new for p in A + N}, rem_nonempty=bool(rem), add_nonempty=bool(add))
    f.collateral_rem = [adjudicate(p) for p in sorted(rem - set(N))[:3]]
    f.collateral_add = [adjudicate(p) for p in sorted(add - set(A))[:3]]
    return f


def truth(ref):
    return lambda p: "VALID" if p in ref else "INVALID"


def test_p1_reference_is_consistent_with_correct_adjudication():
    rng = random.Random(0)
    for _ in range(200):
        ref = set(rng.sample(U, rng.randint(1, 10)))
        pts = rng.sample(U, 6)
        A = [p for p in pts if p in ref]
        N = [p for p in pts if p not in ref]
        assert violations(A, N, {p: p in ref for p in A + N}) == 0


def test_p2_termination_violations_strictly_decrease():
    rng = random.Random(1)
    for _ in range(100):
        ref = set(rng.sample(U, 6))
        A = [p for p in U if p in ref][:3]
        N = [p for p in U if p not in ref][:3]
        cur = set(rng.sample(U, 6))
        budget = violations(A, N, {p: p in cur for p in A + N})
        accepted = 0
        for _ in range(1000):  # adversarial patch sequence
            new = set(rng.sample(U, rng.randint(1, 10)))
            ok, _ = decide(facts(ref, cur, new, A, N, truth(ref)))
            if ok:
                before = violations(A, N, {p: p in cur for p in A + N})
                after = violations(A, N, {p: p in new for p in A + N})
                assert after < before
                cur, accepted = new, accepted + 1
        # each acceptance lowers a non-negative integer, so at most `budget` patches are ever accepted
        assert accepted <= budget


def test_p3_pure_over_constraining_edit_is_rejected():
    # COVER nurse example in miniature: valid rosters = ref; the patch removes valid days only.
    ref = {(0, 1), (1, 2), (2, 3), (3, 0)}
    old = set(ref)
    new = {(0, 1), (1, 2)}  # Rem = {(2,3),(3,0)} subset of ref, Add = {}
    A, N = [(0, 1)], [(0, 0)]
    f = facts(ref, old, new, A, N, truth(ref))
    assert decide(f, collateral=False) == (False, "progress") or decide(f, collateral=False)[0] is False
    # even when the patch also fixes a violated witness, exclusion of valid points only is unjustified
    old2 = set(ref) | {(0, 0)}
    new2 = {(0, 1), (1, 2), (0, 0)}
    f2 = facts(ref, old2, new2, A, [(3, 3)], truth(ref))
    ok, why = decide(f2, collateral=False)
    assert not ok


@pytest.mark.parametrize("seed", range(50))
def test_p3_random(seed):
    rng = random.Random(seed)
    ref = set(rng.sample(U, 8))
    old = set(ref) | set(rng.sample([p for p in U if p not in ref], 2))
    N = [p for p in old - ref][:1]
    A = [p for p in ref][:2]
    new = old - set(rng.sample(sorted(ref - set(A)), 2))  # removes valid points only (N point stays)
    ok, why = decide(facts(ref, old, new, A, N, truth(ref)), collateral=False)
    assert not ok


@pytest.mark.parametrize("seed", range(50))
def test_p4_pure_under_constraining_edit_is_rejected(seed):
    rng = random.Random(100 + seed)
    ref = set(rng.sample(U, 6))
    missing = sorted(ref)[:2]
    old = ref - set(missing)
    A = sorted(old)[:2]
    N = [p for p in U if p not in ref][:2]
    new = old | set(rng.sample([p for p in U if p not in ref and p not in N], 2))  # adds invalid points only
    ok, why = decide(facts(ref, old, new, A, N, truth(ref)), collateral=False)
    assert not ok


def test_correct_repair_is_accepted():
    ref = {(0, 1), (1, 2), (2, 3)}
    old = {(0, 1), (1, 2), (3, 3)}          # misses (2,3), accepts invalid (3,3)
    A, N = [(2, 3)], [(3, 3)]
    ok, why = decide(facts(ref, old, set(ref), A, N, truth(ref)))
    assert ok, why


def test_noisy_adjudicator_violation_rate():
    """With 10% label noise, measure how often an over-/under-constraining edit is accepted (reported, bounded)."""
    rng = random.Random(7)
    bad_accepts, n = 0, 0
    for _ in range(2000):
        ref = set(rng.sample(U, 7))
        old = set(rng.sample(U, 7))
        noisy = lambda p: ("INVALID" if p in ref else "VALID") if rng.random() < 0.1 else (
            "VALID" if p in ref else "INVALID")
        pts = rng.sample(U, 4)
        A = [p for p in pts if noisy(p) == "VALID"]
        N = [p for p in pts if p not in A]
        new = old - set(rng.sample(sorted(old & ref), min(2, len(old & ref))))  # pure over-constraint
        if new == old:
            continue
        n += 1
        bad_accepts += decide(facts(ref, old, new, A, N, noisy))[0]
    rate = bad_accepts / n
    print(f"noisy adjudicator (p=0.1): pure over-constraining edits accepted {rate:.3%} of {n}")
    assert rate < 0.05
