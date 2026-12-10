"""Phase 1: self-consistency of reference extraction. The solution printed by each original benchmark file must be
scored correct by E0 against the extracted reference (constants-only candidate)."""
from __future__ import annotations

import json
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

from tqdm import tqdm

from rwm.config import DOCS, PROCESSED
from rwm.csp.loader import load_all
from rwm.sandbox.run_python import run_job

CFG = {"timeout_s": 60}


def one(args):
    rec, ref = args
    orig = run_job("rwm.csp.worker:run_original", {"source": rec["ref_source"]}, timeout=300)
    if not orig.get("ok"):
        return {"instance_id": rec["instance_id"], "benchmark": rec["benchmark"], "status": "original_failed",
                "detail": orig.get("error") or orig.get("sandbox_error")}
    sol = orig["solution"]
    cand = "import cpmpy as cp\nmodel = cp.Model()\noutputs = " + repr(sol) + "\n"
    res = run_job("rwm.csp.worker:evaluate", {"cand_code": cand, "ref_code": ref["code"], "keys": ref["keys"],
                                              "ref_optimum": ref.get("optimum"), "semantic": False, "cfg": CFG},
                  timeout=300)
    e0 = (res.get("e0") or {})
    return {"instance_id": rec["instance_id"], "benchmark": rec["benchmark"],
            "status": "consistent" if e0.get("correct") else "inconsistent", "detail": e0.get("reason")
            or res.get("sandbox_error") or res.get("exec_msg")}


def main():
    refs = {(r["benchmark"], r["instance_id"]): r for r in map(json.loads, (PROCESSED / "refs.jsonl").open())}
    recs = [r for r in load_all() if refs[(r["benchmark"], r["instance_id"])].get("ok")]
    with ThreadPoolExecutor(6) as ex:
        out = list(tqdm(ex.map(one, [(r, refs[(r["benchmark"], r["instance_id"])]) for r in recs]), total=len(recs)))
    (PROCESSED / "ref_selfcheck.jsonl").write_text("".join(json.dumps(o) + "\n" for o in out))
    lines = ["", "# Self-consistency (printed solution of the original file vs E0 on the extracted reference)", ""]
    for b in sorted({o["benchmark"] for o in out}):
        c = Counter(o["status"] for o in out if o["benchmark"] == b)
        lines.append(f"- {b}: {dict(c)}")
        lines += [f"  - `{o['instance_id']}`: {o['status']} ({o['detail']})" for o in out
                  if o["benchmark"] == b and o["status"] != "consistent"]
    with (DOCS / "ref_extraction_coverage.md").open("a") as f:
        f.write("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
