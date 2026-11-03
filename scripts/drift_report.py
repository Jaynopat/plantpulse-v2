"""Feature drift report: live features vs the model's validation reference (PSI). Phase 6.

Run from the repo root (after a replay):   python scripts/drift_report.py
- Loads the PRODUCTION model bundle (signed manifest verified) and its drift_reference: per feature
  the validation decile edges and the share of validation rows in each bin (plantpulse/training.py).
- Reads the features the decision service actually used (predictions.features, production model,
  one row per machine-hour so repeated replays count once) as the least-privilege role pp_api.
- PSI per feature = sum over bins of (live% - ref%) * ln(live% / ref%) (shares floored at 0.0001).
  Status: PSI < 0.1 OK, 0.1 - 0.25 WARN, >= 0.25 DRIFT (common rule of thumb).
- Writes one drift_metrics row per feature (Grafana "Feature drift" panel) and prints a table.
Honest reading: the reference covers all 100 machines, the replay only 5, so MACHINE-level features
(age, is_model*, hours_since_*) differ because of WHICH machines are replayed - that is sampling, not
the sensors changing. Sensor features (volt/rotate/pressure/vibration) are the real drift signal.
"""

from __future__ import annotations

import argparse
import datetime as dt
import sys
from pathlib import Path

import numpy as np
import psycopg2

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from plantpulse.config import ROOT, db_params, get_secret  # noqa: E402
from plantpulse.model import ModelBundle, production_dir  # noqa: E402

FLOOR = 1e-4
MACHINE_LEVEL = ("age", "is_model", "hours_since_")


def psi(edges: list[float], ref: list[float], values: np.ndarray) -> float:
    """Population Stability Index with the SAME bin rule as training (searchsorted side='right')."""
    counts = np.bincount(np.searchsorted(np.asarray(edges), values, side="right"), minlength=len(edges) + 1)
    live = np.maximum(counts / len(values), FLOOR)
    base = np.maximum(np.asarray(ref, dtype=float), FLOOR)
    return float(np.sum((live - base) * np.log(live / base)))


def status_for(value: float) -> str:
    return "OK" if value < 0.1 else ("WARN" if value < 0.25 else "DRIFT")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--min-rows", type=int, default=200, help="refuse to report on fewer live rows")
    args = parser.parse_args()

    bundle = ModelBundle.load(production_dir(ROOT / "models"), get_secret("PP_MODEL_SIGNING_KEY").encode())
    reference = bundle.metadata["drift_reference"]
    conn = psycopg2.connect(**db_params("pp_api", "PP_API_PASSWORD"))
    conn.autocommit = True
    with conn.cursor() as cur:
        cur.execute("SELECT DISTINCT ON (machine_id, event_time) features FROM predictions "
                    "WHERE model_version = %s AND features IS NOT NULL AND features <> '{}'::jsonb "
                    "ORDER BY machine_id, event_time, ingested_at DESC", (bundle.version,))
        rows = [r[0] for r in cur.fetchall()]
    if len(rows) < args.min_rows:
        sys.exit(f"only {len(rows)} scored machine-hours for model {bundle.version} - run a replay first")

    results = []
    for feature in bundle.features:
        if feature not in reference:
            continue
        values = np.array([r[feature] for r in rows if r.get(feature) is not None], dtype=float)
        values = values[np.isfinite(values)]
        if len(values) == 0:
            continue
        ref = reference[feature]
        value = psi(ref["edges"], ref["proportions"], values)
        results.append((feature, value, status_for(value)))

    run_at = dt.datetime.now(dt.timezone.utc)          # ONE timestamp per report run (rows belong together)
    with conn.cursor() as cur:
        cur.executemany("INSERT INTO drift_metrics (computed_at, model_version, feature, psi, status) "
                        "VALUES (%s, %s, %s, %s, %s)", [(run_at, bundle.version, f, v, s) for f, v, s in results])
    conn.close()

    print(f"Drift report - model {bundle.version} (manifest verified), {len(rows)} live machine-hours "
          f"vs validation reference\n")
    print(f"{'feature':28} {'PSI':>8}  status  note")
    for f, v, s in sorted(results, key=lambda r: -r[1]):
        note = "machine-level (depends on which 5 machines are replayed)" if f.startswith(MACHINE_LEVEL) else ""
        print(f"{f:28} {v:8.3f}  {s:6}  {note}")
    sensor = [r for r in results if not r[0].startswith(MACHINE_LEVEL)]
    count = {s: sum(r[2] == s for r in sensor) for s in ("OK", "WARN", "DRIFT")}
    print(f"\n{len(results)} features written to drift_metrics. Sensor/error features: "
          f"OK={count['OK']}, WARN={count['WARN']}, DRIFT={count['DRIFT']}")


if __name__ == "__main__":
    main()
