# Model comparison - v2 features vs v1 features vs no monotone constraints

Phase 2 results (RQ1). **Every number in the tables below is copied from the three
`models/<version>/report.md` files** produced by `python -m ml.train_v2` on 2026-11-02.
Rows marked *derived* are simple arithmetic on those numbers (shown how).

| Run | Version folder | Command |
|---|---|---|
| **v2** (production) | `models/20261102-005351-v2` | `python -m ml.train_v2` |
| v1 features (ablation) | `models/20261102-005437-v1` | `python -m ml.train_v2 --feature-set v1` |
| v2 no monotone (ablation) | `models/20261102-005515-v2-nomono` | `python -m ml.train_v2 --no-monotone` |

All three runs use the same v2 pipeline: time-based split (train Jan-Aug, validation Sep-Oct,
test Nov-Dec 2015, 24 h embargo), isotonic calibration, cost-based thresholds. Only the
features / constraints differ. Test period = 201.4 machine-months, 121 component failures.

## Summary

| Metric (test) | v2 | v1 features | v2 no monotone |
|---|---|---|---|
| Mean PR-AUC | **0.9896** | 0.2491 | 0.9911 |
| Mean ROC-AUC | 0.9993 | 0.9880 | 0.9988 |
| Failures detected | 121 / 121 | 121 / 121 | 121 / 121 |
| False-alarm episodes (all components) *derived: sum* | 35 | 651 | 39 |
| False alarms per machine-month (all components) *derived: episodes / 201.4* | 0.174 | 3.232 | 0.194 |

## PR-AUC per component

| Component | v2 | v1 features | v2 no monotone |
|---|---|---|---|
| comp1 | 0.9808 | 0.1903 | 0.9870 |
| comp2 | 0.9914 | 0.2286 | 0.9935 |
| comp3 | 0.9902 | 0.2853 | 0.9871 |
| comp4 | 0.9961 | 0.2924 | 0.9967 |

## Detected failures and median lead time per component

| Component | Failures | v2 detected | v1 detected | no-mono detected | Median lead time (h), all three runs |
|---|---|---|---|---|---|
| comp1 | 30 | 30 | 30 | 30 | 23.0 |
| comp2 | 45 | 45 | 45 | 45 | 23.0 |
| comp3 | 20 | 20 | 20 | 20 | 23.0 |
| comp4 | 26 | 26 | 26 | 26 | 23.0 |

## False alarms per machine-month per component

| Component | v2 | v1 features | v2 no monotone |
|---|---|---|---|
| comp1 | 0.010 | 1.296 | 0.040 |
| comp2 | 0.074 | 1.187 | 0.074 |
| comp3 | 0.010 | 0.278 | 0.010 |
| comp4 | 0.079 | 0.472 | 0.070 |

## Precision / recall at the warning threshold

| Component | v2 precision | v2 recall | v1 precision | v1 recall | no-mono precision | no-mono recall |
|---|---|---|---|---|---|---|
| comp1 | 0.9526 | 0.9764 | 0.1772 | 0.8375 | 0.9309 | 0.9917 |
| comp2 | 0.9224 | 0.9953 | 0.2101 | 0.9708 | 0.9250 | 0.9981 |
| comp3 | 0.9609 | 0.9910 | 0.2747 | 0.9776 | 0.9590 | 0.9955 |
| comp4 | 0.8759 | 1.0000 | 0.2531 | 0.9852 | 0.8926 | 1.0000 |

## What the numbers say (draft for Chapter 5)

1. **v2 features vs v1 features (RQ1).** Every failure is caught with either feature set, so the
   difference is in false alarms. With v1 features, only about 1 in 4 to 1 in 6 warnings is real
   (precision 0.18-0.27), giving 651 false-alarm episodes (3.23 per machine-month). With v2 features,
   precision is 0.88-0.96 and there are 35 episodes (0.17 per machine-month), about 19x fewer.
   Mean PR-AUC rises from 0.249 to 0.990.
2. **Which v2 addition helps cannot be separated from this experiment.** The v1 set lacks three
   things at once: the 168 h window, error counts and hours since maintenance. Saying "error
   features caused the gain" would need a further ablation.
3. **Monotone constraints cost almost nothing in accuracy:** mean PR-AUC is 0.9896 with and
   0.9911 without (-0.0015), and false alarms are 35 vs 39 episodes. Their purpose is
   robustness to manipulation, which is tested in Phase 7, not accuracy.
4. **Lead time cannot tell the runs apart.** A failure counts as detected only from readings in
   the 24 h before it, so the earliest possible lead time is 23 h (the first hourly reading in that
   window). All three runs hit that ceiling.
5. **v1 features: no critical threshold reached precision 0.8 on validation**, so every component
   used the agreed fallback. With v2 features precision is already >= 0.8 at the warning
   threshold, so **critical = warning** for all four components (see limitation below).

## Limitations to state honestly

- The Azure dataset is **synthetic and hourly**. Failures are preceded by strong, clean signals
  (for example a shift in the 24 h mean of one sensor). Near-perfect scores like these are not
  expected on real plant data and should not be presented as such.
- A leak check was run (2026-11-02): errors at the same hour as a failure are rare (4 of 3,919
  errors), and hours-since-maintenance excludes the replacement logged at the failure moment
  (tested in `tests/test_features_parity.py`). The models lean mainly on the 24 h sensor means
  (e.g. comp1: volt_mean_24h carries 88% of the gain). No leak was found, but "no leak found"
  is not proof that none exists.
- The "v1 features" run is the v1 feature set trained in the v2 pipeline. It is **not** the v1
  system itself, whose random 75/25 split inflated its results.
- Because critical = warning in the production model, every model-based WARNING is also
  CRITICAL. The severity levels only differ through the vibration rule layer (Phase 3).
