"""Synthetic equivalence pairs for the CSP checker (E0, E2, E1, E3, relation classes, evidence)."""
import textwrap

import pytest

from rwm.sandbox.run_python import run_job

CFG = {"timeout_s": 20, "enum_solution_limit": 5000, "enum_timeout_s": 60}
H = "import cpmpy as cp\n"


def prog(body: str) -> str:
    return H + textwrap.dedent(body)


def evaluate(ref: str, cand: str, keys, force_enum=False):
    info = run_job("rwm.csp.worker:check_reference", {"code": ref, "keys": keys, "timeout": 60}, 120)
    assert info.get("ok"), info
    res = run_job("rwm.csp.worker:evaluate", {"cand_code": cand, "ref_code": ref, "keys": keys,
                                              "ref_optimum": info["optimum"], "semantic": True,
                                              "force_semantic": True, "force_enum": force_enum, "cfg": CFG}, 600)
    assert "sandbox_error" not in res, res
    return info, res


# --- satisfaction references -------------------------------------------------------------------------------
REF_DIGITS = prog("""
    x = cp.intvar(0, 4, shape=3, name="x")
    model = cp.Model(cp.AllDifferent(x), x[0] + x[1] + x[2] == 6)
    outputs = {"x": x}
""")

REF_NURSE = prog("""
    # 2 nurses x 3 days x 2 shifts; each nurse at most one shift PER DAY; each shift staffed by exactly one nurse
    w = cp.boolvar(shape=(2, 3, 2), name="w")
    model = cp.Model()
    for n in range(2):
        for d in range(3):
            model += cp.sum(w[n, d, :]) <= 1
    for d in range(3):
        for s in range(2):
            model += cp.sum(w[:, d, s]) == 1
    outputs = {"w": w}
""")

REF_AUX = prog("""
    # outputs are the start times; an auxiliary end-time variable links them
    s = cp.intvar(0, 6, shape=2, name="s")
    e = cp.intvar(0, 9, name="e")
    model = cp.Model(e == s[0] + 3, s[1] >= e)
    outputs = {"s": s}
""")

CASES = [
    # (name, ref, cand, keys, expected relation, extra checks)
    ("identical_renamed_aux", REF_DIGITS, prog("""
        y = cp.intvar(0, 4, shape=3, name="digits")
        tmp = cp.intvar(0, 12, name="total")
        model = cp.Model(cp.AllDifferent(y), tmp == cp.sum(y), tmp == 6)
        outputs = {"x": y}
    """), ["x"], "equivalent", {}),
    ("redundant_constraint", REF_DIGITS, prog("""
        x = cp.intvar(0, 4, shape=3, name="x")
        model = cp.Model(cp.AllDifferent(x), cp.sum(x) == 6, x[0] <= 4, cp.max(x) >= 2)
        outputs = {"x": x}
    """), ["x"], "equivalent", {}),
    ("dropped_constraint", REF_DIGITS, prog("""
        x = cp.intvar(0, 4, shape=3, name="x")
        model = cp.Model(cp.sum(x) == 6)
        outputs = {"x": x}
    """), ["x"], "under_constrained", {}),
    ("added_constraint", REF_DIGITS, prog("""
        x = cp.intvar(0, 4, shape=3, name="x")
        model = cp.Model(cp.AllDifferent(x), cp.sum(x) == 6, x[0] < x[1])
        outputs = {"x": x}
    """), ["x"], "over_constrained", {"e0": True}),
    ("nurse_scope_error", REF_NURSE, prog("""
        w = cp.boolvar(shape=(2, 3, 2), name="w")
        model = cp.Model()
        for n in range(2):
            model += cp.sum(w[n]) <= 3          # scope error: at most 3 shifts over the horizon
        for d in range(3):
            for s in range(2):
                model += cp.sum(w[:, d, s]) == 1
        outputs = {"w": w}
    """), ["w"], "under_constrained", {}),
    ("nurse_global_instead_of_per_day", REF_NURSE, prog("""
        w = cp.boolvar(shape=(2, 3, 2), name="w")
        model = cp.Model()
        for n in range(2):
            model += cp.sum(w[n, :, 0]) <= 2     # extra restriction: excludes rosters giving one nurse all shift 0
            for d in range(3):
                model += cp.sum(w[n, d, :]) <= 1
        for d in range(3):
            for s in range(2):
                model += cp.sum(w[:, d, s]) == 1
        outputs = {"w": w}
    """), ["w"], "over_constrained", {}),
    ("boundary_strict", prog("""
        x = cp.intvar(0, 9, name="x")
        y = cp.intvar(0, 9, name="y")
        model = cp.Model(x + y >= 10, x >= 3)
        outputs = {"x": x, "y": y}
    """), prog("""
        x = cp.intvar(0, 9, name="x")
        y = cp.intvar(0, 9, name="y")
        model = cp.Model(x + y >= 10, x > 3)
        outputs = {"x": x, "y": y}
    """), ["x", "y"], "over_constrained", {}),
    ("alldifferent_pairwise", REF_DIGITS, prog("""
        x = cp.intvar(0, 4, shape=3, name="x")
        model = cp.Model([x[i] != x[j] for i in range(3) for j in range(i + 1, 3)], cp.sum(x) == 6)
        outputs = {"x": x}
    """), ["x"], "equivalent", {}),
    ("alldifferent_except0", prog("""
        x = cp.intvar(0, 4, shape=3, name="x")
        model = cp.Model(cp.AllDifferent(x), cp.sum(x) == 4)
        outputs = {"x": x}
    """), prog("""
        x = cp.intvar(0, 4, shape=3, name="x")
        model = cp.Model(cp.AllDifferentExcept0(x), cp.sum(x) == 4)
        outputs = {"x": x}
    """), ["x"], "under_constrained", {}),
    ("mixed_direct", REF_DIGITS, prog("""
        x = cp.intvar(0, 4, shape=3, name="x")
        model = cp.Model(cp.AllDifferent(x), cp.sum(x) == 7)
        outputs = {"x": x}
    """), ["x"], "mixed", {"e0": False}),
    ("domain_witness", prog("""
        x = cp.intvar(0, 5, name="x")
        model = cp.Model(x >= 1)
        outputs = {"x": x}
    """), prog("""
        x = cp.intvar(0, 10, name="x")
        model = cp.Model(x >= 1)
        outputs = {"x": x}
    """), ["x"], "under_constrained", {}),
    ("unsat_candidate", REF_DIGITS, prog("""
        x = cp.intvar(0, 4, shape=3, name="x")
        model = cp.Model(cp.AllDifferent(x), cp.sum(x) == 20)
        outputs = {"x": x}
    """), ["x"], "empty_candidate", {"e0": False}),
    ("aux_reference_equivalent_enum", REF_AUX, prog("""
        s = cp.intvar(0, 6, shape=2, name="start")
        model = cp.Model(s[1] >= s[0] + 3)
        outputs = {"s": s}
    """), ["s"], "equivalent", {"fp_mode": "enumeration"}),
    ("aux_both_under", REF_AUX, prog("""
        s = cp.intvar(0, 6, shape=2, name="start")
        d = cp.intvar(0, 9, name="dur")
        model = cp.Model(d == 2, s[1] >= s[0] + d)
        outputs = {"s": s}
    """), ["s"], "under_constrained", {}),
    ("forced_enumeration_equivalent", REF_DIGITS, prog("""
        x = cp.intvar(0, 4, shape=3, name="x")
        model = cp.Model(cp.AllDifferent(x), cp.sum(x) == 6)
        outputs = {"x": x}
    """), ["x"], "equivalent", {"force_enum": True, "fp_mode": "enumeration"}),
    ("bool_vs_int_outputs", prog("""
        b = cp.boolvar(shape=3, name="b")
        model = cp.Model(cp.sum(b) == 2)
        outputs = {"b": b}
    """), prog("""
        b = cp.intvar(0, 1, shape=3, name="b")
        model = cp.Model(cp.Count(b, 1) == 2)
        outputs = {"b": b}
    """), ["b"], "equivalent", {}),
    ("exactly_vs_atleast", prog("""
        b = cp.boolvar(shape=4, name="b")
        model = cp.Model(cp.sum(b) == 2)
        outputs = {"b": b}
    """), prog("""
        b = cp.boolvar(shape=4, name="b")
        model = cp.Model(cp.sum(b) >= 2)
        outputs = {"b": b}
    """), ["b"], "under_constrained", {}),
    ("constant_output", prog("""
        x = cp.intvar(0, 9, name="x")
        y = cp.intvar(0, 9, name="y")
        model = cp.Model(x == 4, y >= x)
        outputs = {"x": x, "y": y}
    """), prog("""
        y = cp.intvar(0, 9, name="y")
        model = cp.Model(y >= 4)
        outputs = {"x": 4, "y": y}
    """), ["x", "y"], "equivalent", {}),
    ("transposed_matrix", prog("""
        m = cp.intvar(0, 2, shape=(2, 2), name="m")
        model = cp.Model(m[0, 1] == 2, m[1, 0] == 0)
        outputs = {"m": m}
    """), prog("""
        m = cp.intvar(0, 2, shape=(2, 2), name="m")
        model = cp.Model(m[1, 0] == 2, m[0, 1] == 0)
        outputs = {"m": m}
    """), ["m"], "mixed", {"e0": False}),
    ("over_constrained_satisfaction_scored_correct", prog("""
        q = cp.intvar(0, 3, shape=4, name="q")
        model = cp.Model(cp.AllDifferent(q),
                         cp.AllDifferent([q[i] + i for i in range(4)]),
                         cp.AllDifferent([q[i] - i for i in range(4)]))
        outputs = {"q": q}
    """), prog("""
        q = cp.intvar(0, 3, shape=4, name="q")
        model = cp.Model(cp.AllDifferent(q),
                         cp.AllDifferent([q[i] + i for i in range(4)]),
                         cp.AllDifferent([q[i] - i for i in range(4)]), q[0] == 1)
        outputs = {"q": q}
    """), ["q"], "over_constrained", {"e0": True}),
]

# --- optimisation references -------------------------------------------------------------------------------
REF_OPT = prog("""
    x = cp.intvar(0, 3, name="x")
    y = cp.intvar(0, 3, name="y")
    model = cp.Model(x + y >= 2)
    model.minimize(x + y)
    outputs = {"x": x, "y": y}
""")

OPT_CASES = [
    ("opt_identical", REF_OPT, prog("""
        a = cp.intvar(0, 3, name="a")
        b = cp.intvar(0, 3, name="b")
        model = cp.Model(a + b >= 2)
        model.minimize(b + a)
        outputs = {"x": a, "y": b}
    """), ["x", "y"], "equivalent", {"e1": True}),
    ("opt_wrong_sense", REF_OPT, prog("""
        x = cp.intvar(0, 3, name="x")
        y = cp.intvar(0, 3, name="y")
        model = cp.Model(x + y >= 2)
        model.maximize(x + y)
        outputs = {"x": x, "y": y}
    """), ["x", "y"], "objective_only", {"e1": False, "e0": False}),
    ("opt_same_optimum_different_objective", REF_OPT, prog("""
        x = cp.intvar(0, 3, name="x")
        y = cp.intvar(0, 3, name="y")
        model = cp.Model(x + y >= 2)
        model.minimize((x + y != 2) * (10 - x - y))
        outputs = {"x": x, "y": y}
    """), ["x", "y"], "equivalent", {"e1": True, "e3": True}),
    ("opt_over_constrained_keeps_optimum", REF_OPT, prog("""
        x = cp.intvar(0, 2, name="x")
        y = cp.intvar(0, 3, name="y")
        model = cp.Model(x + y >= 2)
        model.minimize(x + y)
        outputs = {"x": x, "y": y}
    """), ["x", "y"], "over_constrained", {"e1": True, "e0": True}),
    ("opt_missing_objective", REF_OPT, prog("""
        x = cp.intvar(0, 3, name="x")
        y = cp.intvar(0, 3, name="y")
        model = cp.Model(x + y >= 2)
        outputs = {"x": x, "y": y}
    """), ["x", "y"], "objective_only", {"e1": False}),
]


@pytest.mark.parametrize("name,ref,cand,keys,expected,extra", CASES + OPT_CASES, ids=[c[0] for c in CASES + OPT_CASES])
def test_pair(name, ref, cand, keys, expected, extra):
    info, res = evaluate(ref, cand, keys, force_enum=extra.get("force_enum", False))
    assert res["executable"], res
    if "e0" in extra:
        assert res["e0"]["correct"] is extra["e0"], res["e0"]
    sem = res["semantic"]
    assert sem["relation"] == expected, sem
    if expected != "inconclusive":
        assert sem["evidence"] == "certified", sem
    if "e1" in extra:
        assert sem.get("e1") is extra["e1"], sem
    if "e3" in extra:
        assert sem["e3"]["found"] is extra["e3"], sem
    if "fp_mode" in extra:
        assert sem["fp"]["mode"] == extra["fp_mode"], sem
    if sem["relation"] in ("under_constrained", "mixed"):
        assert sem["fp"]["witness"] is not None and sem.get("fp_violated"), sem
        assert not any("failed" in v for v in sem["fp_violated"]), sem
    if sem["relation"] in ("over_constrained", "mixed"):
        assert sem["fn"]["witness"] is not None and sem.get("fn_violated"), sem
        assert not any("failed" in v for v in sem["fn_violated"]), sem


def test_wrong_shape_is_answer_wrong():
    ref = REF_DIGITS
    cand = prog("""
        x = cp.intvar(0, 4, shape=4, name="x")
        model = cp.Model(cp.AllDifferent(x))
        outputs = {"x": x}
    """)
    _, res = evaluate(ref, cand, ["x"])
    assert res["e0"]["correct"] is False and res["e0"]["reason"].startswith("wrong_shape")


def test_runtime_error_not_executable():
    _, res = evaluate(REF_DIGITS, H + "raise ValueError('boom')\n", ["x"])
    assert res["executable"] is False and res["e0"]["correct"] is False


def test_projection_ignores_unrequested_reference_outputs():
    """Regression: a reference output outside the requested keys is an auxiliary of the projection (D10 cases)."""
    ref = prog("""
        x = cp.boolvar(shape=3, name="x")
        z = cp.intvar(0, 10, name="z")
        model = cp.Model(z == cp.sum(x), cp.sum(x) <= 2)
        model.maximize(z)
        outputs = {"x": x, "z": z}
    """)
    cand = prog("""
        x = cp.boolvar(shape=3, name="x")
        model = cp.Model(cp.sum(x) <= 2)
        model.maximize(cp.sum(x))
        outputs = {"x": x}
    """)
    info = run_job("rwm.csp.worker:check_reference", {"code": ref, "keys": ["x", "z"], "timeout": 60}, 120)
    res = run_job("rwm.csp.worker:evaluate", {"cand_code": cand, "ref_code": ref, "keys": ["x"],
                                              "ref_optimum": info["optimum"], "semantic": True,
                                              "force_semantic": True, "cfg": CFG}, 600)
    assert res["semantic"]["relation"] == "equivalent", res["semantic"]
