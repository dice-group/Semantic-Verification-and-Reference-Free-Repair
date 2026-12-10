"""Prompt builders. They accept ONLY whitelisted fields (no reference model, gold FOL or gold label).

CSP whitelist: description (incl. print request), data_code (default instance data).
FOL whitelist: premises (NL), conclusion (NL).
"""
from __future__ import annotations

import re

from rwm.pipelines.prompts.cpbench_cpmpy_prompt import CPMPY_SYS_PROMPT_LVL_3

CSP_WHITELIST = ("description", "data_code")
FOL_WHITELIST = ("premises", "conclusion")

CSP_SYSTEM = CPMPY_SYS_PROMPT_LVL_3

OUTPUT_CONTRACT = """
### Additional requirement (evaluation harness)
In addition to the instructions above, your program must define, at module level:
- `model`: the `cp.Model` containing all constraints (and the objective, if any);
- `outputs`: a dict whose keys are exactly the keys requested in the print statement and whose values are the CPMpy
  decision variables, variable arrays or CPMpy expressions whose values you print, e.g.
  `outputs = {"apples": apples, "cost": cost, "total_cost": total_cost_expr}`.
If input data is given, copy it into your program between a line `# Data` and a line `# End of data`, one assignment
per data item, keeping the given names. The evaluation harness solves `model` itself and reads `outputs`.
"""


def csp_user_prompt(item: dict) -> str:
    """CP-Bench user prompt (description + input data) followed by the fixed output contract."""
    item = {k: item[k] for k in CSP_WHITELIST}
    prompt = item["description"]
    if item["data_code"].strip():
        prompt += f"\n### Input data: \n{item['data_code']}\n### End of input data\n"
    return prompt + "\n" + OUTPUT_CONTRACT


FOL_SYSTEM = """You are an expert in first-order logic and in the SMT-LIB 2 language. You translate natural-language \
reasoning problems into SMT-LIB 2 scripts that are checked with the Z3 solver."""

FOL_CONTRACT = """Write an SMT-LIB 2 script that formalizes the premises and the conclusion, following this contract:
1. Declare exactly one uninterpreted sort: `(declare-sort Entity 0)`. Every individual is a constant of sort Entity
   (`declare-const`), and every property or relation is a predicate over Entity (`(declare-fun P (Entity) Bool)`,
   `(declare-fun R (Entity Entity) Bool)`, ...). Do not use other sorts, integers or datatypes.
2. Formalize every premise with `(assert ...)` (one or more assertions per premise sentence, in order). Never assert
   the conclusion.
3. Define the conclusion once, with the same symbols, as `(define-fun conclusion () Bool <formula>)`.
4. Do not include solver commands (`check-sat`, `get-model`, `push`, `pop`, `set-option`, `set-logic`, `exit`).
5. Formalize the meaning of each sentence faithfully (quantifiers, negations, exclusive vs inclusive "or").
Return only the script, in a single ```smt2 code block."""


def fol_user_prompt(item: dict) -> str:
    item = {k: item[k] for k in FOL_WHITELIST}
    return f"Premises:\n{item['premises']}\n\nConclusion:\n{item['conclusion']}\n\n{FOL_CONTRACT}"


def extract_python(text: str) -> str:
    blocks = re.findall(r"```(?:python|py)?\s*\n(.*?)```", text, re.DOTALL)
    if blocks:
        return max(blocks, key=len).strip() if len(blocks) > 1 and not any("model" in b for b in blocks[-1:]) \
            else blocks[-1].strip()
    return text.strip()
