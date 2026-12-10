"""Phase 1: extract and validate every CSP reference; write data/processed/refs.jsonl and a coverage report."""
from __future__ import annotations

import json
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

from tqdm import tqdm

from rwm.config import DOCS, PROCESSED
from rwm.csp.extract_ref import ExtractionError, normalize_reference
from rwm.csp.loader import load_all
from rwm.sandbox.run_python import run_job


def one(rec: dict) -> dict:
    out = {"benchmark": rec["benchmark"], "instance_id": rec["instance_id"]}
    try:
        norm = normalize_reference(rec["instance_id"], rec["ref_source"])
    except (ExtractionError, SyntaxError) as e:
        return {**out, "ok": False, "stage": "extract", "error": str(e)}
    info = run_job("rwm.csp.worker:check_reference", {"code": norm["code"], "keys": norm["keys"], "timeout": 120},
                   timeout=300)
    return {**out, **norm, **info, "stage": "check"}


def main():
    recs = load_all()
    only = set(sys.argv[1:])
    if only:
        recs = [r for r in recs if r["instance_id"] in only]
    with ThreadPoolExecutor(6) as ex:
        results = list(tqdm(ex.map(one, recs), total=len(recs)))
    path = PROCESSED / "refs.jsonl"
    old = {}
    if only and path.exists():
        old = {(r["benchmark"], r["instance_id"]): r for r in map(json.loads, path.open())}
    for r in results:
        old[(r["benchmark"], r["instance_id"])] = r
    PROCESSED.mkdir(parents=True, exist_ok=True)
    with path.open("w") as f:
        for r in sorted(old.values(), key=lambda r: (r["benchmark"], r["instance_id"])):
            f.write(json.dumps(r) + "\n")
    allr = list(old.values())
    lines = ["# Reference extraction coverage", ""]
    for b in sorted({r["benchmark"] for r in allr}):
        rs = [r for r in allr if r["benchmark"] == b]
        ok = [r for r in rs if r.get("ok")]
        lines += [f"## {b}", f"- problems: {len(rs)}", f"- extracted and validated: {len(ok)} "
                  f"({100 * len(ok) / len(rs):.1f}%)",
                  f"- methods: {dict(Counter(r.get('method', '-') for r in ok))}",
                  f"- optimisation: {sum(1 for r in ok if r.get('is_opt'))}, satisfaction: "
                  f"{sum(1 for r in ok if not r.get('is_opt'))}",
                  f"- references with auxiliary variables: {sum(1 for r in ok if r.get('has_aux'))}", ""]
        bad = [r for r in rs if not r.get("ok")]
        if bad:
            lines.append("Failures:")
            lines += [f"- `{r['instance_id']}`: {r.get('stage')} / {r.get('error')} {str(r.get('msg', ''))[:200]}"
                      for r in bad]
            lines.append("")
    (DOCS / "ref_extraction_coverage.md").write_text("\n".join(lines))
    print("\n".join(lines))


if __name__ == "__main__":
    main()
