# Model report - 20261102-005351-v2

- Feature set: **v2** (38 features)
- Monotone constraints: **yes**
- Trained at: 2026-11-02T00:54:25-05:00  |  git commit: ad8deaa
- Label: component fails within the next 24 h

## Data split (time-based, 24 h embargo)

| split | from | to | rows | comp1 positive rows | comp2 positive rows | comp3 positive rows | comp4 positive rows |
|---|---|---|---|---|---|---|---|
| train (after down-sampling) | 2015-01-01 06:00 | 2015-08-30 23:00 | 125352 | 3366 | 4019 | 2164 | 2922 |
| validation | 2015-09-01 00:00 | 2015-10-30 23:00 | 144000 | 497 | 1080 | 473 | 720 |
| test | 2015-11-01 00:00 | 2016-01-01 06:00 | 147100 | 720 | 1063 | 446 | 607 |

Healthy rows down-sampled to 20% in train only.

## Thresholds (chosen on validation, calibrated probabilities)

| component | warning | critical | critical fallback used | scale_pos_weight |
|---|---|---|---|---|
| comp1 | 0.085 | 0.085 | no | 36.24 |
| comp2 | 0.055 | 0.055 | no | 30.19 |
| comp3 | 0.060 | 0.060 | no | 50.00 |
| comp4 | 0.090 | 0.090 | no | 41.90 |

## Test metrics (held-out period, from 2015-11-01)

| component | PR-AUC | ROC-AUC | precision@warning | recall@warning | recall@precision>=0.6 | test positive rows |
|---|---|---|---|---|---|---|
| comp1 | 0.9808 | 0.9972 | 0.9526 | 0.9764 | 0.9944 | 720 |
| comp2 | 0.9914 | 0.9999 | 0.9224 | 0.9953 | 0.9972 | 1063 |
| comp3 | 0.9902 | 1.0000 | 0.9609 | 0.9910 | 1.0000 | 446 |
| comp4 | 0.9961 | 1.0000 | 0.8759 | 1.0000 | 1.0000 | 607 |

**Mean PR-AUC: 0.9896**  |  Mean ROC-AUC: 0.9993

## Maintenance-level metrics (test)

Test period = 201.4 machine-months.

| component | failures | detected | median lead time (h) | false-alarm episodes | false alarms per machine-month |
|---|---|---|---|---|---|
| comp1 | 30 | 30 | 23.0 | 2 | 0.010 |
| comp2 | 45 | 45 | 23.0 | 15 | 0.074 |
| comp3 | 20 | 20 | 23.0 | 2 | 0.010 |
| comp4 | 26 | 26 | 23.0 | 16 | 0.079 |

**Total: 121 of 121 test failures detected.**

## Notes

- Dataset: Microsoft Azure Predictive Maintenance - synthetic, hourly; vibration is one averaged value.
- All metrics use the calibrated probabilities the live system uses (ties from isotonic calibration can lower PR-AUC slightly versus raw scores).
- A failure counts as detected if any reading in the 24 h before it reaches the warning threshold.
- Numbers in this file are produced by code; do not edit by hand.
