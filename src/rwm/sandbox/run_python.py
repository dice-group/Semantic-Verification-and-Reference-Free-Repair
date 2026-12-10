"""Sandboxed execution of generated code.

Every job runs in a fresh subprocess with: a wall-clock timeout, an address-space limit (setrlimit), a scrubbed
environment (no API keys, no proxy variables), a temporary working directory, and an import hook that blocks
network and process-spawning modules. Generated code is never exec'd in the main process.
"""
from __future__ import annotations

import json
import os
import resource
import subprocess
import sys
import tempfile
from pathlib import Path

SRC = str(Path(__file__).resolve().parents[2])

BOOT = (
    "import sys; sys.path.insert(0, {src!r}); "
    "from rwm.sandbox.boot import main; main()"
)


def _limits(mem_mb: int, cpu_s: int):
    def apply():
        resource.setrlimit(resource.RLIMIT_AS, (mem_mb * 2**20, mem_mb * 2**20))
        resource.setrlimit(resource.RLIMIT_CPU, (cpu_s, cpu_s + 5))
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        os.setsid()
    return apply


def run_job(entry: str, job: dict, timeout: float, mem_mb: int = 3072) -> dict:
    """Run `entry` ("module:function") on `job` inside the sandbox. Returns the function's JSON result, or
    {"sandbox_error": kind, ...} on timeout / crash / memory exhaustion."""
    with tempfile.TemporaryDirectory(prefix="rwm_sbx_") as tmp:
        job_path, out_path = Path(tmp, "job.json"), Path(tmp, "result.json")
        job_path.write_text(json.dumps({"entry": entry, "job": job, "result_path": str(out_path)}))
        env = {"PATH": "/usr/bin:/bin", "HOME": tmp, "TMPDIR": tmp, "LANG": "C.UTF-8", "OMP_NUM_THREADS": "1",
               "PYTHONHASHSEED": "0", "PYTHONDONTWRITEBYTECODE": "1"}
        try:
            proc = subprocess.run([sys.executable, "-s", "-c", BOOT.format(src=SRC), str(job_path)], cwd=tmp,
                                  env=env, capture_output=True, text=True, timeout=timeout,
                                  preexec_fn=_limits(mem_mb, int(timeout) + 10))
        except subprocess.TimeoutExpired as e:
            return {"sandbox_error": "timeout", "stderr": (e.stderr or "")[-2000:] if isinstance(e.stderr, str)
                    else ""}
        if out_path.exists():
            try:
                return json.loads(out_path.read_text())
            except json.JSONDecodeError:
                pass
        kind = "memory" if "MemoryError" in proc.stderr or proc.returncode in (-9, -6) else "crash"
        return {"sandbox_error": kind, "returncode": proc.returncode, "stderr": proc.stderr[-3000:]}
