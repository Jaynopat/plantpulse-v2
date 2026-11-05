"""Run the automated phase checks (scripts/check_phase.py) and save their output for the thesis.

Thesis material: acceptance-check evidence (chapter 5 / appendix). Writes
docs/report/data/check_phase_log.txt. No figure.
Report material (thesis), not part of the running system.

Phases run, in this order: 1, 2, 3 (partial, see below), 5, 6, 7, 8.
- Phase 4 is NOT run: it needs a live replay. Its evidence is in docs/FINAL_CHECKS.md.
- Phase 3 is run WITHOUT the two checks that call POST /admin/reset (p3_200 and p3_audit): a reset
  clears the decision service's state and closes open alerts in the database, and the report work
  must not change the running system. The other six Phase 3 checks are run by importing
  scripts/check_phase.py and calling them directly (same code, same PASS/FAIL logic).
- No phase check writes to models/ or experiments/results/ (Phase 2's tamper test uses a temporary
  copy; Phase 1's INSERT test is rolled back), so none had to be skipped for that reason.
Secrets are read by check_phase.py itself from .env and are never printed by it.
Run from the repo root:  .venv\\Scripts\\python.exe docs\\report\\figure_scripts\\run_check_phase_log.py
"""

from __future__ import annotations

import importlib.util
import io
import subprocess
import sys
from contextlib import redirect_stdout
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "docs" / "report" / "data" / "check_phase_log.txt"
SCRIPT = ROOT / "scripts" / "check_phase.py"
PHASE3_SKIPPED = {"p3_200": "calls POST /admin/reset", "p3_audit": "calls POST /admin/reset"}


def run_full(phase: int) -> str:
    r = subprocess.run([sys.executable, str(SCRIPT), str(phase)], cwd=ROOT, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=600)
    return r.stdout + (r.stderr if r.stderr.strip() else "") + f"(exit code {r.returncode})\n"


def run_phase3_partial() -> str:
    spec = importlib.util.spec_from_file_location("check_phase", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.RESULTS.clear()
    fns = [f for f in mod.PHASES[3] if f.__name__ not in PHASE3_SKIPPED]
    buf = io.StringIO()
    with redirect_stdout(buf):
        print("PlantPulse v2 - Phase 3 checks (partial: run by docs/report/figure_scripts/run_check_phase_log.py)\n")
        for fn in fns:
            fn()
        for ok, name, detail in mod.RESULTS:
            tag = "INFO" if ok is None else ("PASS" if ok else "FAIL")
            print(f"[{tag}] {name}" + (f"\n       {detail}" if detail else ""))
        for name, why in PHASE3_SKIPPED.items():
            print(f"[SKIPPED] {name} - {why} (not allowed while producing report material)")
        checks = [ok for ok, _, _ in mod.RESULTS if ok is not None]
        failed = sum(not ok for ok in checks)
        print(f"\n{len(checks) - failed}/{len(checks)} PASS" + (f", {failed} FAIL" if failed else "")
              + f" ({len(PHASE3_SKIPPED)} checks skipped)")
    return buf.getvalue()


def main() -> None:
    parts = [f"# PlantPulse v2 check_phase evidence\n# run at: {datetime.now().astimezone().isoformat(timespec='seconds')}\n"
             "# order: phases 1, 2, 3 (partial), 5, 6, 7, 8\n"
             "# Phase 4 not run here (needs a live replay); its evidence is in docs/FINAL_CHECKS.md.\n"
             "# Phase 3: p3_200 and p3_audit skipped because they call POST /admin/reset.\n"]
    for phase in (1, 2, 3, 5, 6, 7, 8):
        print(f"running phase {phase} ...", flush=True)
        body = run_phase3_partial() if phase == 3 else run_full(phase)
        parts.append(f"\n{'=' * 78}\n>>> python scripts/check_phase.py {phase}"
                     + ("   (partial, see header)" if phase == 3 else "") + f"\n{'=' * 78}\n{body}")
        last = [ln for ln in body.splitlines() if "PASS" in ln and "/" in ln and not ln.startswith("[")]
        print("   ", last[-1] if last else body.strip().splitlines()[-1])
    parts.append("\n# Phase 4: see docs/FINAL_CHECKS.md (live replay evidence).\n")
    OUT.write_text("".join(parts), encoding="utf-8")
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
