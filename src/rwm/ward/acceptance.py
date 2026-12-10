"""Evidence-justified acceptance (WARD.md §9.3.6), as a pure decision on facts computed in the sandbox.

Facts: well-formedness of M', membership of every adjudicated point in pi(S_M) and pi(S_M'), whether Rem and Add are
non-empty, and the adjudicated labels of collateral points sampled from Rem and Add. Keeping the decision pure makes
properties P1-P4 testable without solvers or LLMs.
"""
from __future__ import annotations

from dataclasses import dataclass, field

STAGES = ("well_formed", "consistent", "progress", "justified_exclusion", "justified_inclusion", "collateral_safe")


@dataclass
class Facts:
    well_formed: bool
    A: list = field(default_factory=list)            # adjudicated VALID points (tuples)
    N: list = field(default_factory=list)            # adjudicated INVALID points
    in_old: dict = field(default_factory=dict)       # point -> True / False / None (membership in pi(S_M))
    in_new: dict = field(default_factory=dict)       # point -> membership in pi(S_M')
    rem_nonempty: bool | None = None                 # pi(S_M) \ pi(S_M') != {} ; None = undecided within limits
    add_nonempty: bool | None = None
    collateral_rem: list = field(default_factory=list)  # adjudicated labels of sampled Rem points (VALID/INVALID/ABSTAIN)
    collateral_add: list = field(default_factory=list)


def violations(A, N, mem: dict) -> int:
    """Adjudicated witnesses a model gets wrong; an undecided membership counts as a violation (conservative)."""
    return sum(mem.get(a) is not True for a in A) + sum(mem.get(n) is not False for n in N)


def decide(f: Facts, collateral: bool = True, justification: bool = True) -> tuple[bool, str]:
    """Return (accepted, first failed stage or 'accepted'). `collateral` / `justification` switch off conditions 6
    and 4-5 for ablations."""
    if not f.well_formed:
        return False, "well_formed"
    if violations(f.A, f.N, f.in_new) > 0:
        return False, "consistent"
    if not violations(f.A, f.N, f.in_new) < violations(f.A, f.N, f.in_old):
        return False, "progress"
    if justification:
        if f.rem_nonempty is not False and not any(f.in_old.get(n) is True and f.in_new.get(n) is False
                                                   for n in f.N):
            if f.rem_nonempty is True:
                return False, "justified_exclusion"
        if f.add_nonempty is not False and not any(f.in_old.get(a) is False and f.in_new.get(a) is True
                                                   for a in f.A):
            if f.add_nonempty is True:
                return False, "justified_inclusion"
    if collateral:
        if "VALID" in f.collateral_rem:
            return False, "collateral_safe"
        if "INVALID" in f.collateral_add:
            return False, "collateral_safe"
    return True, "accepted"
