"""Export the blind audit sheet (audit/sheet.html) and the empty label file (audit/labels.csv)."""
from __future__ import annotations

import csv
import html
import json

from rwm.audit.sample import AUDIT
from rwm.csp.evaluate import print_keys, references
from rwm.pipelines.base import items

LABELS = ["candidate_error", "reference_error", "genuine_ambiguity", "harness_bug", "equivalent_after_all"]

CSS = """
:root{--bg:#fcfcfb;--fg:#0b0b0b;--muted:#52514e;--card:#ffffff;--line:#e3e2de;--code:#f4f3f0;--accent:#2a78d6}
@media (prefers-color-scheme: dark){:root{--bg:#1a1a19;--fg:#f0efec;--muted:#c3c2b7;--card:#232322;--line:#3a3936;
--code:#2b2b29;--accent:#3987e5}}
body{background:var(--bg);color:var(--fg);font:15px/1.5 system-ui,sans-serif;margin:0;padding:16px}
main{max-width:1100px;margin:auto}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:16px;margin:18px 0}
h2{margin:0 0 8px;font-size:18px} h3{font-size:14px;margin:14px 0 4px;color:var(--muted);text-transform:uppercase;
letter-spacing:.04em}
pre{background:var(--code);padding:10px;border-radius:6px;overflow-x:auto;font-size:12.5px;white-space:pre-wrap;
word-break:break-word;max-height:480px;overflow-y:auto}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:12px} @media(max-width:800px){.grid{grid-template-columns:1fr}}
.meta{color:var(--muted);font-size:13px} .labels{font-size:13px;color:var(--muted)}
"""


def _esc(x) -> str:
    return html.escape(x if isinstance(x, str) else json.dumps(x, indent=1))


def _csp_card(case, item) -> str:
    ev = case["eval"]
    sem = ev.get("semantic") or {}
    ref = references()[(case["benchmark"], case["instance_id"])]
    fp, fn = sem.get("fp") or {}, sem.get("fn") or {}
    wit = []
    if fp.get("found"):
        wit.append(f"<h3>Witness accepted by candidate, rejected by reference (FP)</h3><pre>{_esc(fp.get('witness'))}"
                   f"</pre><h3>Violated reference constraints</h3><pre>{_esc(chr(10).join(sem.get('fp_violated', [])))}"
                   "</pre>")
    if fn.get("found"):
        wit.append(f"<h3>Witness accepted by reference, rejected by candidate (FN)</h3><pre>{_esc(fn.get('witness'))}"
                   f"</pre><h3>Violated candidate constraints</h3><pre>{_esc(chr(10).join(sem.get('fn_violated', [])))}"
                   "</pre>")
    for lvl in ("e1_fp", "e1_fn"):
        d = sem.get(lvl) or {}
        if d.get("found"):
            wit.append(f"<h3>Optimal-set witness ({lvl})</h3><pre>{_esc(d.get('witness'))}</pre>")
    if not wit:
        wit.append("<h3>Witness</h3><pre>(none: the two models agree on every checked level)</pre>")
    return (f"<h3>Problem statement</h3><pre>{_esc(item['description'])}</pre>"
            + (f"<h3>Input data</h3><pre>{_esc(item['data_code'])}</pre>" if item["data_code"].strip() else "")
            + f"<p class='meta'>Output keys compared: {', '.join(print_keys(case['benchmark'], case['instance_id']))}"
            f" &middot; candidate solution: {_esc(json.dumps(ev.get('cand_values'))[:400])}</p>"
            + f"<div class='grid'><div><h3>Candidate model</h3><pre>{_esc(case['artifact'])}</pre></div>"
            f"<div><h3>Reference model</h3><pre>{_esc(ref['code'])}</pre></div></div>" + "".join(wit))


def _fol_card(case, item) -> str:
    ev = case["eval"]
    pr = ev.get("probe") or {}
    probes = {p["probe_id"]: p for p in item["probes"]}
    rows = []
    for d in pr.get("details", []):
        if d.get("source") == "chain_fact_negation":
            continue
        rows.append(f"{d['probe_id']}: {probes.get(d['probe_id'], {}).get('nl', '?')}\n   gold={d['gold']} "
                    f"theory={d['label']} status={d['status']}")
    gold = item.get("gold", {})
    gold_txt = (("\n".join(gold.get("premises_fol", [])) + "\nconclusion: " + gold.get("conclusion_fol", ""))
                if case["benchmark"] == "folio" else json.dumps(gold.get("nl2fol"), indent=1, ensure_ascii=False))
    return (f"<h3>Premises</h3><pre>{_esc(item['premises'])}</pre><h3>Conclusion</h3><pre>{_esc(item['conclusion'])}"
            f"</pre><p class='meta'>Gold label: {item['label']} &middot; predicted: {ev.get('e0', {}).get('label')}</p>"
            f"<div class='grid'><div><h3>Candidate SMT-LIB theory</h3><pre>{_esc(case['artifact'])}</pre></div>"
            f"<div><h3>Gold FOL (reference)</h3><pre>{_esc(gold_txt)}</pre></div></div>"
            f"<h3>Probes (formalized into the candidate's signature)</h3><pre>{_esc(chr(10).join(rows) or '-')}</pre>")


def export(cases: list[dict]) -> None:
    AUDIT.mkdir(exist_ok=True)
    idx = {}
    cards = []
    for c in cases:
        b = c["benchmark"]
        if b not in idx:
            idx[b] = {it["instance_id"]: it for it in items(b)}
        item = idx[b][c["instance_id"]]
        body = _csp_card(c, item) if b in ("cpbench101", "dcpbench_open") else _fol_card(c, item)
        cards.append(f"<section class='card' id='{c['case_id']}'><h2>{c['case_id']}</h2><p class='meta'>{b} &middot; "
                     f"{c['instance_id']}</p>{body}<p class='labels'>Label in audit/labels.csv: "
                     f"{' | '.join(LABELS)}</p></section>")
    page = (f"<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' "
            f"content='width=device-width,initial-scale=1'><title>Spurious Correctness Audit</title><style>{CSS}"
            f"</style></head><body><main><h1>Audit sheet ({len(cases)} cases, blind)</h1><p class='meta'>For each "
            "case decide whether the candidate formalization differs from the intended problem. Labels: "
            "candidate_error (the candidate misreads the statement), reference_error (the benchmark reference is "
            "wrong), genuine_ambiguity (both readings are defensible), harness_bug (the checker is wrong), "
            "equivalent_after_all (no real difference). Some cases are controls.</p>" + "".join(cards)
            + "</main></body></html>")
    (AUDIT / "sheet.html").write_text(page)
    with (AUDIT / "labels.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["case_id", "annotator", "label", "note"])
        for c in cases:
            for ann in ("bill", "colleague"):
                w.writerow([c["case_id"], ann, "", ""])
    key = [{k: c[k] for k in ("case_id", "kind", "benchmark", "instance_id", "model", "pipeline", "seed", "side",
                             "relation")} for c in cases]
    (AUDIT / "key.json").write_text(json.dumps(key, indent=1))
