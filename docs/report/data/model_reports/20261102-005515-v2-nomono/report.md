# Model report - 20261102-005515-v2-nomono

- Feature set: **v2** (38 features)
- Monotone constraints: **no**
- Trained at: 2026-11-02T00:55:47-05:00  |  git commit: ad8deaa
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
| comp2 | 0.010 | 0.010 | no | 30.19 |
| comp3 | 0.010 | 0.010 | no | 50.00 |
| comp4 | 0.010 | 0.010 | no | 41.90 |

## Test metrics (held-out period, from 2015-11-01)

| component | PR-AUC | ROC-AUC | precision@warning | recall@warning | recall@precision>=0.6 | test positive rows |
|---|---|---|---|---|---|---|
| comp1 | 0.9870 | 0.9986 | 0.9309 | 0.9917 | 0.9972 | 720 |
| comp2 | 0.9935 | 0.9990 | 0.9250 | 0.9981 | 0.9981 | 1063 |
| comp3 | 0.9871 | 0.9977 | 0.9590 | 0.9955 | 0.9955 | 446 |
| comp4 | 0.9967 | 1.0000 | 0.8926 | 1.0000 | 1.0000 | 607 |

**Mean PR-AUC: 0.9911**  |  Mean ROC-AUC: 0.9988

## Maintenance-level metrics (test)

Test period = 201.4 machine-months.

| component | failures | detected | median lead time (h) | false-alarm episodes | false alarms per machine-month |
|---|---|---|---|---|---|
| comp1 | 30 | 30 | 23.0 | 8 | 0.040 |
| comp2 | 45 | 45 | 23.0 | 15 | 0.074 |
| comp3 | 20 | 20 | 23.0 | 2 | 0.010 |
| comp4 | 26 | 26 | 23.0 | 14 | 0.070 |

**Total: 121 of 121 test failures detected.**

## Notes

- Dataset: Microsoft Azure Predictive Maintenance - synthetic, hourly; vibration is one averaged value.
- All metrics use the calibrated probabilities the live system uses (ties from isotonic calibration can lower PR-AUC slightly versus raw scores).
- A failure counts as detected if any reading in the 24 h before it reaches the warning threshold.
- Numbers in this file are produced by code; do not edit by hand.
