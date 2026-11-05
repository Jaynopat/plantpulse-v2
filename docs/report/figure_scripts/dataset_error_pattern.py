"""Measure the "error exactly 24 h before failure" pattern in the Azure PdM data.

Writes docs/report/data/error_pattern.json:
  - failures with an error on the same machine exactly 24 h earlier (all data and test period >= val_end)
  - crosstab failure component x errorID for those exact-24 h pairs
  - per errorID: number of errors and the share followed by a failure (any component / the mapped
    component) at exactly +24 h and within (0, 24 h]
  - share of failures whose mapped error is inside the feature window (t-24h, t] at the first reading
    of the label window (t = f - 23 h), plus the same at every label-window hour (f-23h ... f)
Mapping (error -> component) used: error1->comp1, error2/error3->comp2, error4->comp3, error5->comp4.
Window rule = RefData.event_features (count of errors with t-24h < e <= t), computed with the same code.
Pure data analysis: no model involved.
Report material (thesis), not part of the running system.
Run from the repo root:  .venv\\Scripts\\python.exe docs\\report\\figure_scripts\\dataset_error_pattern.py
"""

from __future__ import annotations

import json
import time

import numpy as np
import pandas as pd

from _style import DATA, ROOT
from _pipeline import ERROR_MAP

from plantpulse.config import load_config  # noqa: E402
from plantpulse.features import HOUR_NS, FeatureSpec, RefData, to_ns  # noqa: E402
from plantpulse.training import load_pdm  # noqa: E402

H24 = pd.Timedelta(hours=24)


def main() -> None:
    t0 = time.time()
    cfg = load_config()
    spec = FeatureSpec(cfg, "v2")
    raw = load_pdm(ROOT / cfg["data"]["dir"])
    fails, errs = raw["failures"], raw["errors"]
    val_end = pd.Timestamp(cfg["data"]["val_end"])
    err_to_comp = {e: c for c, es in ERROR_MAP.items() for e in es}

    # ---- 1. failures with an error exactly 24 h before (same machine)
    err_keys = errs.assign(key_t=errs["datetime"])[["machineID", "key_t", "errorID"]]
    f = fails.assign(key_t=fails["datetime"] - H24, fid=np.arange(len(fails)))
    pairs = f.merge(err_keys, on=["machineID", "key_t"], how="inner")
    has = f["fid"].isin(pairs["fid"])
    test = f["datetime"] >= val_end
    mapped_pair = pairs["errorID"].map(err_to_comp) == pairs["failure"]
    has_mapped = f["fid"].isin(pairs.loc[mapped_pair, "fid"])
    sec1 = {
        "failures_total": int(len(f)), "failures_with_error_exactly_24h_before": int(has.sum()),
        "failures_with_MAPPED_error_exactly_24h_before": int(has_mapped.sum()),
        "test_failures_total": int(test.sum()),
        "test_failures_with_error_exactly_24h_before": int((has & test).sum()),
        "test_failures_with_MAPPED_error_exactly_24h_before": int((has_mapped & test).sum()),
        "note": "counted per failure row of PdM_failures.csv; a failure can have >1 error at f-24h",
    }

    # ---- 2. crosstab component x errorID (exact 24 h pairs)
    ct = pd.crosstab(pairs["failure"], pairs["errorID"])
    ct_test = pd.crosstab(pairs.loc[pairs["datetime"] >= val_end, "failure"],
                          pairs.loc[pairs["datetime"] >= val_end, "errorID"])
    crosstab = {"all": {c: {e: int(v) for e, v in row.items()} for c, row in ct.iterrows()},
                "test": {c: {e: int(v) for e, v in row.items()} for c, row in ct_test.iterrows()}}

    # ---- 3. per errorID: is it followed by a failure?
    f_by = {}
    for (mid, comp), g in fails.groupby(["machineID", "failure"]):
        f_by[(int(mid), comp)] = np.sort(to_ns(g["datetime"]))
    f_any = {int(mid): np.sort(to_ns(g["datetime"])) for mid, g in fails.groupby("machineID")}
    empty = np.empty(0, np.int64)

    def followed(arr, e_t, exact):
        if exact:
            return bool(np.isin(e_t + 24 * HOUR_NS, arr))
        lo, hi = np.searchsorted(arr, e_t, side="right"), np.searchsorted(arr, e_t + 24 * HOUR_NS, side="right")
        return bool(hi > lo)                          # failure in (e, e + 24h]

    per_error = {}
    e_ns = to_ns(errs["datetime"])
    for eid in spec.error_ids:
        sel = np.flatnonzero(errs["errorID"].to_numpy() == eid)
        comp = err_to_comp[eid]
        cnt = {"any_exact": 0, "mapped_exact": 0, "any_within": 0, "mapped_within": 0}
        for i in sel:
            mid, t = int(errs["machineID"].iat[i]), int(e_ns[i])
            a, m = f_any.get(mid, empty), f_by.get((mid, comp), empty)
            cnt["any_exact"] += followed(a, t, True)
            cnt["mapped_exact"] += followed(m, t, True)
            cnt["any_within"] += followed(a, t, False)
            cnt["mapped_within"] += followed(m, t, False)
        n = len(sel)
        per_error[eid] = {"mapped_component": comp, "errors": n, **{f"n_followed_{k}": v for k, v in cnt.items()},
                          **{f"share_followed_{k}": v / n for k, v in cnt.items()},
                          "test_period_errors": int((errs["datetime"].iloc[sel] >= val_end).sum())}

    # ---- 4. mapped error inside the feature window at each label-window hour
    ref = RefData.from_pdm_frames(raw["machines"], raw["maint"], raw["errors"])
    offsets = list(range(23, -1, -1))   # label window rows t = f-23h ... f (t <= f < t + 24h)
    hit = {o: [] for o in offsets}
    is_test = []
    for r in fails.itertuples(index=False):
        f_t = int(to_ns([r.datetime])[0])
        ts = np.array([f_t - o * HOUR_NS for o in offsets], dtype=np.int64)
        ev = ref.event_features(int(r.machineID), ts, spec)
        n = sum(ev[f"{e}_count_{spec.error_window_h}h"] for e in ERROR_MAP[r.failure])
        for o, v in zip(offsets, n):
            hit[o].append(v >= 1)
        is_test.append(r.datetime >= val_end)
    is_test = np.array(is_test)
    window = {f"t=f-{o}h" if o else "t=f": {"share_all": float(np.mean(hit[o])),
                                           "share_test": float(np.mean(np.array(hit[o])[is_test]))}
              for o in offsets}
    first = window["t=f-23h"]
    sec4 = {"rule": "mapped error count in (t-24h, t] >= 1, t = first reading of label window (f-23h)",
            "failures_with_mapped_error_in_window_at_first_label_reading_share_all": first["share_all"],
            "failures_with_mapped_error_in_window_at_first_label_reading_share_test": first["share_test"],
            "n_all": int(len(fails)), "n_test": int(is_test.sum()),
            "by_label_window_hour": window,
            "note": "at t=f the error logged at f-24h has left the window (t-24h, t] - it is no longer counted"}

    out = {"script": "docs/report/figure_scripts/dataset_error_pattern.py",
           "error_to_component_map": ERROR_MAP,
           "exact_24h_before": sec1, "crosstab_component_x_error_exact_24h": crosstab,
           "per_error": per_error, "mapped_error_in_feature_window": sec4,
           "seconds": round(time.time() - t0, 1)}
    (DATA / "error_pattern.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps({k: out[k] for k in ["exact_24h_before", "crosstab_component_x_error_exact_24h"]}, indent=1))
    for eid, v in per_error.items():
        print(eid, v["errors"], {k: round(x, 3) for k, x in v.items() if k.startswith("share")})
    print("first label reading:", first, " t=f:", window["t=f"], f" ({out['seconds']}s)")


if __name__ == "__main__":
    main()
