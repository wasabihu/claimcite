"""Check the offline verdicts and the performance benchmark's output guard."""

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

_RUN_PATH = Path(__file__).resolve().parent.parent / "benchmarks" / "run.py"
_SPEC = importlib.util.spec_from_file_location("claimcite_benchmark_run", _RUN_PATH)
assert _SPEC is not None and _SPEC.loader is not None
_MOD = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_MOD)


def test_offline_benchmark_passes_all_30_cases():
    summary = _MOD.evaluate()
    assert summary["total"] == 30
    assert summary["passed"] == 30, summary
    assert summary["failed"] == 0
    assert summary["false_errors"] == 0


def test_performance_benchmark_rejects_changed_report(tmp_path):
    cmd = [sys.executable, str(_RUN_PATH.with_name("performance.py")), "--runs", "1"]
    baseline = json.loads(subprocess.check_output(cmd, text=True))
    assert len(baseline["cases"]) == 8
    baseline["cases"]["mixed"]["json_sha256"] = "0" * 64
    path = tmp_path / "baseline.json"
    path.write_text(json.dumps(baseline), encoding="utf-8")
    run = subprocess.run([*cmd, "--baseline", str(path)], check=False, capture_output=True, text=True)
    assert run.returncode == 2
    assert "Output changed for mixed" in run.stderr
    assert not run.stdout
