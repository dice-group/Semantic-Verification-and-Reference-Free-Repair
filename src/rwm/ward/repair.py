"""WARD repair prompt: a localized patch driven by adjudicated witnesses (WARD.md §9.3.5). Reference-free."""
from __future__ import annotations

import difflib

from rwm.pipelines.prompts import CSP_SYSTEM, csp_user_prompt, extract_python
from rwm.llm.client import Request
from rwm.ward.adjudicate import format_assignment

TEMPLATE = """{problem}

Current candidate CPMpy program:
```python
{code}
```

The program was compared with independently written models of the same problem. On the concrete assignments below \
(values of the requested outputs) the models disagree, and each assignment was then checked directly against the \
problem statement:

{cases}

Fix the program so that it accepts every assignment judged VALID and rejects every assignment judged INVALID, \
because the statement says so. Make a minimal, localized edit: change only the constraints involved, or add at most \
one new constraint. Do not rewrite or reformat anything else, and do not add constraints that are not required by \
the statement (they could exclude valid solutions). Keep the output contract: define `model` and `outputs` (exactly \
the print-request keys), keep the `# Data` ... `# End of data` block, and keep the solve-and-print code.
Return the complete program in a single ```python code block."""


def case_text(i: int, values: dict, verdict: str, quote: str, accepted_by_program: bool, violated: list[str]) -> str:
    s = f"Case {i}.\nAssignment:\n{format_assignment(values)}\n"
    if verdict == "VALID":
        s += ("Verdict: VALID (it satisfies every requirement of the statement), but the current program REJECTS it.")
        if violated:
            s += "\nConstraints of the current program that reject it:\n" + "\n".join(f"  {v}" for v in violated[:6])
    else:
        s += (f"Verdict: INVALID, it violates this requirement of the statement: {quote or '(not quoted)'}\n"
              "but the current program ACCEPTS it.")
    return s


def repair_request(item: dict, code: str, cases: list[str], model: str, seed: int) -> Request:
    user = TEMPLATE.format(problem=csp_user_prompt(item), code=code,
                           cases="\n\n".join(cases))
    return Request(model, CSP_SYSTEM, (("user", user),), max_tokens=4096, seed=seed, tag="ward_repair")


def extract(text: str) -> str:
    return extract_python(text) if text else ""


def changed_lines(old: str, new: str) -> int:
    """Number of non-blank lines added or removed (patch size)."""
    a = [l.rstrip() for l in old.splitlines() if l.strip()]
    b = [l.rstrip() for l in new.splitlines() if l.strip()]
    return sum(1 for d in difflib.ndiff(a, b) if d[:2] in ("- ", "+ "))
