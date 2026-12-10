"""Hand-written theories for the FOL label function and the gold-FOL parser."""
import pytest

from rwm.fol.gold_fol import parse, theory_script
from rwm.fol.label import label_script
from rwm.fol.smt import extract_smt, split_artifact

DECL = """(declare-sort Entity 0)
(declare-const tom Entity)
(declare-fun Cat (Entity) Bool)
(declare-fun Animal (Entity) Bool)
(declare-fun Dog (Entity) Bool)
"""


def script(premises, conclusion):
    return DECL + "".join(f"(assert {p})\n" for p in premises) + f"(define-fun conclusion () Bool {conclusion})\n"


@pytest.mark.parametrize("premises,conclusion,expected", [
    (["(forall ((x Entity)) (=> (Cat x) (Animal x)))", "(Cat tom)"], "(Animal tom)", "True"),
    (["(forall ((x Entity)) (=> (Cat x) (not (Dog x))))", "(Cat tom)"], "(Dog tom)", "False"),
    (["(forall ((x Entity)) (=> (Cat x) (Animal x)))"], "(Animal tom)", "Uncertain"),
    (["(Cat tom)", "(not (Cat tom))"], "(Dog tom)", "inconsistent"),
    (["(or (Cat tom) (Dog tom))", "(not (Dog tom))"], "(Cat tom)", "True"),
    (["(xor (Cat tom) (Dog tom))", "(Cat tom)"], "(Dog tom)", "False"),
    (["(exists ((x Entity)) (Cat x))"], "(Cat tom)", "Uncertain"),
])
def test_labels(premises, conclusion, expected):
    assert label_script(script(premises, conclusion))["label"] == expected


def test_parse_error():
    assert label_script("(assert (Cat tom)")["label"] == "parse_error"


def test_missing_conclusion():
    assert label_script(DECL + "(assert (Cat tom))")["label"] == "parse_error"


def test_probe_formula_override():
    s = script(["(forall ((x Entity)) (=> (Cat x) (Animal x)))", "(Cat tom)"], "(Dog tom)")
    assert label_script(s)["label"] == "Uncertain"
    assert label_script(s, "(Animal tom)")["label"] == "True"
    assert label_script(s, "(not (Animal tom))")["label"] == "False"


def test_split_and_forbidden():
    s = "```smt2\n" + script(["(Cat tom)"], "(Cat tom)") + "(check-sat)\n```"
    parts = split_artifact(extract_smt(s))
    assert len(parts["asserts"]) == 1 and parts["conclusion"] and parts["forbidden"] == ["(check-sat)"]


@pytest.mark.parametrize("fol,expected", [
    ("∀x (Cat(x) → Animal(x)) ∧ Cat(tom)", "True"),
    ("∀x (Cat(x) ∧ Dog(x) → ¬Animal(x)) ∧ Cat(tom) ∧ Dog(tom)", "False"),
    ("Cat(tom) ⊕ Dog(tom)", "Uncertain"),
    ("∃x (Animal(x) ∧ x = tom)", "True"),
    ("∀x (Cat(x) → Animal(x) ∨ Dog(x)) ∧ Cat(tom) ∧ ¬Dog(tom)", "True"),
])
def test_gold_parser(fol, expected):
    assert label_script(theory_script([fol], "Animal(tom)"))["label"] == expected


def test_precedence():
    n = parse("A(x) ∧ B(x) → C(x) ∨ D(x)")
    assert n.op == "→" and n.args[0].op == "∧" and n.args[1].op == "∨"
    n = parse("A(a) → B(a) → C(a)")
    assert n.op == "→" and n.args[1].op == "→"
