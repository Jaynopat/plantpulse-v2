"""Shared in-memory rebuild of the training pipeline for the "new evidence" scripts.

Used by rule_baseline.py, ablation_no_errors.py and bootstrap_ci.py (no output of its own).
Every step calls the functions in plantpulse/training.py and plantpulse/features.py, in the same order
and with the same arguments as train_and_save(); nothing is written to models/ or data/ (model files
of the production bundle are only READ).
Report material (thesis), not part of the running system.
"""

from __future__ import annotations

import json
import time

import numpy as np

from _style import PROD, ROOT

from plantpulse.features import FeatureSpec, RefData, batch_features, to_ns  # noqa: E402
from plantpulse.training import (MONTH_H, choose_thresholds, fit_calibration, fit_component,  # noqa: E402
                                 load_pdm, maintenance_metrics, make_labels, ranking_metrics, split_masks)

BUNDLE = ROOT / "models" / PROD

# error type -> component it announces (dataset_error_pattern.py measures this mapping)
ERROR_MAP = {"comp1": ["error1"], "comp2": ["error2", "error3"], "comp3": ["error4"], "comp4": ["error5"]}


class Context:
    """All data the training run had: features, labels, split masks and the train down-sampling mask."""

    def __init__(self):
        t0 = time.time()
        self.meta = json.loads((BUNDLE / "metadata.json").read_text(encoding="utf-8"))
        self.cfg = self.meta["config"]          # the exact config snapshot the production model used
        self.spec = FeatureSpec(self.cfg, "v2")
        assert self.spec.columns() == self.meta["features"], "feature order differs from metadata"
        self.comps = self.spec.components
        self.raw = load_pdm(ROOT / self.cfg["data"]["dir"])
        ref = RefData.from_pdm_frames(self.raw["machines"], self.raw["maint"], self.raw["errors"])
        print(f"building v2 features for {len(self.raw['telemetry'])} rows ...", flush=True)
        self.feat = batch_features(self.raw["telemetry"], ref, self.spec)
        self.Y = make_labels(self.feat, self.raw["failures"], self.comps, self.cfg["labels"]["horizon_h"])
        self.t_ns = to_ns(self.feat["datetime"])
        self.machine = self.feat["machineID"].to_numpy()
        masks = split_masks(self.t_ns, self.cfg)
        # identical down-sampling to train_and_save(): same seed, same draw over all rows
        rng = np.random.default_rng(self.cfg["training"]["random_state"])
        healthy = self.Y.to_numpy().sum(axis=1) == 0
        keep = ~healthy | (rng.random(len(self.feat)) < self.cfg["training"]["negative_sample_frac"])
        self.tr, self.va, self.te = masks["train"] & keep, masks["val"], masks["test"]
        self.val_end_ns = to_ns([self.cfg["data"]["val_end"]])[0]
        self.test_last_ns = self.t_ns[self.te].max()
        self.horizon_h = self.cfg["labels"]["horizon_h"]
        self.machine_months = float(self.te.sum() / MONTH_H)
        self.seconds_to_build = time.time() - t0
        print(f"  done in {self.seconds_to_build:.0f}s: train {self.tr.sum()}, val {self.va.sum()}, "
              f"test {self.te.sum()} rows", flush=True)

    # ---------------------------------------------------------------- helpers
    def y(self, comp: str) -> np.ndarray:
        return self.Y[f"y_{comp}"].to_numpy()

    def test_failures(self, comp: str) -> dict[int, np.ndarray]:
        """Failures of this component inside the test period, per machine (as in train_and_save)."""
        fails = self.raw["failures"][self.raw["failures"]["failure"] == comp]
        f_ns = to_ns(fails["datetime"]) if len(fails) else np.empty(0, np.int64)
        in_test = (f_ns >= self.val_end_ns) & (f_ns <= self.test_last_ns)
        out: dict[int, list] = {}
        for mid, f in zip(fails["machineID"].to_numpy()[in_test], f_ns[in_test]):
            out.setdefault(int(mid), []).append(int(f))
        return {k: np.array(v) for k, v in out.items()}

    def evaluate(self, comp: str, p_test: np.ndarray, warning: float) -> dict:
        """Exactly the metrics train_and_save() writes to report.md for one component."""
        y_test = self.y(comp)[self.te]
        r = ranking_metrics(y_test, p_test, warning)
        r.update(maintenance_metrics(self.t_ns[self.te], self.machine[self.te], p_test, y_test,
                                     self.test_failures(comp), warning, self.horizon_h))
        return r

    def production_test_predictions(self) -> dict[str, np.ndarray]:
        """Calibrated test probabilities of the shipped production model (files read only)."""
        import lightgbm as lgb
        cal = json.loads((BUNDLE / "calibration.json").read_text(encoding="utf-8"))
        X = self.feat.loc[self.te, self.spec.columns()].to_numpy(dtype=float)
        out = {}
        for c in self.comps:
            booster = lgb.Booster(model_file=str(BUNDLE / f"{c}.txt"))
            out[c] = np.interp(booster.predict(X), cal[c]["x"], cal[c]["y"])
        return out

    def train_variant(self, columns: list[str], monotone: bool = True) -> dict:
        """train_and_save() steps 3 (fit, calibrate, thresholds, test metrics) on a column subset,
        in memory. Monotone rule = spec.monotone_for(comp) restricted to the kept columns."""
        t0 = time.time()
        all_cols = self.spec.columns()
        idx = [all_cols.index(c) for c in columns]
        X = self.feat[columns]
        res = {"features": columns, "n_features": len(columns), "monotone_enabled": monotone,
               "thresholds": {}, "scale_pos_weight": {}, "metrics_test": {}}
        p_tests, raw_tests = {}, {}
        for c in self.comps:
            y_all = self.y(c)
            mono_full = self.spec.monotone_for(c)
            mono = [mono_full[i] for i in idx]
            clf, spw = fit_component(X[self.tr], y_all[self.tr], mono if monotone else None, self.cfg)
            booster = clf.booster_
            raw_val = booster.predict(X[self.va].to_numpy())
            cal = fit_calibration(raw_val, y_all[self.va])
            p_val = np.interp(raw_val, cal["x"], cal["y"])
            th = choose_thresholds(p_val, y_all[self.va], self.cfg["thresholds"])
            raw_test = booster.predict(X[self.te].to_numpy())
            p_test = np.interp(raw_test, cal["x"], cal["y"])
            res["thresholds"][c] = th
            res["scale_pos_weight"][c] = spw
            res["metrics_test"][c] = self.evaluate(c, p_test, th["warning"])
            p_tests[c], raw_tests[c] = p_test, raw_test
            m = res["metrics_test"][c]
            print(f"    {c}: PR-AUC {m['pr_auc']:.4f}  warning {th['warning']:.3f}  "
                  f"detected {m['detected']}/{m['failures']}  FA eps {m['false_alarm_episodes']}", flush=True)
        res["summary"] = summarise(res["metrics_test"], self.comps, self.machine_months)
        res["seconds"] = round(time.time() - t0, 1)
        res["_p_test"], res["_raw_test"] = p_tests, raw_tests  # in-memory only, stripped before JSON
        return res


def summarise(metrics: dict, comps: list[str], machine_months: float) -> dict:
    pr = [metrics[c]["pr_auc"] for c in comps if metrics[c]["pr_auc"] is not None]
    roc = [metrics[c]["roc_auc"] for c in comps if metrics[c]["roc_auc"] is not None]
    eps = sum(metrics[c]["false_alarm_episodes"] for c in comps)
    return {"mean_pr_auc": float(np.mean(pr)) if pr else None,
            "mean_roc_auc": float(np.mean(roc)) if roc else None,
            "failures_total": int(sum(metrics[c]["failures"] for c in comps)),
            "failures_detected": int(sum(metrics[c]["detected"] for c in comps)),
            "false_alarm_episodes_total": int(eps),
            "false_alarms_per_machine_month_total": float(eps / machine_months),
            "machine_months": machine_months}


def strip_private(d: dict) -> dict:
    return {k: v for k, v in d.items() if not k.startswith("_")}
