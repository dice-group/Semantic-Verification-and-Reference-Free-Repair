"""Tiny entry points used by tests/test_sandbox.py."""


def run_code(job):
    ns = {}
    exec(job["code"], ns)
    return {"ok": True, "value": ns.get("value")}
