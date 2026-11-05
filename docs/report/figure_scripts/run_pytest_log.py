"""Run the PlantPulse v2 test suite and save the evidence for the thesis.

Thesis material: test evidence (chapter 5 / appendix). Writes docs/report/data/pytest_log.txt (full
verbose output + summary line) and docs/report/data/pytest_counts.json (tests per file and outcome).
No figure. Report material (thesis), not part of the running system.

Command run (from the repo root):  .venv\\Scripts\\python.exe -m pytest -p no:warnings -o addopts="" -v
Run this script from the repo root:  .venv\\Scripts\\python.exe docs\\report\\figure_scripts\\run_pytest_log.py
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "docs" / "report" / "data"
CMD = [sys.executable, "-m", "pytest", "-p", "no:warnings", "-o", "addopts=", "-v"]


def main() -> None:
    started = datetime.now().astimezone().isoformat(timespec="seconds")
    r = subprocess.run(CMD, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace")
    text = r.stdout + (("\n--- stderr ---\n" + r.stderr) if r.stderr.strip() else "")
    lines = [ln for ln in r.stdout.splitlines() if ln.strip()]
    summary = next((ln.strip("= ").strip() for ln in reversed(lines) if re.search(r"\d+ (passed|failed|error)", ln)), "")
    counts: dict = defaultdict(lambda: defaultdict(int))
    for m in re.finditer(r"^(tests[/\\][\w./\\-]+\.py)::.+? (PASSED|FAILED|SKIPPED|ERROR|XFAIL|XPASS)", r.stdout,
                         flags=re.M):
        counts[m.group(1).replace("\\", "/")][m.group(2)] += 1
    per_file = {f: dict(v, total=sum(v.values())) for f, v in sorted(counts.items())}
    header = (f"# PlantPulse v2 pytest run\n# started: {started}\n# command: python -m pytest -p no:warnings "
              f"-o addopts=\"\" -v   (cwd = repo root)\n# exit code: {r.returncode}\n\n")
    (OUT / "pytest_log.txt").write_text(header + text + f"\n\nSUMMARY: {summary}\n", encoding="utf-8")
    (OUT / "pytest_counts.json").write_text(json.dumps({
        "started": started, "exit_code": r.returncode, "summary": summary, "per_file": per_file,
        "total": sum(v["total"] for v in per_file.values())}, indent=2), encoding="utf-8")
    print(summary)
    print(json.dumps(per_file, indent=2))


if __name__ == "__main__":
    main()
