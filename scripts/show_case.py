"""Print one evaluated artifact compactly (used for the Phase 3 quick audit).

python scripts/show_case.py <pipeline> <benchmark> <model> <seed> <instance_id>
"""
import json
import sys

from rwm.config import RUNS
from rwm.pipelines.base import items


def main(pipe, bench, model, seed, iid):
    art = next(json.loads(l) for l in (RUNS / "artifacts" / pipe / bench / f"{model}__{seed}.jsonl").open()
               if json.loads(l)["instance_id"] == iid)
    ev = next(json.loads(l) for l in (RUNS / "eval" / pipe / bench / f"{model}__{seed}.jsonl").open()
              if json.loads(l)["instance_id"] == iid)["final"]
    item = next(it for it in items(bench) if it["instance_id"] == iid)
    if bench in ("folio", "proverqa_hard"):
        print("PREMISES:", item["premises"])
        print("CONCLUSION:", item["conclusion"], "| gold:", item["label"], "| pred:", ev["e0"]["label"])
        print("ARTIFACT:\n" + art["artifact"])
        print("GOLD:", json.dumps(item["gold"], ensure_ascii=False)[:2500])
        pr = ev.get("probe") or {}
        probes = {p["probe_id"]: p["nl"] for p in item["probes"]}
        for d in pr.get("details", []):
            print("PROBE", d["probe_id"], "|", probes.get(d["probe_id"]), "| gold", d["gold"], "| theory", d["label"],
                  d["status"])
    else:
        print("DESCRIPTION:", item["description"])
        print("DATA:", item["data_code"][:1500])
        print("ARTIFACT:\n" + art["artifact"])
        sem = ev.get("semantic") or {}
        print("RELATION:", sem.get("relation"), sem.get("evidence"), "e1:", sem.get("e1"))
        for k in ("fp", "fn"):
            d = sem.get(k) or {}
            if d.get("found"):
                print(k.upper(), "witness:", d.get("witness"))
                print("  violated:", sem.get(f"{k}_violated"))
        print("COUNTS:", sem.get("counts"))
        print("CAND SOLUTION:", json.dumps(ev.get("cand_values"))[:600])


if __name__ == "__main__":
    a = sys.argv[1:]
    main(a[0], a[1], a[2], int(a[3]), a[4])
