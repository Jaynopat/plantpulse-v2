"""Build the replay file for the live demo from the held-out TEST period. Phase 2.

Run from the repo root:   python -m ml.prep_data_v2 [--machines 1,2,3] [--n 5] [--rate 5]

Writes data/telemetry_replay.csv: the test period (from val_end) plus a 168 h warm-up before
it (so rolling features are complete when the test period starts), for the N machines with the
most test-period failures (or the --machines you choose). The model never trained on these
readings. Rows are sorted by time, machines interleaved, like a real stream.
Columns: datetime (ISO YYYY-MM-DDTHH:MM:SS), machineID, volt, rotate, pressure, vibration, model, age.
Prints every failure in the replay window, so you know when alerts should appear.
"""

from __future__ import annotations

import argparse

import pandas as pd

from plantpulse.config import ROOT, load_config


def main() -> None:
    ap = argparse.ArgumentParser(description="Build data/telemetry_replay.csv from the test period.")
    ap.add_argument("--machines", help="comma-separated machine IDs (default: most test failures)")
    ap.add_argument("--n", type=int, default=5, help="number of machines when --machines is not given")
    ap.add_argument("--rate", type=float, default=5.0, help="replay speed in messages/second (for timings)")
    args = ap.parse_args()

    cfg = load_config()
    data = ROOT / cfg["data"]["dir"]
    val_end = pd.Timestamp(cfg["data"]["val_end"])
    warmup_h = int(cfg["features"]["history_h"])
    start = val_end - pd.Timedelta(hours=warmup_h)

    tel = pd.read_csv(data / "PdM_telemetry.csv", parse_dates=["datetime"])
    machines = pd.read_csv(data / "PdM_machines.csv")
    failures = pd.read_csv(data / "PdM_failures.csv", parse_dates=["datetime"])
    test_fail = failures[failures["datetime"] >= val_end]

    if args.machines:
        ids = [int(x) for x in args.machines.split(",")]
    else:
        counts = test_fail.groupby("machineID").size().reset_index(name="n")
        ids = counts.sort_values(["n", "machineID"], ascending=[False, True])["machineID"].head(args.n).tolist()

    rows = tel[tel["machineID"].isin(ids) & (tel["datetime"] >= start)]
    rows = rows.merge(machines, on="machineID", how="left").sort_values(["datetime", "machineID"])
    rows = rows[["datetime", "machineID", "volt", "rotate", "pressure", "vibration", "model", "age"]]
    out = data / "telemetry_replay.csv"
    rows.to_csv(out, index=False, date_format="%Y-%m-%dT%H:%M:%S", float_format="%.6f")

    secs = len(rows) / args.rate
    print(f"Wrote {out.relative_to(ROOT).as_posix()}: {len(rows)} rows, machines {ids}")
    print(f"Window: {rows['datetime'].min():%Y-%m-%d %H:%M} -> {rows['datetime'].max():%Y-%m-%d %H:%M} "
          f"(warm-up {warmup_h} h, test period from {val_end:%Y-%m-%d})")
    print(f"Replay time at {args.rate:g} msg/s: about {secs / 60:.0f} minutes\n")

    fl = test_fail[test_fail["machineID"].isin(ids)].sort_values("datetime")
    print(f"Failures in the replay window ({len(fl)}) - alerts should appear in the 24 h BEFORE each:")
    print(f"  {'failure time (UTC)':<20} {'machine':>7} {'component':>9}   replay clock (approx.)")
    times = rows["datetime"].to_numpy()
    for r in fl.itertuples(index=False):
        n_before = int((times < r.datetime.to_datetime64()).sum())
        mm, ss = divmod(int(n_before / args.rate), 60)
        print(f"  {r.datetime:%Y-%m-%d %H:%M}     {r.machineID:>7} {r.failure:>9}   ~{mm:3d} min {ss:02d} s")


if __name__ == "__main__":
    main()
