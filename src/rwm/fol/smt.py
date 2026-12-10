"""SMT-LIB2 artifact handling: extraction from LLM output, contract checks, parsing with z3."""
from __future__ import annotations

import re

FORBIDDEN = ("check-sat", "get-model", "push", "pop", "set-option", "set-logic", "exit", "reset", "get-value",
             "echo", "set-info")


def extract_smt(text: str) -> str:
    """Last fenced code block (```smt2 / ```smtlib / ```lisp / ```), else the raw text."""
    blocks = re.findall(r"```[a-zA-Z0-9_\-]*\n(.*?)```", text, re.DOTALL)
    return (blocks[-1] if blocks else text).strip()


def strip_comments(script: str) -> str:
    return "\n".join(l.split(";", 1)[0] if ";" in l and '"' not in l else l for l in script.splitlines())


def top_level_commands(script: str) -> list[str]:
    """Split a script into top-level S-expressions."""
    s = strip_comments(script)
    out, depth, start = [], 0, None
    for i, ch in enumerate(s):
        if ch == "(":
            if depth == 0:
                start = i
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0 and start is not None:
                out.append(s[start:i + 1])
                start = None
            if depth < 0:
                raise ValueError("unbalanced parentheses")
    if depth != 0:
        raise ValueError("unbalanced parentheses")
    return out


def command_head(cmd: str) -> str:
    m = re.match(r"\(\s*([^\s()]+)", cmd)
    return m.group(1) if m else ""


def split_artifact(script: str) -> dict:
    """Split into declarations, premise assertions, conclusion definition; report contract findings."""
    cmds = top_level_commands(script)
    decls, asserts, concl, other, forbidden = [], [], None, [], []
    for c in cmds:
        h = command_head(c)
        if h in ("declare-sort", "declare-fun", "declare-const", "define-sort", "declare-datatypes",
                 "declare-datatype"):
            decls.append(c)
        elif h == "define-fun" and re.match(r"\(\s*define-fun\s+conclusion\b", c):
            concl = c
        elif h == "define-fun":
            decls.append(c)
        elif h == "assert":
            asserts.append(c)
        elif h in FORBIDDEN:
            forbidden.append(c)
        else:
            other.append(c)
    return {"decls": decls, "asserts": asserts, "conclusion": concl, "forbidden": forbidden, "other": other}


def sorts_declared(decls: list[str]) -> list[str]:
    return [re.match(r"\(\s*declare-sort\s+([^\s()]+)", d).group(1) for d in decls
            if command_head(d) == "declare-sort"]


def theory_text(parts: dict) -> str:
    return "\n".join(parts["decls"] + parts["asserts"])


def clean_script(parts: dict) -> str:
    return "\n".join(parts["decls"] + parts["asserts"] + ([parts["conclusion"]] if parts["conclusion"] else []))
