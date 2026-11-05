# New evidence: the "error 24 h before failure" artefact, rule baseline, ablations, bootstrap

Report material (thesis), not part of the running system. Every number below is copied from the JSON
files in this folder, which the scripts in `docs/report/figure_scripts/` produced. Production model =
`models/20261102-005351-v2`. Test period = t >= 2015-11-01, 147,100 rows, 100 machines, 201.4 machine-months.

## Rerun (PowerShell, from the repo root)

```powershell
.venv\Scripts\python.exe docs\report\figure_scripts\dataset_error_pattern.py   # -> error_pattern.json    (~3 s)
.venv\Scripts\python.exe docs\report\figure_scripts\rule_baseline.py           # -> rule_baseline.json    (~15 s)
.venv\Scripts\python.exe docs\report\figure_scripts\ablation_no_errors.py      # -> ablation_no_errors.json (~105 s)
.venv\Scripts\python.exe docs\report\figure_scripts\bootstrap_ci.py            # -> bootstrap_ci.json     (~65 s)
```

The three model scripts share `_pipeline.py`. It rebuilds features, labels, split and the train
down-sampling with the `plantpulse/training.py` functions and the production config snapshot. Training is
in memory only. Nothing is written to `models/`, `data/` or the registry.

## 1. The dataset pattern (`error_pattern.json`)

| | all data | test period |
|---|---|---|
| failures | 761 | 121 |
| with an error on the same machine exactly 24 h before | 743 | 121 |
| ... and that error is the mapped type | 743 | 121 |

Failure component x errorID, exact-24 h pairs (all data). A failure can have more than one error at f-24h.

| | error1 | error2 | error3 | error4 | error5 |
|---|---|---|---|---|---|
| comp1 | **183** | 9 | 9 | 4 | 6 |
| comp2 | 11 | **256** | **256** | 4 | 14 |
| comp3 | 4 | 4 | 5 | **128** | 4 |
| comp4 | 7 | 14 | 14 | 4 | **176** |

The reverse direction is weak. Most errors are **not** followed by a failure:

| error | mapped comp | errors | followed by mapped failure at exactly +24 h | ... within (0, 24 h] | any failure within (0, 24 h] |
|---|---|---|---|---|---|
| error1 | comp1 | 1010 | 18.1 % | 18.6 % | 19.4 % |
| error2 | comp2 | 988 | 25.9 % | 26.2 % | 27.4 % |
| error3 | comp2 | 838 | 30.5 % | 30.8 % | 32.5 % |
| error4 | comp3 | 727 | 17.6 % | 17.9 % | 20.2 % |
| error5 | comp4 | 356 | 49.4 % | 49.7 % | 50.3 % |

At the first reading of the label window (t = f-23 h), the mapped error count in (t-24h, t] is >= 1 for
97.6 % of all failures and 100 % of test failures. At the last label row (t = f), the error has left the
window: 2.0 % of all failures and 0.8 % of test failures.

## 2. Rule baseline vs production model (`rule_baseline.json`)

Rule: warn compX at hour t if its mapped error count in (t-24h, t] >= 1. The scoring uses the same test
rows, labels and functions as training (`ranking_metrics`, `maintenance_metrics`), with threshold 0.5.
The production model's numbers were recomputed in memory and match report.md (PR-AUC to 4 dp, detected
counts and false-alarm episodes).

| comp | method | PR-AUC | ROC-AUC | precision@warn | recall@warn | detected | median lead (h) | false-alarm episodes | FA / machine-month |
|---|---|---|---|---|---|---|---|---|---|
| comp1 | rule | 0.1857* | 0.9700 | 0.1933 | 0.9597 | 30/30 | 23.0 | 116 | 0.576 |
| comp1 | model | 0.9808 | 0.9972 | 0.9526 | 0.9764 | 30/30 | 23.0 | 2 | 0.010 |
| comp2 | rule | 0.1645* | 0.9620 | 0.1714 | 0.9577 | 45/45 | 23.0 | 204 | 1.013 |
| comp2 | model | 0.9914 | 0.9999 | 0.9224 | 0.9953 | 45/45 | 23.0 | 15 | 0.074 |
| comp3 | rule | 0.1282* | 0.9682 | 0.1341 | 0.9552 | 20/20 | 23.0 | 114 | 0.566 |
| comp3 | model | 0.9902 | 1.0000 | 0.9609 | 0.9910 | 20/20 | 23.0 | 2 | 0.010 |
| comp4 | rule | 0.4972* | 0.9767 | 0.5192 | 0.9572 | 26/26 | 23.0 | 22 | 0.109 |
| comp4 | model | 0.9961 | 1.0000 | 0.8759 | 1.0000 | 26/26 | 23.0 | 16 | 0.079 |
| **total** | rule | mean 0.2439* | | | | 121/121 | | 456 | **2.265** |
| **total** | model | mean 0.9896 | | | | 121/121 | | 35 | **0.174** |

\* For a binary score, PR-AUC (average precision) only has two thresholds:
AP = recall x precision + (1 - recall) x prevalence. Here this equals the reported value exactly.
It describes one operating point, not a ranking. Recall@precision>=0.6 is 0 for the rule on every
component, because its single operating point never reaches precision 0.6.

Rows flagged in the test period, rule vs model: comp1 3575 vs 738, comp2 5939 vs 1147, comp3 3177 vs
460, comp4 1119 vs 693.

## 3. Feature-group ablation, trained in memory (`ablation_no_errors.json`)

**Reproduction check: MATCH.** The 38-feature v2 retrained in memory (same seed, split, down-sampling,
LightGBM parameters, monotone rule, calibration and thresholds) gives:

- test PR-AUC identical to metadata.json at full float precision (comp1 0.980824, comp2 0.991394, comp3
  0.990250, comp4 0.996058; mean 0.9896)
- identical warning thresholds
- raw test predictions identical to the shipped `comp*.txt` (max abs difference 0.0)

| variant | features | mean PR-AUC | mean ROC-AUC | detected | FA episodes | FA / machine-month |
|---|---|---|---|---|---|---|
| full v2 (reproduction) | 38 | 0.9896 | 0.9993 | 121/121 | 35 | 0.174 |
| without error counts | 33 | 0.8635 | 0.9963 | 121/121 | 76 | 0.377 |
| without hours_since | 34 | 0.9210 | 0.9984 | 121/121 | 70 | 0.348 |
| only error counts + age + model | 10 | 0.5192 | 0.9827 | 121/121 | 169 | 0.839 |
| (rule baseline, for reference) | - | 0.2439* | 0.9692 | 121/121 | 456 | 2.265 |

Per component (PR-AUC / precision@warning / recall@warning / FA episodes; median lead time is 23.0 h in every cell):

| variant | comp1 | comp2 | comp3 | comp4 |
|---|---|---|---|---|
| full v2 | 0.9808 / 0.9526 / 0.9764 / 2 | 0.9914 / 0.9224 / 0.9953 / 15 | 0.9902 / 0.9609 / 0.9910 / 2 | 0.9961 / 0.8759 / 1.0000 / 16 |
| no error counts | 0.8494 / 0.7371 / 0.9736 / 32 | 0.8110 / 0.7561 / 0.9887 / 22 | 0.8882 / 0.7922 / 1.0000 / 9 | 0.9055 / 0.7402 / 1.0000 / 13 |
| no hours_since | 0.8838 / 0.8307 / 0.9333 / 23 | 0.8960 / 0.9169 / 0.9548 / 25 | 0.9481 / 0.8455 / 0.9574 / 20 | 0.9561 / 0.9504 / 0.9473 / 2 |
| errors + static only | 0.2370 / 0.2000 / 0.9597 / 111 | 0.8751 / 0.8562 / 0.9577 / 9 | 0.3063 / 0.3203 / 0.9552 / 37 | 0.6585 / 0.6499 / 0.9572 / 12 |

Warning thresholds chosen on validation:

| variant | comp1 | comp2 | comp3 | comp4 |
|---|---|---|---|---|
| full | 0.085 | 0.055 | 0.060 | 0.090 |
| no error counts | 0.010 | 0.085 | 0.070 | 0.050 |
| no hours_since | 0.050 | 0.065 | 0.080 | 0.090 |
| errors + static | 0.010 | 0.010 | 0.010 | 0.010 |

0.010 is the lowest value on the threshold grid.

## 4. Machine-level bootstrap, 1000 resamples, seed 42 (`bootstrap_ci.json`)

Resampling unit: the 100 test machines, drawn with replacement. Each drawn machine brings its whole
test row block. Intervals are 95 % percentile intervals. No resample lacked positives for any component.

| quantity | point (full test) | 95 % CI |
|---|---|---|
| model PR-AUC comp1 | 0.9808 | 0.9726 - 0.9880 |
| model PR-AUC comp2 | 0.9914 | 0.9875 - 0.9947 |
| model PR-AUC comp3 | 0.9902 | 0.9845 - 0.9954 |
| model PR-AUC comp4 | 0.9961 | 0.9943 - 0.9974 |
| model mean PR-AUC | 0.9896 | 0.9868 - 0.9923 |
| model false alarms / machine-month (total) | 0.174 | 0.089 - 0.273 |
| rule false alarms / machine-month (total) | 2.265 | 2.051 - 2.488 |
| paired difference model - rule | -2.091 | -2.334 - -1.857 |

Per-component false-alarm intervals are in the JSON.

## What this shows (factual reading)

- The error log carries most of the timing signal. For every test failure, the mapped error is in the
  feature window from the first label hour. The rule alone therefore detects 121/121 failures with a
  median lead of 23 h, the same detection and lead time as the model.
- The rule is not a good detector, though. Only 18-49 % of errors are followed by a failure, so the rule
  raises 456 false-alarm episodes (2.265 per machine-month) against the model's 35 (0.174). That is about
  13 times fewer false alarms for the model. The bootstrap intervals do not overlap.
- Removing the error counts lowers mean PR-AUC from 0.9896 to 0.8635 and roughly doubles false alarms
  (0.174 to 0.377 per machine-month). Detection stays at 121/121, so the sensor and maintenance features
  carry the failure signal on their own as well.
- Error counts plus static features alone reach mean PR-AUC 0.5192. Most of the model's precision comes
  from combining sensor windows and hours_since with the error counts.
- Lead time is 23.0 h in every variant and in the rule. It is capped by the 24 h label/detection window,
  so it cannot show earlier warning.
