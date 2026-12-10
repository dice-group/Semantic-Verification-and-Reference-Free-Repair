"""No reference leakage: build every generation prompt and check that no reference-model source, gold FOL or gold
label substring appears in it (our roadmap §5.1)."""
import re

import pytest

from rwm.pipelines.base import CSP_BENCHMARKS, FOL_BENCHMARKS, items
from rwm.pipelines.zero_shot import generation_request


def _ref_model_lines(src: str, desc: str, data: str) -> list[str]:
    """Distinctive lines of the reference model (not part of the description or the data block)."""
    allowed = desc + "\n" + data
    out = []
    for line in src.splitlines():
        s = line.strip()
        if len(s) < 25 or s.startswith("#") or s in allowed or s.startswith(("import", "from ", '"""', "print(")):
            continue
        if re.search(r"(model\s*\+=|Model\(|intvar|boolvar|AllDifferent|\.solve|minimize|maximize)", s):
            out.append(s)
    return out


@pytest.mark.parametrize("benchmark", CSP_BENCHMARKS)
def test_csp_prompts(benchmark):
    for it in items(benchmark):
        prompt = generation_request(it, "haiku", 2027).messages[-1][1]
        for line in _ref_model_lines(it["ref_source"], it["description"], it["data_code"]):
            assert line not in prompt, (it["instance_id"], line)


@pytest.mark.parametrize("benchmark", FOL_BENCHMARKS)
def test_fol_prompts(benchmark):
    for it in items(benchmark):
        req = generation_request(it, "haiku", 2027)
        prompt = req.system + req.messages[-1][1]
        gold = it["gold"]
        formulas = []
        if benchmark == "folio":
            formulas = gold["premises_fol"] + [gold["conclusion_fol"]
                                               ] + list(gold["sibling_fol"].values())
        else:
            formulas = list(gold["nl2fol"].values()) + [gold["conclusion_fol"]]
        for f in formulas:
            if len(f) >= 12:
                assert f not in prompt, (it["instance_id"], f)
        # gold label must not appear as an answer statement
        assert not re.search(
            r"(label|answer)\s*[:=]\s*(True|False|Uncertain)", prompt), it["instance_id"]
        assert "correct option" not in prompt.lower()
        allowed = it["premises"] + "\n" + it["conclusion"]
        # probe statements (siblings, chain facts) never appear unless part of the item text
        for p in it["probes"]:
            if p["nl"] not in allowed:
                assert p["nl"] not in prompt, (it["instance_id"], p["nl"])
