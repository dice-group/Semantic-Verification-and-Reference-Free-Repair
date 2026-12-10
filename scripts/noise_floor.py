"""Phase 2: probe-formalizer noise floor on GOLD corrected FOLIO theories.

For each story, the gold premise theory (corrected FOL, rendered to SMT-LIB2) is probed with all of the story's
conclusions (gold labels). Items whose gold label needs extra background (NLI_requires_more_info) are excluded.
The probe error rate on gold theories estimates how often probe failures come from the formalizer, not the theory.
"""
from __future__ import annotations

import json
import sys
from collections import Counter

from rwm.config import RESULTS
from rwm.fol.gold_fol import theory_script
from rwm.fol.loader import load_folio
from rwm.fol.probes import probe_many


def main(phase: str = "phase2"):
    items = [it for it in load_folio() if not it["gold"]["needs_background"]]
    stories: dict[str, list] = {}
    for it in items:
        stories.setdefault(it["story_id"], []).append(it)
    pairs, meta = [], []
    for sid, its in sorted(stories.items()):
        base = its[0]
        script = theory_script(base["gold"]["premises_fol"][:1])  # story premises only
        pseudo = {"premises": base["premises"], "probes": [
            {"probe_id": it["instance_id"], "nl": it["conclusion"], "label": it["label"], "source": "gold_story"}
            for it in its]}
        pairs.append((pseudo, script))
        meta.append(sid)
    res = probe_many(pairs, phase)
    rows, by_label = [], Counter()
    for sid, r in zip(meta, res):
        for d in r["details"]:
            rows.append({"story_id": sid, **d})
            by_label[(d["gold"], d["status"], d["ok"])] += 1
    concl = [r for r in rows if r["status"] == "conclusive"]
    err = sum(not r["ok"] for r in concl)
    summary = {"n_stories": len(meta), "n_probes": len(rows), "n_conclusive": len(concl),
               "n_needs_new_symbol": sum(r["status"] == "needs_new_symbol" for r in rows),
               "n_inconclusive_other": sum(r["status"] not in ("conclusive", "needs_new_symbol") for r in rows),
               "n_errors": err, "error_rate": err / len(concl) if concl else None,
               "error_rate_by_gold": {g: (sum(1 for r in concl if r["gold"] == g and not r["ok"]) /
                                          max(1, sum(1 for r in concl if r["gold"] == g)))
                                      for g in ("True", "False", "Uncertain")},
               "story_level_false_alarm": sum(1 for r in res if r["n_fail"] > 0) / len(res)}
    # Item-level false alarm, mirroring the artifact condition: item i's gold theory is flagged when any conclusive
    # SIBLING probe (other conclusions of its story) fails.
    flagged, n_items_with_probe = 0, 0
    for sid, its in stories.items():
        for it in its:
            sib = [r for r in rows if r["story_id"] == sid and r["probe_id"] != it["instance_id"]
                   and r["status"] == "conclusive"]
            if sib:
                n_items_with_probe += 1
                flagged += any(not r["ok"] for r in sib)
    summary["item_level_false_alarm"] = flagged / n_items_with_probe if n_items_with_probe else None
    summary["n_items_with_conclusive_sibling"] = n_items_with_probe
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / "noise_floor_probes.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    (RESULTS / "noise_floor_summary.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2))
    return summary


if __name__ == "__main__":
    main(*(sys.argv[1:2] or []))
