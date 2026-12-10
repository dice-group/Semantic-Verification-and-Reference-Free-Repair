"""Load CP-Bench (101) and DCP-Bench-Open problems into one record format.

Record fields: benchmark, instance_id, path, description (docstring, incl. print request), data_code (the
`# Data` ... `# End of data` block, possibly empty), ref_source (full reference file, never shown to an LLM),
print_keys (keys requested by the print statement, from the reference's solution dict), instances (list of
extra data instances as dicts; DCP-Bench-Open only, first entry = default instance).
"""
from __future__ import annotations

import ast
import json
import re
from pathlib import Path

from rwm.config import RAW

DOCSTRING = re.compile(r'[rR]?("""|\'\'\')(.*?)\1', re.DOTALL)


def split_data(source: str) -> tuple[str, int, int] | None:
    """Return (data_code, start_line_idx, end_line_idx) of the `# Data` block (0-based, exclusive markers)."""
    lines = source.splitlines()
    starts = [i for i, l in enumerate(lines) if l.strip().lower() == "# data"]
    ends = [i for i, l in enumerate(lines) if l.strip().lower() == "# end of data"]
    if len(starts) != 1 or len(ends) != 1 or starts[0] >= ends[0]:
        return None
    return "\n".join(lines[starts[0] + 1:ends[0]]), starts[0], ends[0]


def description(source: str) -> str:
    m = DOCSTRING.search(source)
    if not m:
        raise ValueError("no problem description docstring")
    return m.group(2).strip()


def _record(benchmark: str, path: Path, root: Path, instances: list | None = None) -> dict:
    src = path.read_text()
    data = split_data(src)
    rel = path.relative_to(root)
    iid = str(rel.with_suffix("")).replace("/", "__").replace(".cpmpy", "")
    return {"benchmark": benchmark, "instance_id": iid, "path": str(path.relative_to(RAW)),
            "description": description(src), "data_code": data[0].strip("\n") if data else "",
            "ref_source": src, "instances": instances or []}


def load_cpbench() -> list[dict]:
    root = RAW / "cpbench" / "data"
    return [_record("cpbench101", p, root) for p in sorted(root.glob("*/*.py"))]


def load_dcpbench() -> list[dict]:
    root = RAW / "dcpbench" / "dataset"
    out = []
    for p in sorted(root.glob("*/*.cpmpy.py")):
        js = p.with_name(p.name.replace(".cpmpy.py", ".json"))
        inst = json.loads(js.read_text()) if js.exists() else []
        out.append(_record("dcpbench_open", p, root, inst))
    return out


def data_variable_names(data_code: str) -> list[str]:
    names = []
    for node in ast.parse(data_code).body if data_code.strip() else []:
        if isinstance(node, ast.Assign):
            for t in node.targets:
                for n in ast.walk(t):
                    if isinstance(n, ast.Name):
                        names.append(n.id)
    return names


def distinct_extra_instances(rec: dict, limit: int = 4) -> list[dict]:
    """Hidden instances (DCP-Bench-Open): distinct data dicts other than the embedded default instance."""
    if not rec["instances"]:
        return []
    names = data_variable_names(rec["data_code"])
    ns: dict = {}
    try:
        exec(rec["data_code"], ns)  # trusted benchmark data block (literals only)
    except Exception:
        return []
    canon = lambda d: json.dumps({k: d.get(k) for k in names}, sort_keys=True, default=str)
    seen = {canon({k: _jsonable(ns.get(k)) for k in names})}
    extra = []
    for inst in rec["instances"]:
        if any(k not in inst for k in names):
            continue
        c = canon(inst)
        if c not in seen:
            seen.add(c)
            extra.append({k: inst[k] for k in names})
        if len(extra) >= limit:
            break
    return extra


def _jsonable(v):
    try:
        return json.loads(json.dumps(v, default=lambda o: o.tolist() if hasattr(o, "tolist") else str(o)))
    except Exception:
        return str(v)


def load_all(benchmarks: list[str] | None = None) -> list[dict]:
    recs = []
    if benchmarks is None or "cpbench101" in benchmarks:
        recs += load_cpbench()
    if benchmarks is None or "dcpbench_open" in benchmarks:
        recs += load_dcpbench()
    return recs
