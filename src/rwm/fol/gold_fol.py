"""Parser for FOLIO-style Unicode FOL (∀ ∃ ¬ ∧ ∨ → ↔ ⊕ = ≠) into an AST, rendered as SMT-LIB2 over one sort.

Used only for gold theories (noise-floor control): the gold FOL is never shown to a generator.
Precedence (loosest first): ↔, →(right-assoc), ∨/⊕, ∧, ¬/quantifiers. A quantifier binds the following unit
(parenthesised formula, atom, negation or nested quantifier).
"""
from __future__ import annotations

import re
from dataclasses import dataclass

TOK = re.compile(r"\s*(∀|∃|¬|∧|∨|→|↔|⊕|≠|=|\(|\)|,|[^\W\d][\w\-']*|\d+)")

BINARY = {"↔": 1, "→": 2, "∨": 3, "⊕": 3, "∧": 4}


@dataclass
class Node:
    op: str
    args: tuple = ()
    name: str = ""


class ParseError(ValueError):
    pass


def tokenize(s: str) -> list[str]:
    s = s.replace("​", "").strip()
    pos, toks = 0, []
    while pos < len(s):
        m = TOK.match(s, pos)
        if not m:
            raise ParseError(f"bad char at {pos}: {s[pos:pos + 10]!r}")
        toks.append(m.group(1))
        pos = m.end()
    return toks


class Parser:
    def __init__(self, s: str):
        self.t = tokenize(s)
        self.i = 0

    def peek(self):
        return self.t[self.i] if self.i < len(self.t) else None

    def eat(self, tok=None):
        cur = self.peek()
        if tok is not None and cur != tok:
            raise ParseError(f"expected {tok} got {cur} at {self.i}")
        self.i += 1
        return cur

    def parse(self) -> Node:
        n = self.formula(0)
        if self.peek() is not None:
            raise ParseError(f"trailing tokens: {self.t[self.i:]}")
        return n

    def formula(self, min_prec: int) -> Node:
        left = self.unary()
        while self.peek() in BINARY and BINARY[self.peek()] >= min_prec:
            op = self.eat()
            prec = BINARY[op]
            right = self.formula(prec if op == "→" else prec + 1)  # → is right-associative
            left = Node(op, (left, right))
        return left

    def unary(self) -> Node:
        tok = self.peek()
        if tok == "¬":
            self.eat()
            return Node("¬", (self.unary(),))
        if tok in ("∀", "∃"):
            self.eat()
            var = self.eat()
            # allow "∀x ∀y (...)" and "∀x y (...)"? only single var per quantifier in FOLIO
            return Node(tok, (self.unary(),), name=var)
        if tok == "(":
            self.eat("(")
            n = self.formula(0)
            self.eat(")")
            return n
        return self.atom()

    def term(self) -> Node:
        name = self.eat()
        if self.peek() == "(":  # function term (rare)
            self.eat("(")
            args = [self.term()]
            while self.peek() == ",":
                self.eat(",")
                args.append(self.term())
            self.eat(")")
            return Node("fn", tuple(args), name=name)
        return Node("term", name=name)

    def atom(self) -> Node:
        name = self.eat()
        if name is None or not re.match(r"[A-Za-z_0-9]", name):
            raise ParseError(f"unexpected token {name}")
        if self.peek() == "(":
            self.eat("(")
            args = [self.term()]
            while self.peek() == ",":
                self.eat(",")
                args.append(self.term())
            self.eat(")")
            node = Node("pred", tuple(args), name=name)
        else:
            node = Node("term", name=name)
        if self.peek() in ("=", "≠"):
            op = self.eat()
            rhs = self.term()
            lhs = node if node.op == "term" else node
            eq = Node("=", (lhs, rhs))
            return Node("¬", (eq,)) if op == "≠" else eq
        if node.op == "term":  # propositional constant
            return Node("pred", (), name=name)
        return node


def parse(s: str) -> Node:
    return Parser(s).parse()


def split_top_conjunction(n: Node) -> list[Node]:
    if n.op == "∧":
        return split_top_conjunction(n.args[0]) + split_top_conjunction(n.args[1])
    return [n]


def _sanitize(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9_]", "_", name)


class Signature:
    def __init__(self):
        self.preds: dict[str, int] = {}
        self.consts: set[str] = set()
        self.funcs: dict[str, int] = {}

    def smt_decls(self) -> str:
        out = ["(declare-sort Entity 0)"]
        out += [f"(declare-const {_sanitize(c)} Entity)" for c in sorted(self.consts)]
        out += [f"(declare-fun {_sanitize(f)} ({' '.join(['Entity'] * a)}) Entity)" for f, a in sorted(self.funcs.items())]
        out += [f"(declare-fun {_sanitize(p)} ({' '.join(['Entity'] * a)}) Bool)" for p, a in sorted(self.preds.items())]
        return "\n".join(out)


def to_smt(n: Node, sig: Signature, bound: tuple = ()) -> str:
    op = n.op
    if op == "pred":
        prev = sig.preds.setdefault(n.name, len(n.args))
        if prev != len(n.args):  # same name, different arity: disambiguate
            name = f"{n.name}_{len(n.args)}"
            sig.preds.setdefault(name, len(n.args))
        else:
            name = n.name
        if not n.args:
            return _sanitize(name)
        return f"({_sanitize(name)} {' '.join(to_smt(a, sig, bound) for a in n.args)})"
    if op == "term":
        if n.name in bound:
            return "v_" + _sanitize(n.name)
        sig.consts.add(n.name)
        return _sanitize(n.name)
    if op == "fn":
        sig.funcs.setdefault(n.name, len(n.args))
        return f"({_sanitize(n.name)} {' '.join(to_smt(a, sig, bound) for a in n.args)})"
    if op == "=":
        return f"(= {to_smt(n.args[0], sig, bound)} {to_smt(n.args[1], sig, bound)})"
    if op == "¬":
        return f"(not {to_smt(n.args[0], sig, bound)})"
    if op in ("∀", "∃"):
        q = "forall" if op == "∀" else "exists"
        return f"({q} ((v_{_sanitize(n.name)} Entity)) {to_smt(n.args[0], sig, bound + (n.name,))})"
    a, b = (to_smt(x, sig, bound) for x in n.args)
    return {"∧": f"(and {a} {b})", "∨": f"(or {a} {b})", "→": f"(=> {a} {b})", "↔": f"(= {a} {b})",
            "⊕": f"(xor {a} {b})"}[op]


def theory_script(premises_fol: list[str], conclusion_fol: str | None = None) -> str:
    """SMT-LIB2 script in the generation contract format: declarations, premise assertions, conclusion define-fun."""
    sig = Signature()
    asserts = [f"(assert {to_smt(parse(p), sig)})" for p in premises_fol]
    concl = f"(define-fun conclusion () Bool {to_smt(parse(conclusion_fol), sig)})" if conclusion_fol else ""
    return "\n".join([sig.smt_decls()] + asserts + ([concl] if concl else []))
