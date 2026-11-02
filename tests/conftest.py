"""pytest fixtures + SYNTHETIC data shaped like the Azure PdM CSVs. Phase 2.

Tests never use the real dataset: they run in seconds on a small synthetic world with the
same columns. 6 machines, hourly, 2015-01-01 to 2015-04-30. Each machine has a failure every
10 days (components in rotation, so every component fails in train, validation and test).
In the 48 h before a failure the matching sensor drifts (comp1 volt up, comp2 rotate down,
comp3 pressure up, comp4 vibration up) and matching errors appear - so a tiny model has a
real signal to learn. The failed component is replaced at the failure moment (as in Azure).
About 1% of readings are dropped to create gaps (tests the event-time windows).
"""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))  # "import helpers"
from helpers import TEST_KEY, make_test_config  # noqa: E402

COMPS = ["comp1", "comp2", "comp3", "comp4"]
BASE = {"volt": 170.0, "rotate": 450.0, "pressure": 100.0, "vibration": 40.0}
NOISE = {"volt": 15.0, "rotate": 50.0, "pressure": 10.0, "vibration": 5.0}
DRIFT = {"comp1": ("volt", +3.0), "comp2": ("rotate", -3.0), "comp3": ("pressure", +3.0), "comp4": ("vibration", +3.0)}


def make_synthetic(n_machines: int = 6, start: str = "2015-01-01", days: int = 120, seed: int = 0) -> dict:
    rng = np.random.default_rng(seed)
    times = pd.date_range(start, periods=days * 24, freq="h")
    t0 = times[0]
    machines = pd.DataFrame({"machineID": np.arange(1, n_machines + 1),
                             "model": [f"model{(i % 4) + 1}" for i in range(n_machines)],
                             "age": rng.integers(0, 20, n_machines)})
    tel, maint, errors, failures = [], [], [], []
    for m in machines["machineID"]:
        vals = {s: BASE[s] + rng.normal(0, NOISE[s], len(times)) for s in BASE}
        # initial replacements in late 2014, so hours_since has real values
        for c in COMPS:
            maint.append((t0 - pd.Timedelta(hours=int(rng.integers(24, 2000))), m, c))
        f_time = t0 + pd.Timedelta(days=3 + int(m), hours=6)
        k = int(m) % 4
        protected = set()
        while f_time < times[-1]:
            comp = COMPS[k % 4]
            sensor, sd = DRIFT[comp]
            idx = times.get_loc(f_time)
            ramp = np.linspace(0, sd * NOISE[sensor], 48)
            lo = max(0, idx - 47)
            vals[sensor][lo:idx + 1] += ramp[-(idx + 1 - lo):]
            for h in rng.choice(np.arange(2, 36), size=3, replace=False):
                errors.append((f_time - pd.Timedelta(hours=int(h)), m, f"error{(k % 4) + 1}"))
            failures.append((f_time, m, comp))
            maint.append((f_time, m, comp))          # replaced at the failure moment
            protected.add(idx)
            k += 1
            f_time += pd.Timedelta(days=10, hours=int(rng.integers(-12, 12)))
        for _ in range(8):                           # background noise errors
            errors.append((times[int(rng.integers(0, len(times)))], m, "error5"))
        keep = rng.random(len(times)) > 0.01
        keep[list(protected)] = True
        for i in np.flatnonzero(keep):
            tel.append((times[i], m, vals["volt"][i], vals["rotate"][i], vals["pressure"][i], vals["vibration"][i]))

    fmt = "%Y-%m-%d %H:%M:%S"

    def frame(rows, cols):
        df = pd.DataFrame(rows, columns=cols).sort_values(["datetime", "machineID"]).reset_index(drop=True)
        df["datetime"] = pd.to_datetime(df["datetime"]).dt.strftime(fmt)
        return df

    return {
        "telemetry": frame(tel, ["datetime", "machineID", "volt", "rotate", "pressure", "vibration"]),
        "machines": machines,
        "maint": frame(maint, ["datetime", "machineID", "comp"]),
        "errors": frame(errors, ["datetime", "machineID", "errorID"]),
        "failures": frame(failures, ["datetime", "machineID", "failure"]),
    }


def write_csvs(directory: Path, data: dict) -> None:
    names = {"telemetry": "PdM_telemetry.csv", "machines": "PdM_machines.csv", "maint": "PdM_maint.csv",
             "errors": "PdM_errors.csv", "failures": "PdM_failures.csv"}
    for k, f in names.items():
        data[k].to_csv(directory / f, index=False)


@pytest.fixture(scope="session")
def synth() -> dict:
    return make_synthetic()


@pytest.fixture(scope="session")
def synth_dir(tmp_path_factory, synth) -> Path:
    d = tmp_path_factory.mktemp("data")
    write_csvs(d, synth)
    return d


@pytest.fixture(scope="session")
def cfg() -> dict:
    return make_test_config()


@pytest.fixture(scope="session")
def ref(synth_dir):
    from plantpulse.features import RefData
    return RefData.from_pdm_csv(synth_dir)


@pytest.fixture(scope="session")
def telemetry(synth) -> pd.DataFrame:
    tel = synth["telemetry"].copy()
    tel["datetime"] = pd.to_datetime(tel["datetime"])
    return tel


@pytest.fixture(scope="session")
def trained(tmp_path_factory, synth_dir, cfg):
    """Train a tiny v2 model once per test session into a temp models/ folder."""
    pytest.importorskip("lightgbm")
    from plantpulse.training import train_and_save

    models = tmp_path_factory.mktemp("models")
    version, bundle_dir, meta = train_and_save(cfg, synth_dir, models, TEST_KEY, feature_set="v2",
                                               monotone=True, version="test-v2", log=lambda *a: None)
    return SimpleNamespace(models=models, version=version, dir=bundle_dir, meta=meta)
