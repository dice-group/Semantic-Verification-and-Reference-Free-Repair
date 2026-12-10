"""WARD adjudicator prompts: local questions about concrete assignments, answered by an LLM. Reference-free.

The adjudicator sees only whitelisted problem fields (NL description incl. print request, default instance data),
the assignment(s) and, for prompt variant P3, the constraint-violation explanations produced by the candidates.
It never sees code or the reference.
"""
from __future__ import annotations

import re

from rwm.llm.client import Request

ADJ_WHITELIST = ("description", "data_code")

SYSTEM = ("You are a meticulous expert in combinatorial problems and constraint modelling. You check concrete "
          "assignments against natural-language problem statements.")

_VALIDITY_TASK = """Is this assignment a valid solution of the problem, i.e. does it satisfy every requirement of the \
statement (ignore any optimisation objective: only feasibility matters)? Do not judge whether it is optimal."""

_ANSWER_FORMAT = """End your answer with exactly these two lines:
VERDICT: VALID or INVALID or UNSURE
REQUIREMENT: <if INVALID, quote the violated requirement from the statement; otherwise "none">"""

_CHECKLIST = """Before answering, write a numbered checklist with one line per requirement of the statement \
(constraints, domains, counts, bounds, linking conditions), and mark each line SATISFIED or VIOLATED for this \
assignment, with a short justification computed from the values."""

_PAIR_TASK = """Two assignments, Y1 and Y2, are given. Assume both are feasible. According to the statement's \
optimisation objective, which one is better, or are they equally good?"""

_PAIR_FORMAT = """End your answer with exactly this line:
VERDICT: Y1 or Y2 or EQUAL or UNSURE"""


def statement(item: dict) -> str:
    item = {k: item[k] for k in ADJ_WHITELIST}
    s = "### Problem statement\n" + item["description"].strip()
    if item["data_code"].strip():
        s += "\n\n### Input data\n" + item["data_code"].strip()
    return s


def _fmt_value(v, indent: str = "") -> str:
    if not isinstance(v, list):
        return str(v)
    if all(not isinstance(e, list) for e in v):
        return "[" + ", ".join(str(e) for e in v) + "]"
    if all(isinstance(e, list) and all(not isinstance(x, list) for x in e) for e in v):
        width = max((len(str(x)) for e in v for x in e), default=1)
        rows = [indent + f"  row {i}: " + " ".join(str(x).rjust(width) for x in e) for i, e in enumerate(v)]
        return "(table, rows indexed from 0)\n" + "\n".join(rows)
    return "[" + ", ".join(_fmt_value(e) for e in v) + "]"


def format_assignment(values: dict) -> str:
    return "\n".join(f"- {k} = {_fmt_value(v)}" for k, v in values.items())


def validity_prompt(item: dict, values: dict, variant: str = "P1", explanations: list[str] | None = None) -> str:
    parts = [statement(item), "### Assignment (values of the requested outputs)\n" + format_assignment(values),
             "### Question\n" + _VALIDITY_TASK]
    if variant == "P2":
        parts.append(_CHECKLIST)
    if variant == "P3":
        exp = "\n".join(f"- {e}" for e in (explanations or [])) or "- (none reported)"
        parts.append("### Hints from two automatically generated models of this problem\n"
                     "One model accepts this assignment; the other rejects it because it violates these of its "
                     "constraints (written in CPMpy syntax; the models may be wrong):\n" + exp)
    parts.append(_ANSWER_FORMAT)
    return "\n\n".join(parts)


def pairwise_prompt(item: dict, y1: dict, y2: dict, variant: str = "P1") -> str:
    parts = [statement(item), "### Y1\n" + format_assignment(y1), "### Y2\n" + format_assignment(y2),
             "### Question\n" + _PAIR_TASK]
    if variant == "P2":
        parts.append("Before answering, state the objective function from the statement and compute its value for "
                     "Y1 and for Y2 step by step.")
    parts.append(_PAIR_FORMAT)
    return "\n\n".join(parts)


def request(model: str, user: str, seed: int, tag: str, max_tokens: int = 1500) -> Request:
    return Request(model, SYSTEM, (("user", user),), max_tokens=max_tokens, seed=seed, tag=tag)


def parse_validity(text: str) -> tuple[str, str]:
    m = re.findall(r"VERDICT:\s*\**\s*(VALID|INVALID|UNSURE)", text or "", re.I)
    v = m[-1].upper() if m else "UNSURE"
    q = re.findall(r"REQUIREMENT:\s*(.+)", text or "")
    return v, (q[-1].strip() if q else "")


def parse_pairwise(text: str) -> str:
    m = re.findall(r"VERDICT:\s*\**\s*(Y1|Y2|EQUAL|UNSURE)", text or "", re.I)
    return m[-1].upper() if m else "UNSURE"


def majority(votes: list[str], abstain: str = "UNSURE") -> tuple[str, float]:
    """Majority label over votes; no strict majority or an UNSURE majority -> ABSTAIN. Returns (label, share)."""
    from collections import Counter
    if not votes:
        return "ABSTAIN", 0.0
    lab, n = Counter(votes).most_common(1)[0]
    if n * 2 <= len(votes) or lab == abstain:
        return "ABSTAIN", n / len(votes)
    return lab, n / len(votes)
