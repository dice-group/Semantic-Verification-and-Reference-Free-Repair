"""Quick console summary of eval files (development aid)."""
import collections
import glob
import json
import sys

pat = sys.argv[1] if len(sys.argv) > 1 else "runs/eval/*/*/*.jsonl"
for p in sorted(glob.glob(pat)):
    rs = [json.loads(l) for l in open(p)]
    f = [r["final"] for r in rs]
    acc = sum(bool(x["e0"]["correct"]) for x in f) / len(f)
    exe = sum(x.get("executable", True) for x in f) / len(f)
    rel = collections.Counter((x.get("semantic") or {}).get("relation") for x in f if x["e0"]["correct"])
    pr = collections.Counter((x.get("probe") or {}).get("consistent") for x in f if x["e0"]["correct"] and "probe" in x)
    reasons = collections.Counter(x["e0"].get("reason", x["e0"].get("label")) for x in f)
    print(p.split("eval/")[1], f"n={len(f)} E0={acc:.2f} exec={exe:.2f}", dict(rel) if any(rel) else "",
          dict(pr) if pr else "", dict(reasons.most_common(6)))
