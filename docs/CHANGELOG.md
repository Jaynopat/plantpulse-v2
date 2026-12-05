# PlantPulse v2 - Changelog

## Examiner revisions (2026-12-03)

- Signature PDFs (2026-12-05): docs/revision_dec/add_signature_fields.py writes PlantPulse_Approval_Record_for_signature.pdf (signature + date fields for supervisor, second reader, examiner, department chair, graduate office) and PlantPulse_Project_for_signature.pdf (supervisor signature + date in Appendix D, last page). Page text otherwise unchanged; source PDFs untouched.
- Examiner-style review (2026-12-04): three independent read-only reviews (examiner items, slides vs report, report
  internal consistency). Verified findings fixed in all three documents:
  - Report: error-code timing (mapped error is in 23 of 24 positive rows + the hour before; M037 first flag at f-24);
    abstract/contributions no longer overclaim (5 broker attacks run; vibration-only attack evaded neither model;
    crash recovered by restart, not fixed); poisoning qualification added to 8.3, 8.7, 9.1; A2 wording (62 in
    sequence + Phase 4 re-run = 64/64); D.3/C2 independence reworded; Section 7.5 tests sentence; Appendix A
    out-of-scope split + early-life caveat; 1.7 appendix list; 4.1 counts (6/3/4); v1 inflation hedged; Table 8.3
    principles 1, 5, 7; Table 5.6 rule TN 574,470; Table 3.6 LightGBM 4.5.0/4.6.0; R2b result; maintenance count;
    risk bands T1-T5; Frénay, Rolls-Royce; smaller wording fixes. Still 124 pages.
  - Slides: 53 fixes (research questions -> project objectives, slide 4 reference, slide 26 evasion and outages,
    slide 15 studies match 2.3, slide 11 assets = Table 2.1 + notes, slide 16 split wording, sources, notes).
  - Response (Jane's Word file, edited in place): A1 grammar, A3, B1, B3, B4, C1, C2(a), D2 page numbers.
  - Scripted check: no leftovers, all new text present; 0.5192 duplicate verified as two different source values.

- Wording: 'thesis' -> 'project report' (applied project) in slides, speaker notes, report Appendix D and the response. Response doc: section signs, arrows, en/em dashes, multiplication signs and curly quotes replaced with keyboard characters (edited in Jane's open Word file). Report still 124 pages, so the response page numbers are unchanged.

- Submit-ready cleanup: repository file paths removed from the thesis (§1.7, §5.6, Table 5.7 note, Appendix A note, D.4) and the slide source notes (slides 16, 18, 19, 23-27), which now cite thesis tables and sections. Response doc edited directly in Word (Jane's master copy): paths removed from A4/B2/B3, last 'Other corrections' item dropped, page numbers re-checked against the 124-page PDF. Scan: no repository paths, CLAUDE.md or old title left in the 4 revised PDFs.

- Title consistency (D1): response letter header now uses the full new title; added docs/revision_dec/apply_approval_title.py, which writes PlantPulse_Approval_Record_revised.docx/.pdf with the new title (original untouched); study guide, build_defence.py and REPORT_UPDATE_PROMPT.md updated. Check: all 4 revised PDFs contain the new title and 0 instances of "Failure Prevention".
- Written defence: examiner items A1-A5, B1-B4, C1-C2, D1-D2 answered in
  `docs/revision_dec/PlantPulse_Response_to_Examiner.docx/.pdf`.
- Thesis: `docs/revision_dec/PlantPulse_Project_revised.docx/.pdf` (125 pages), built from the submitted 30 Nov
  copy by `apply_thesis_edits.py` (originals kept as `*_submitted.*`). Slides: `PlantPulse_Presentation_revised.pptx/.pdf`
  via `apply_slide_edits.py`.
- New evidence: `persistence_episodes.py/.json` (false alarms after the 3-reading rule: 35 -> 18 episodes,
  0.089/machine-month; 121/121 detected; median lead 22 h; with hysteresis close 12), `early_life_failures.py/.json`
  (13/761 failures within 30 days of the same part's replacement, none in test), model reports copied to
  `docs/report/data/model_reports/` (models/ is git-ignored).
- Press releases re-checked (BMW 27 Nov 2023; Siemens 4 Sep 2025); Klutke et al. (2003) verified on Crossref.
- Still for Jane: supervisor signature in Appendix D; push the repository and give examiners access; confirm
  the title change with Professor Badreldin.

## Master's thesis draft (2026-11-04/05)
- `docs/report/`: full thesis draft from Markdown chapters (`chapters/00`-`17`), built to Word by
  `scripts/build_report.ps1` (pandoc 3.5 via pypandoc-binary, APA 7 CSL, `reference.docx` styles, post-processing
  for Roman/Arabic page numbers, TOC/List of Figures/List of Tables fields, full-width tables) ->
  `docs/report/build/PlantPulse_Thesis.docx` (+ `.pdf` with `-Pdf`). Approval Record draft filled from the template
  (`build/Approval_Record_DRAFT.docx`, unsigned).
- References: 101 entries, all cited; 77 verified on Crossref (`tools/verify_refs.py`, log in `data/crossref_log.json`),
  24 standards/software/no-DOI papers verified on publisher pages (`references_manual.bib`); ISO standards could not be
  verified (iso.org blocks scripts) and are listed in `citations_todo.md`.
- Figures: 18 PNGs at 300 dpi from `figure_scripts/` (diagrams drawn in matplotlib; no Mermaid renderer available).
  Recomputed test PR-AUC matches report.md to 4 decimals.
- New evidence after examiner review round 1 (`data/NEW_EVIDENCE.md`): 743/761 failures (121/121 test) have the
  mapped error exactly 24 h before (synthetic-generator artefact); an error-code rule also detects 121/121 but with
  2.265 false alarms per machine-month vs the model's 0.174 (bootstrap 95% CI 0.089-0.273); without error features
  PR-AUC 0.8635. In-memory retrain reproduced the production model exactly. RQ1 reworded accordingly.
- Reviews: `review_round1.md`, `review_round2.md`; audits `build/audit_report.md`, `build/integrity_audit.md`.
- Tests: pytest 80 passed; check_phase 1, 2, 5-8 PASS today, 3 partial (reset checks skipped on purpose), 4 from FINAL_CHECKS.
- `.gitignore`: build intermediates ignored; `docs/report/data/` un-ignored (the `data/` rule matched it).

## Report material (2026-11-04)
- `docs/report/02_system_architecture.md`: draft "System architecture v2" section (~850 words) + component
  table; facts checked against compose files, flow builder, API, service, requirements, results docs;
  uncertain items marked [CHECK].
- `docs/architecture.mmd`: Mermaid diagram with trust zones (simulated plant/OT, broker, IT, people).
  Not rendered here (renderer download blocked) - preview at mermaid.live.
- `docs/report/examiner_questions.md`: 10 hard defence questions with answers + number quick-reference.
- `docs/architecture.mmd`: switched to a vertical (top-to-bottom) layout for readability.
- `docs/demo/DEMO_SCRIPT.md`: timed 10-minute live-demo recording script (setup, click path, narration,
  expected alert times from the replay CSV + failures table, live attack + model-tamper demo, recovery plan).

## Solution overview deck (2026-11-03)
- `docs/presentation/build_overview.py` builds a SEPARATE `PlantPulse_v2_overview.pptx` (16 slides: title + 15
  content slides of no more than 1 minute each, notes on every slide): at a glance, architecture with tool names,
  one slide per tool (what it is, its job, why chosen, alternatives considered) for MQTT/HiveMQ, Node-RED, FastAPI,
  TimescaleDB, Grafana/Prometheus, Docker + security toolkit; data and features; LightGBM and why; training and
  trust pipeline; decisions and alerts; security threat/control table; results; summary.
- Re-uses build_presentation.py helpers and facts without modifying it (the committed final deck is unchanged).
  `.gitignore`: Office lock files (`~$*`).

## Capstone presentation (2026-11-03)
- `docs/presentation/build_presentation.py` builds `PlantPulse_v2_presentation.pptx` (24 slides, 16:9, about 15 min,
  speaker notes with timings on every slide): introduction, background (v1 -> v2, tools, architecture diagram,
  decision service), related work (industry practice, ISO 13374 / IEC 62443 mapping, research), methodology,
  results, technical challenges, future work, summary, references, Q&A, appendix (evaluation.png).
- Every project number is read from code-produced files (models/*/metadata.json, experiments/results/*.csv,
  docs/FINAL_CHECKS.md, CHANGELOG, data row counts); the real-alert slide uses
  `evidence_example_alert.json`, exported read-only by `export_alert_evidence.py` (M037 comp4: alert 22 h before
  the failure). Traceability check: every slide number found in those files (except standard IDs, citation years,
  the computed row count and rounded values).
- Calibration claim deliberately worded "tracks real failure rates" - the test-month calibration curve is noisy in
  the middle range (appendix). python-pptx 1.0.2 added to requirements-dev.txt (docs only).

## Final verification run (2026-11-03)
- One uninterrupted run of pytest + `check_phase.py 1..8` on the live stack, recorded unedited in
  `docs/FINAL_CHECKS.md`: pytest 80 passed; P1 16/16, P2 8/8, P3 8/8, P5 8/8, P6 7/7, P7 3/3, P8 5/5.
- P4 was 7/9 in the sequence (expected: P3's last check resets the service, so there is no telemetry yet);
  after pressing 'Start replay v2' P4 was 9/9 (268 predictions, production model, 0 OUT_OF_ORDER).
- Secrets not rotated (would invalidate signed model bundles and recorded results; rotate after the defence).

## Phase 8 - Containerised decision service (2026-11-03)

### Built
- `api/Dockerfile`: python:3.12-slim + libgomp1 (LightGBM), the pinned requirements.txt, code + config only,
  non-root uid 10001, HEALTHCHECK on /health (Python urllib - no curl in slim), uvicorn on 0.0.0.0 INSIDE the
  container (published on 127.0.0.1 only). Image 861 MB.
- `.dockerignore`: .env, nodered.env, metrics_token, broker/, data/, models/, .venv/, nodered/userdir/, .git/,
  keys/certificates are never in the build context.
- `docker-compose.yml` service `api`, profile `container`: read_only + tmpfs /tmp, cap_drop ALL,
  no-new-privileges, 127.0.0.1:8000, `./models` mounted read-only, ONLY the 10 variables the API reads
  (PP_DB_HOST=timescaledb), waits for a healthy database. Node-RED / Prometheus URLs unchanged.
- `scripts/check_phase.py` Phase 8: container hardening, write refused + uid inside, environment whitelist
  (names only), image free of secrets / model files, serving model verified + startup audited.
- Command note: the guide's `docker compose --profile container up -d --build` alone would recreate HiveMQ on
  plain 1883; always pass both compose files.

### Bug found by the container and fixed
- First start crash-looped: `Form data requires "python-multipart"`. fastapi 0.111 installed it automatically;
  after the Phase 6 upgrade to 0.146 it is no longer a dependency, but the local .venv still had the old copy, so
  pytest and local uvicorn kept working. Added `python-multipart==0.0.32` to requirements.txt (latest release
  at least 2 weeks old; local .venv had 0.0.33 -> aligned to 0.0.32); pip-audit: no known vulnerabilities.

### Test results
- `check_phase 8`: **5/5 PASS** (healthy, uid 10001, read-only rootfs - write refused, cap_drop ALL,
  no-new-privileges, 127.0.0.1:8000, models ro; 10 variables only; 0 secret/model files in the image; model
  20261102-005351-v2 verified at container start, db connected).
- `check_phase 3` against the container: **8/8 PASS**. `check_phase 4` with a replay through the container:
  **9/9 PASS** (233 predictions, production model, 38 features). check_phase 6 Prometheus target up via
  host.docker.internal; 8000 not reachable from the LAN address. pytest: all 80 tests pass.

## Phase 7 - Security experiments (2026-11-03)

### Built
- `experiments/attack_spoof.py` now has three runs: `--baseline` (temporary plain HiveMQ on 127.0.0.1:18830 =
  the Phases 1-4 broker; live system untouched), default (secured system), `--stolen-device-key`. Passwords
  and keys are read from .env - NOT passed on the command line as the phase guide suggested (shell history /
  process list). `scripts/check_phase.py` MqttProbe got a plain-MQTT option for the baseline.
- `experiments/common.py`: builds the dataset with exactly the steps of `train_and_save` (features, labels,
  split, embargo, 20% healthy down-sampling) and trains/evaluates one component the same way.
- `experiments/poisoning.py`: label swaps in TRAIN only (p% of positives -> healthy + the same number of
  healthy -> failing), out-of-fold screening defence with machine-grouped folds; clean val/test metrics.
- `experiments/evasion.py`: greedy feature-space attack on sensor features (budgets 0.5/1/2 train sd), on
  true positives warned by BOTH the monotone production model and the -nomono model; attackers free,
  inflate-only and inflate-vibration-only. The last one was added after the first fast run showed that
  inflate-only also moves volt/rotate/pressure features, which are unconstrained in both models - so it did
  not test the monotone claim of CLAUDE.md s.5; inflate-vibration-only tests exactly that claim.
- `experiments/RESILIENCE_TESTS.md` (R1-R6 steps, evidence SQL) + `experiments/results/resilience.csv`.
- `experiments/make_results.py` -> `docs/results_security.md`: every number copied from a results CSV;
  wording that depends on results is computed from the same numbers. `check_phase 7` verifies traceability
  (tested: an invented "0.0377" is caught).
- Old Phase 5 `attack_spoof.csv` replaced by the three tier files.

### Results (full runs; numbers from experiments/results/*.csv)
- Spoofing: baseline 0 of 6 attacks blocked; secured 11 of 11 blocked; stolen key 2 of 2 blocked + L1 limitation.
- Poisoning (400 trees, 5 folds): PR-AUC 0.9896 -> 0.9443 at flip rate 0.5, all 121 test failures detected at
  every rate. OOF screening raised PR-AUC at 0.05-0.4, lowered it at 0.5 (removed 7038 clean rows), cost on
  clean data (0.9896 -> 0.9773, 908 clean rows removed), and gave more false alarms at 0.0 and 0.2-0.4.
  **Partial defence - negative results kept.**
- Evasion (400 targets): inflate-vibration-only left the monotone model's mean risk unchanged (0.9724 at every
  budget) - the guarantee holds; it lowered the unconstrained model's risk (0.9751 -> 0.9637) but evaded 0.
  Free attacker at 2.0 sd: success 0.805 monotone vs 0.65 unconstrained - **monotone is NOT a general
  robustness defence (negative result kept).**
- Resilience: R1 PASS (Phase 4 numbers), R5 PASS (tampered copy + wrong key refused), R6 PASS (v1 promotion
  refused, 0.2491 vs 0.9896). R2-R4: by hand (Jane).
- `check_phase 7`: 2/3 PASS (files, traceability: 105 numbers); resilience pending R2-R4.
- **R2 (Jane, by hand): FAIL (finding).** Stopping the database crashed Node-RED (`[red] Uncaught Exception:
  terminating connection due to administrator command`): node-red-contrib-postgresql 0.15.4 gives a pool
  connection that is busy with a query no error listener (newest 0.16.2 has the same code). API stayed up
  (/ready db false). **Fix (Jane chose option 1): `scripts/start-nodered.ps1` supervisor** - restart after a
  crash (5 s), log to `nodered/userdir/restarts.log`, Ctrl+C / clean stop really stops, give up after 5 crashes
  in 10 min, `-NoRestart` to disable. **R2b (Claude): PASS (with limitation)** - killed process back after 9.1 s
  and logged; 4 further 60 s database stops: 0 crashes (timing race); storing resumed (147 readings in 30 s after
  a new replay); readings during the outage are lost (not buffered).
- **R3 (Jane): PARTIAL (data lost).** Broker stopped ~60 s: both MQTT nodes reconnected by themselves, 0
  rejections, first reading per machine SUSPECT GAP; **292 readings lost** (58-59 replay hours per machine) -
  the edge MQTT node does not queue while disconnected (store-and-forward = improvement).
- **Bug found during R3 and fixed:** the "5 msg/s" queue held 29,302 messages - every Start replay ADDED a
  full copy of the CSV behind the old one (Claude's R2b/R2c tests pressed it several times), so the 2015 clock
  would jump backwards. `01_prepare_reset.js` now has 2 outputs: out1 `{reset: true}` empties the 5 msg/s
  queue, out2 the /admin/reset call (test updated to assert the reset message; flow regenerated; deployed via
  admin API, `nodes` deploy). Verified: right after Start replay the stored readings begin at 2015-10-25 00:00.
- **R4 (Jane): PASS.** Seq continued across a Node-RED restart (M021 13559 -> M020 13609), 0 rejections, 259 readings
  stored after the restart (all OK); Ctrl+C stopped cleanly (supervisor did not restart).

## Phase 6 - Monitoring, drift, CI (2026-11-02). MLflow: skipped (optional; Jane's decision)

### Built
- `grafana/provisioning/`: TimescaleDB datasource as `pp_readonly` (password from container env) +
  Prometheus; dashboards provider -> folder "PlantPulse". Empty `plugins/`, `alerting/` keep the log clean.
- `grafana/dashboards/plantpulse_v2.json` (uid pp2-main, UTC, fixed range 2015-10-25 .. 2016-01-01):
  stats (failures warned, alerts, machine-hours, rejected), failure risk + vibration per machine, "Did we warn
  in time?", alerts, data quality, rejected messages (by reason + latest), technician feedback, feature drift,
  and a Prometheus "Service health" row (last 1 h of real time: up, model version, scoring rate, p95, rejections).
- "Did we warn in time?": one row per real failure of the replayed machines in the TEST period (after the
  168 h warm-up); WARNED = an alert for the same machine + component was open in the 24 h before the failure
  (label horizon); lead_hours; `machine_alert_was_for` shows another component's alert on the same machine.
- `docker-compose.yml`: Grafana provisioning mounts; `prometheus` (v2.54.1) under profile `monitoring`,
  127.0.0.1:9090. `monitoring/prometheus.yml` scrapes `host.docker.internal:8000/metrics` with
  `credentials_file` (git-ignored `monitoring/metrics_token`, written by gen_secrets.py). Tested: a container
  reaches the 127.0.0.1-only API this way, so uvicorn does NOT need `--host 0.0.0.0` (that would expose it).
- `scripts/drift_report.py`: PSI per feature (same bin rule as training) of the production model's live
  features (one row per machine-hour) vs the validation reference; writes drift_metrics as pp_api.
  Bug found by check_phase 6 and fixed: autocommit gave every row its own now(); one run now shares one timestamp.
- `.github/workflows/ci.yml`: secret check (no secret/generated files tracked, no private key, no real
  secret values), pytest (Python 3.12 + Node 20), bandit (-ll), pip-audit. `contents: read` only.
- bandit: 3 false positives marked `# nosec B608` with the reason (constant table names, values parametrised);
  PKCS#12 SHA1 MAC marked `# nosec B303` (Java compatibility, CLAUDE.md s.7).
- `scripts/check_phase.py`: Phase 6 checks (datasources + health, dashboard + panels, every SQL panel run
  THROUGH Grafana, Prometheus target UP + model version, drift rows for all features, CI file + its secret
  step run locally, broker still TLS-only).

### Test results
- **check_phase 6: 7/7 PASS.** Grafana: 13 SQL panels OK. **Did we warn in time: 13 of 15 failures
  warned, lead time 21-22 h each**; the 2 MISSED (M015 comp4 2015-11-01, M013 comp1 2015-12-22) failed at
  the same moment as another component on the same machine whose alert was open (comp2) - limitation of
  one open alert per machine. Prometheus target up, pp_model_info = 20261102-005351-v2.
- Drift (8,182 live machine-hours): sensor/error features OK=28, WARN=1 (pressure_mean_168h PSI 0.141),
  DRIFT=0; machine-level features (age, is_model*, hours_since_*) DRIFT because 5 of 100 machines are replayed.
- Regression: pytest 80 passed; check_phase 1 16/16, 5 8/8.
- **pip-audit found 15 known vulnerabilities in 4 pinned packages** (lightgbm 4.5.0 RCE via malicious model
  file CVE-2024-43598; python-dotenv 1.0.1; cryptography 44.0.2 x6 incl. bundled OpenSSL; starlette 0.37.2 x7
  via fastapi 0.111.1, e.g. CVE-2024-47874 form DoS, Host-header URL injection). **Jane chose to upgrade.**
  New pins = lowest fixed releases at least 2 weeks old: lightgbm 4.6.0, python-dotenv 1.2.4, cryptography
  50.0.2, fastapi 0.146.0 + starlette 1.9.0 (first fastapi released after the starlette fix; 0.133 has no
  upper bound but predates starlette 1.x). Departs from CLAUDE.md s.3 versions on purpose (security).
  After upgrade: `pip check` OK; **pip-audit: No known vulnerabilities found**; pytest 80 passed.
  Model compatibility: production model (trained with LightGBM 4.5.0) re-scored 3,000 stored predictions under
  4.6.0: 97.4% identical (< 1e-6), max difference 0.000046 (stored features are rounded) - no retraining needed.
  Live API restarted on the new versions: **check_phase 3: 8/8 PASS, check_phase 6: 7/7 PASS.**

## Phase 5 - Secured broker: TLS + MQTT users + topic permissions (2026-11-02)

### Built
- HiveMQ File RBAC extension 4.6.19 (downloaded by Jane). No README in the zip; README on GitHub + the jar
  itself: config in `conf/config.xml`, users in `conf/credentials.xml` (legacy root names also accepted),
  salted SHA-512 hashes `salt:iterations:hash` from the bundled generator; jar is Java 11 bytecode
  (broker runs Java 21). The shipped sample credentials (incl. `admin-user` with access to `#`) are replaced.
- `scripts/gen_certs.py`: private CA + broker cert (EC P-256, SAN localhost/127.0.0.1/hivemq/pp2-hivemq),
  PKCS#12 keystore (PBESv1SHA1And3KeyTripleDESCBC + SHA1 MAC), `broker/conf/config.xml` (ONLY a TLS
  listener on 8883, TLSv1.3/1.2), `credentials.xml` with only `edge-gw` (PUBLISH telemetry, NOT_RETAINED)
  and `ingest` (SUBSCRIBE telemetry), hashed by the extension's own tool in a throwaway container.
- `docker-compose.secure.yml`: `ports: !override` -> only 127.0.0.1:8883; mounts config, certs and
  extensions (replaces the default allow-all extension).
- `scripts/gen_secrets.py`: `PP_MQTT_EDGE_USER/PASSWORD`, `PP_MQTT_INGEST_USER/PASSWORD`,
  `PP_BROKER_KEYSTORE_PASSWORD` (hex, .env only), `PP_MQTT_CA` (also to nodered.env - public cert path only).
- `scripts/build_nodered_flow.py`: broker nodes use TLS + new `tls-config` node (CA `${PP_MQTT_CA}`,
  verify server certificate). Verified in Node-RED's source that `${NAME}` is substituted in every node
  property but NOT in credentials, so MQTT passwords are typed into the nodes (stored encrypted).
- `scripts/check_phase.py`: Phase 5 checks (certs, RBAC file + only RBAC extension loaded, 1883 closed,
  TLS verify with CA and refused without it, anonymous/wrong password refused, edge-gw SUBSCRIBE refused,
  ingest PUBLISH not delivered, Node-RED TLS settings + logins match .env, replay over TLS). Phase 1 MQTT
  check now tests 8883 TLS + login when the secured broker runs (same intent: broker accepts clients).
- `experiments/attack_spoof.py`: 13 attacks + 1 documented limitation -> `experiments/results/attack_spoof.csv`.
- `.gitignore`: `broker/conf/`, `broker/extensions/`.

### Test results
- HiveMQ log: RBAC extension 4.6.19 started; TLS listener 8883 [TLSv1.3, TLSv1.2]; no plain listener.
- `check_phase.py 5` before the Node-RED steps: 6/8 PASS (anonymous rc=4, wrong password rc=5, edge-gw
  SUBACK [128], ingest PUBLISH -> broker disconnect, TLSv1.3); Node-RED TLS + replay pending.
- `check_phase.py 1`: 16/16 PASS with the secured broker. pytest 80 passed.
- Fix (Phase 4 dashboard): "Failure risk per machine" chart threw `Cannot read properties of null` for
  BAD/UNSCORED readings (risk = null). "to chart"/"to risk" now skip readings without a number (deployed
  via admin API, `nodes` deploy; `dashboard_widgets_v2.json` updated).
- Live setup issues: (1) Jane pasted the edge-gw password into chat -> rotated (new PP_MQTT_EDGE_PASSWORD,
  re-hashed by gen_certs.py, HiveMQ reloads credentials.xml within 60 s). (2) In the TLS dialog the CA
  field was empty and the name was typed into "Server Name" (which breaks host-name verification) ->
  fixed via admin API (CA `${PP_MQTT_CA}`, server name empty, verify on); the new `p5_nodered_tls` check
  caught it.
- **check_phase 5: 8/8 PASS** (replay over TLS: 483 readings, broker nodes use edge-gw / ingest, passwords
  match .env, TLS + verify on). check_phase 4 still 9/9, check_phase 1 16/16, pytest 80 passed.
- **experiments/attack_spoof.py: 13/13 attacks blocked** (`experiments/results/attack_spoof.csv`):
  anonymous rc=4, guessed password rc=5, rogue broker refused (self-signed certificate), edge-gw SUBSCRIBE
  [128], ingest PUBLISH -> disconnected, retained message not stored, forged/tampered/cross-topic
  BAD_SIGNATURE, malformed MALFORMED_ENVELOPE, replay REPLAY_OR_OUT_OF_ORDER, 1 h old STALE_OR_FUTURE,
  seq +5000 SEQ_JUMP. Only the 7 attack messages appeared in rejected_messages; the live replay kept
  being accepted. L1 (stolen HMAC key + next seq) not run: accepted by design - documented limitation.
- Limitation for the report: Node-RED holds both MQTT identities and the HMAC master (it simulates both
  the gateway and the ingest service on one PC); the broker separates the identities, but a compromised
  Node-RED would have both.

What was built in each phase, and the real test output. Phase 1 created this file.

## Phase 4 - Node-RED v2 flow (2026-11-02, code + tests; live run pending Jane's manual steps)

### Built
- `nodered/functions/01..13_*.js`: reset, edge build + HMAC sign, ingest verify + replay guard (10 reason
  codes in CLAUDE.md order), prepare /score, assemble (22 params, `msg.ui` with v1 field names, headers
  deleted), notification, fallback (UNSCORED + vibration rule + DEGRADED notice max 1 per 10 min),
  rejection formatting, health status, gauge feed, optional Power Automate (disabled).
- `scripts/build_nodered_flow.py` -> `nodered/plantpulse_v2_flows.json` (43 nodes, 13 function nodes).
  No secrets: brokers use `${PP_MQTT_HOST}`/`${PP_MQTT_PORT}`, Postgres configs use field type `env`.
  Store SQL casts every parameter; gauge feed uses the newest prediction per machine (fixes v1's `now()` bug).
- `nodered/settings_snippet.js`: hardened settings (adminAuth, credentialSecret, uiHost 127.0.0.1,
  localfilesystem context); refuses to start if its secrets are missing.
- `scripts/start-nodered.ps1`: loads only `config/nodered.env`; first run installs the v1 palette versions
  into `nodered/userdir`.
- `scripts/gen_secrets.py`: + `NODE_RED_ADMIN_PASSWORD` (.env) and its bcrypt hash, `PP_REPLAY_FILE`,
  `PP_FALLBACK_VIBRATION`, `PP_POWER_AUTOMATE_URL` (nodered.env).
- `plantpulse/security.py`: `device_key`, `sign_body`, `make_envelope` (Python twin of the edge code).
- `tests/js_harness.js` + Node-RED tests in `test_security.py` (+14): tests load code from the generated flow.
- `scripts/check_phase.py`: Phase 4 checks + [INFO] lines.

### Decisions
- **v1 isolation (Jane's request):** v2 runs as a SEPARATE Node-RED instance (`--userDir nodered/userdir`,
  `--settings nodered/settings_snippet.js`). v1's `.node-red` folder (flows, settings.js, credentials) is never
  modified; no need to merge settings or disable the v1 tab. check_phase 4 verifies v1 flows are byte-identical
  to the Phase 0 backup.
- E-mail: server/port come from `${PP_SMTP_HOST}`/`${PP_SMTP_PORT}`; the node's "To" is left empty so `msg.to`
  (PP_ALERT_TO) is used. Env substitution for credential fields is not documented, so Jane types the SMTP
  user + App Password into the node (stored encrypted with credentialSecret).

### Live run issues and fixes
- Alert e-mail 1: Gmail `535 BadCredentials` - the App Password was not valid for the account; Jane created a
  new one (login then verified: `235 Accepted`).
- Alert e-mail 2: the deployed e-mail node's Server field was `"${PP_SMTP_HOST} "` (trailing space, added while
  editing). Node-RED only substitutes env variables when the field is exactly `${NAME}`, so the node tried to
  reach a host literally called "${PP_SMTP_HOST} ". Also the saved password still had its spaces. Fixed via the
  Node-RED admin API (backup taken, exact field, password without spaces, full deploy); verified with the node's
  own nodemailer (`verify` OK). New check `p4_email_node` in check_phase 4 catches this in future.
- Live result: check_phase 4 **8/8 PASS**; M015 comp2 alert opened at 2015-10-31 08:00, 22 h before the
  real comp2 failure (2015-11-01 06:00).
- check_phase 4 predictions check: after the full replay (8,182 predictions) the query failed with TimescaleDB
  `subplan "SubPlan 1" was not initialized` (parallel workers + a sub-query inside `FILTER`). Rewrote the check
  query with a `LATERAL` join; same conditions checked, data unchanged.
- Full replay result: check_phase 4 **8/8 PASS** - 8,195 telemetry rows (OK 8,180 / BAD 13 / SUSPECT 2),
  8,182 predictions all with model 20261102-005351-v2, msg_id and 38 features; 14 alerts opened (all closed);
  0 rejected MQTT messages; technician feedback confirm=2 (from the e-mail links).
- Dashboard: `nodered/dashboard_widgets_v2.json` = Jane's 4 v1 Dashboard 2.0 widgets copied (v1 read only,
  unchanged) + "to chart"/"to risk" functions + an "Open alerts" table. Changes vs v1: tables use `replace`
  (the 5 s feed re-sends the whole table; `append` would grow forever) and the gauge shows fleet max risk 0..1,
  coloured at the production thresholds (yellow from 0.055 = lowest warning, red from 0.09 = highest critical).
  Layout made full width (group 12 of 12 columns): gauge + open alerts / latest table / two charts side by side.
- Fail-safe test 1: replay had already finished, so no readings reached the fallback (0 UNSCORED). Repeated
  with uvicorn stopped DURING the replay: 371 readings stored UNSCORED (`API_UNAVAILABLE_ECONNREFUSED`) in a
  75 s outage, exactly one DEGRADED e-mail - fallback works.
- **Bug found by the fail-safe test:** after uvicorn restarted, every reading (481) was BAD `OUT_OF_ORDER`.
  Warm start took each machine's newest event_time from the WHOLE telemetry table, which still holds earlier
  replays (up to 2016-01-01), so the live replay (2015-10) looked out of order. Fix (approved by Jane):
  `Database.recent_telemetry` only uses accepted (OK/SUSPECT) readings stored since the last `/admin/reset`
  (from audit_log). **Spec change:** pp_api gets SELECT on audit_log (read only, `002_roles.sh` + live GRANT).
  New check `p4_resume` (no OUT_OF_ORDER in the current replay; warm start not ahead of it).
  After the fix: pytest 80 passed; check_phase 4 `p4_resume` correctly FAILS on the broken run (3,109
  OUT_OF_ORDER) until the fail-safe test is repeated with the fixed API.
- Fail-safe test repeated with the fix: 133 readings UNSCORED during a 27 s outage, one DEGRADED e-mail;
  after restart warm start loaded this replay only, first reading per machine SUSPECT `GAP` (5), then normal
  scoring, 0 OUT_OF_ORDER. **check_phase 4: 9/9 PASS. check_phase 3: 8/8 PASS. pytest: 80 passed.**
- Note for the report: in the production model critical == warning for every component (the val precision
  >= 0.8 rule picked the warning threshold itself), so nearly every alert is CRITICAL.

### Test results
- `python -m pytest` -> **80 passed** in 34 s (22 in test_security.py incl. 14 Node-RED tests).
- `check_phase.py 4` before starting Node-RED: flow file, SQL pre-flight (as pp_ingest / pp_readonly),
  v1 untouched, local-only -> PASS; editor login / telemetry / predictions -> pending the live run.

## Phase 3 - The secured decision service (2026-11-02)

### Built
- `plantpulse/dataquality.py`: OK/SUSPECT/BAD gate using learned limits (BAD: missing/NaN, duplicate
  msg_id (last 500/machine), out-of-order, out of range; SUSPECT: gap > 2 h, step, stuck x6, unknown machine).
- `plantpulse/alerting.py`: one alert per machine; open after 3 consecutive OK readings >= WARNING;
  suppression 6 h after maintenance / 24 event-hours after dismiss; escalate (notify), update (no notify),
  close after 3 cool readings (< 0.7 x warning, no anomaly); confirm/dismiss feedback.
- `plantpulse/service.py`: `DecisionService` (lock; gate -> 168 h history -> shared features ->
  calibrated risks -> severity + vibration rule layer -> top-3 drivers -> alert lifecycle -> JSON).
- `plantpulse/db.py`: pp_api role, autocommit, UTC, never crashes (log + reconnect).
- `api/app.py`: endpoints from CLAUDE.md section 6; `hmac.compare_digest`; token-bucket rate limit (429);
  Pydantic `extra="forbid"`, `allow_inf_nan=False`, asset_id regex + must match machine_id; startup aborts
  if the model manifest fails; Prometheus metrics (7); feedback GET shows a page, POST acts.
- `plantpulse/security.py`: feedback tokens. `plantpulse/features.py`: `last_maintenance_ns`, `counts`.
- Tests: `test_dataquality.py` (10), `test_alerting.py` (11), `test_api.py` (20), feedback-token tests (+2),
  smoke test now streams through `DecisionService` and opens an alert (+1).
- `scripts/check_phase.py`: Phase 3 checks (run against the live API + DB).

### Decisions
- Critical threshold: option A (spec unchanged). Since critical = warning in the production model,
  model alerts are CRITICAL; WARNING comes from the vibration rule layer.
- A SUSPECT reading resets the alert streak (conservative choice; spec only says it never counts).
- The DecisionService smoke test compares with batch features over the readings the gate ACCEPTED.
  First run failed because the synthetic data contains genuine extremes the range gate rejects
  (the gate was right; the test's "no BAD readings" assumption was wrong). It still asserts < 1% BAD.

### Test results
- `python -m pytest` -> **66 passed** in 29 s.
- `uvicorn api.app:app` startup log: "Model verified and loaded: 20261102-005351-v2 (signed manifest OK,
  38 features ...)", "Reference data loaded: 100 machines, 3286 maintenance records, 3919 error records",
  "Database: connected (role pp_api)".
- `python scripts/check_phase.py 3` -> **8/8 PASS** (401/401; 422 x3; 200 + duplicate not scored;
  admin 401 x4; metrics 401/401/200; feedback 403/403; audit_log startup entry).
- Re-check: phase 1 16/16 PASS, phase 2 8/8 PASS.

### Finding for the report
- The learned range (0.1-99.9th percentile + 10%) labels 0.115% of all real readings BAD, but 0.8% of
  readings in the 24 h before a failure (142 of 17,201): genuine pre-failure extremes are 7x more likely
  to be rejected. 13 of the 8,195 replay rows will be BAD. A BAD reading is skipped (not scored, does not
  break an alert streak), so the effect on alerts is small - but it is a real security-vs-sensitivity
  trade-off worth discussing.

## Phase 2 - The v2 model (2026-11-02)

### Built
- `plantpulse/features.py`: ONE feature definition for training (pandas time-based rolling) and live
  scoring (numpy, one reading at a time); ddof=0 everywhere; `RefData` (sorted int64-ns arrays);
  error counts in (t-24h, t]; hours since replacement strictly before t; `monotone_for`; `vibration_zscore`.
- `plantpulse/training.py`: labels (fail within 24 h), time split with 24 h embargo, healthy rows
  down-sampled to 20% in train only, one LightGBM per component (monotone, scale_pos_weight <= 50),
  isotonic calibration as JSON, cost-based warning + precision-based critical (agreed fallback,
  recorded as `critical_fallback`), test + maintenance-level metrics, learned data-quality limits,
  drift reference, report.md, evaluation.png.
- `plantpulse/model.py`: `ModelBundle.load` verifies the manifest and loads from the verified bytes;
  registry (`models/registry.json`); `promote()` refuses a PR-AUC drop > 0.01 unless forced.
- `plantpulse/security.py`: SHA-256 of every bundle file + HMAC-SHA256 signed manifest.
- `ml/train_v2.py`, `ml/promote.py`, `ml/prep_data_v2.py`, `scripts/verify_model.py`.
- Tests: `tests/conftest.py` (synthetic Azure-shaped data), `helpers.py`, `test_features_parity.py`,
  `test_security.py`, `test_pipeline_smoke.py`. `pytest.ini` gained `pythonpath = .`.
- `scripts/check_phase.py`: Phase 2 checks. `docs/results_model_comparison.md`.

### Decisions applied
- Decision 3 (critical fallback) - used by all 4 components of the v1 ablation, none in production.
- Decision 4 - only a default run (v2, monotone) may auto-become production; ablations never do.
- The DecisionService + alert part of the smoke test is deferred to Phase 3 (the class is built there).

### Test results
`python -m pytest -v` -> **22 passed** in 25.45 s (feature parity x4 incl. v1, hours_since at failure,
v1 set, ddof=0, half-open error window, monotone signs, z-score; manifest x6; smoke x6).

Real Azure data (each run 27-36 s):

| Run | Version | Mean PR-AUC | Failures detected |
|---|---|---|---|
| v2 (production) | 20261102-005351-v2 | 0.9896 | 121/121 |
| v1 features | 20261102-005437-v1 | 0.2491 | 121/121 |
| v2 no monotone | 20261102-005515-v2-nomono | 0.9911 | 121/121 |

- `verify_model.py --demo-tamper`: `REFUSED tampered copy: comp1.txt has been modified` and
  `REFUSED wrong key: bad signature` (exit 0).
- `prep_data_v2`: 8,195 rows, machines 13, 15, 20, 21, 37, 2015-10-25 -> 2016-01-01, 15 failures,
  about 27 min at 5 msg/s.
- `python scripts/check_phase.py 2` -> **8/8 PASS**.

### Findings to discuss (see docs/results_model_comparison.md)
- With v2 features, warning precision is already >= 0.8, so critical = warning for every component:
  model-based alerts are always CRITICAL; WARNING only comes from the vibration rule layer.
- Median lead time is 23 h for every run, which is the ceiling set by the 24 h label window.
- Leak check: errors at a failure hour are rare (4 of 3,919); the models rely mainly on 24 h sensor means.

## Phase 1 - Secrets, Docker stack, database, reference data (2026-11-02)

### Decisions agreed before building (fill gaps in CLAUDE.md)
1. **Device key**: `device_key = hex(HMAC-SHA256(PP_HMAC_MASTER, asset_id))`; the 64-char hex
   string is the HMAC key for the body. A Python <-> Node-RED cross-language test must exist (Phase 4).
2. **SMTP** settings (`PP_SMTP_HOST/PORT/USER/PASSWORD`, `PP_ALERT_TO`) live in `config/nodered.env`
   (git-ignored), left blank by `gen_secrets.py` for Jane to fill in. If the e-mail node cannot read
   its password from an env var, Jane enters it in the node (encrypted with credentialSecret).
3. **Critical threshold fallback**: if no threshold reaches val precision >= 0.8,
   `critical = min(0.99, max(warning*1.5, warning+0.1))`, never below warning; recorded in metadata.json.
4. **Training order**: `python -m ml.train_v2` first (becomes production); the v1 ablation and
   `--no-monotone` runs must not replace production.

### Built
- Repo skeleton: `README.md`, `requirements.txt` (exact pins), `requirements-dev.txt`, `pytest.ini`,
  `.gitignore` (secrets, data, models, venv), `.gitattributes` (LF for `.sh`/`.sql`/`.yml`).
- `config/plantpulse.yaml`: Jane's chosen settings (CLAUDE.md section 4).
- `plantpulse/config.py`: loads YAML settings + secrets from `.env`; no secrets in code.
- `scripts/gen_secrets.py`: `secrets.token_urlsafe(32)` for every secret -> `.env`; least-privilege
  subset -> `config/nodered.env`. Re-runs keep existing values and add only missing keys.
- `docker-compose.yml`: HiveMQ CE 2024.9, TimescaleDB 2.17.2-pg16, Grafana 11.3.0; all ports on
  127.0.0.1; own project/containers/volumes (`pp2-*`) so v1 is untouched; TCP health check.
- `db/init/001_schema.sql`: reference tables, `telemetry` + `predictions` hypertables, alerts
  (database-enforced "one open alert per machine"), alert_feedback, rejected_messages, audit_log,
  drift_metrics. No retention policy (2015 replay timestamps).
- `db/init/002_roles.sh`: `pp_ingest`, `pp_api`, `pp_readonly`; REVOKE ALL FROM PUBLIC;
  `pp_api` gets no SELECT on `failures` (no ground truth at serving time).
- `scripts/load_reference.py`: loads machines/maintenance/errors/failures in one transaction (UTC).
- `scripts/check_phase.py`: Phase 1 checks; permission checks really attempt the forbidden action.

### Choices worth explaining
- Superuser is `pp_admin` with a random password (v1 used `plantpulse/plantpulse`); only setup
  scripts use it.
- Init scripts are mounted as `100_`/`101_` so TimescaleDB's own init scripts still run first.

### Test results
`python scripts/check_phase.py 1` -> **16/16 PASS** (exit code 0):

```
[PASS] .env has every secret, all random (no CHANGE_ME)          12 secrets, each >= 32 chars and unique
[PASS] config/nodered.env exists and has no admin/model-signing secrets
[PASS] secrets and data are git-ignored                          .env, config/nodered.env, data/PdM_telemetry.csv
[PASS] Docker ports bound to 127.0.0.1 only                      127.0.0.1:1883, 127.0.0.1:5432, 127.0.0.1:3000
[PASS] all 11 tables exist
[PASS] telemetry and predictions are hypertables
[PASS] roles pp_ingest, pp_api, pp_readonly can log in
[PASS] PUBLIC has no table privileges
[PASS] pp_ingest is denied SELECT on alerts                      permission denied for table alerts
[PASS] pp_ingest can INSERT into rejected_messages               allowed (rolled back)
[PASS] pp_api is denied SELECT on failures                       permission denied for table failures
[PASS] pp_api is denied DELETE on telemetry                      permission denied for table telemetry
[PASS] pp_readonly is denied INSERT on telemetry                 permission denied for table telemetry
[PASS] reference data loaded (counts > 0)                        machines=100, maintenance=3286, errors=3919, failures=761
[PASS] Grafana is up                                             database ok, version 11.3.0
[PASS] HiveMQ accepts an MQTT connection on 127.0.0.1:1883       CONNACK rc=0 (no auth yet - Phase 5)
```

### Known follow-ups
- `fastapi==0.111.1` (required by CLAUDE.md) pins `starlette==0.37.2`, which `pip-audit` may flag;
  review when CI is added in Phase 6.
- MQTT on 1883 is still unauthenticated plaintext until Phase 5.
