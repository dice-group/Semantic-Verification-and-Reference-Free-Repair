"""Entry point executed inside the sandbox subprocess (see run_python.py)."""
from __future__ import annotations

import importlib
import importlib.abc
import json
import sys

BLOCKED = {"socket", "_socket", "ssl", "_ssl", "http", "urllib.request", "urllib3", "requests", "httpx",
           "subprocess", "multiprocessing", "asyncio", "ftplib", "smtplib", "telnetlib", "pty", "webbrowser"}


class _Blocker(importlib.abc.MetaPathFinder):
    def find_spec(self, name, path=None, target=None):
        if name in BLOCKED or name.split(".")[0] in BLOCKED:
            raise ImportError(f"module '{name}' is blocked in the sandbox")
        return None


def main():
    spec = json.loads(open(sys.argv[1]).read())
    # Pre-import the trusted scientific stack before the network block is installed.
    import numpy  # noqa: F401
    import cpmpy  # noqa: F401
    import cpmpy.tools.explain  # noqa: F401  (MUS; imports lazily otherwise)
    try:
        import z3  # noqa: F401
    except ImportError:
        pass
    module, func = spec["entry"].split(":")
    fn = getattr(importlib.import_module(module), func)
    for name in list(sys.modules):
        if name in BLOCKED or name.split(".")[0] in BLOCKED:
            del sys.modules[name]  # later imports hit the blocker; existing references keep working
    sys.meta_path.insert(0, _Blocker())
    try:
        result = fn(spec["job"])
    except BaseException as e:  # noqa: BLE001 - report everything to the parent
        result = {"sandbox_error": "exception", "error": f"{type(e).__name__}: {e}"[:3000]}
    with open(spec["result_path"], "w") as f:
        json.dump(result, f, default=str)
