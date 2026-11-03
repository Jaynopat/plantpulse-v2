# PlantPulse v2 - Resilience tests (Phase 7)

How the system behaves when one part fails or is tampered with. Run each test **during a replay**
(click **Start replay v2**) unless it says otherwise, take the screenshots listed, and put what you
**observed** into `experiments/results/resilience.csv` (the results document reads its numbers from there).

Commands are PowerShell, run from `C:\Users\User\plantpulse_v2` with the venv active
(`.\.venv\Scripts\Activate.ps1`). Docker commands below use `docker stop` / `docker start` on purpose:
`docker compose up` without the secure file would switch HiveMQ back to plain 1883.

The evidence queries use the read-only role; open a Python prompt or run them as one-liners:

```powershell
python -c "import psycopg2; from plantpulse.config import db_params; c=psycopg2.connect(**db_params('pp_readonly','PP_READONLY_PASSWORD')); cur=c.cursor(); cur.execute(open('q.sql').read()); print(cur.fetchall())"
```

(save the SQL of a test as `q.sql` first, or paste it into DBeaver / pgAdmin as `pp_readonly`).

## Results

| ID | Test | Expected | Observed | Result |
|---|---|---|---|---|
| R1 | Stop the decision service (uvicorn) | Readings stored UNSCORED; one DEGRADED e-mail; scoring resumes | 133 readings UNSCORED in a 27 s outage; 1 DEGRADED e-mail; after restart 5 readings SUSPECT GAP (one per machine), then normal; 0 OUT_OF_ORDER | PASS (Phase 4) |
| R2 | Stop the database ~60 s | API keeps answering; store errors in Node-RED; gap in stored data; inserts resume | API kept answering (db false); **Node-RED crashed** (uncaught exception in node-red-contrib-postgresql: busy pool connection without error listener); storing stopped until restarted by hand | **FAIL (finding)** |
| R2b | R2 after the fix (auto-restart supervisor) | Crash restarted + logged; storing resumes | Simulated crash: back after 9.1 s, logged; 4 database stops: 0 crashes (timing race); 147 readings stored in 30 s after a new replay; readings during the outage lost | PASS (with limitation) |
| R3 | Stop the broker ~60 s | MQTT nodes reconnect; queued messages arrive; no rejections | Both MQTT nodes reconnected by themselves; **292 readings lost** (58-59 h per machine: the edge does not queue while disconnected); 0 rejections; first reading per machine SUSPECT GAP | **PARTIAL (data lost)** |
| R4 | Restart Node-RED | Sequence numbers continue; no replay rejections | Seq continued (M021 13559 before, M020 13609 after); 0 rejections; 259 readings stored after restart, all OK; Ctrl+C stopped cleanly (no auto-restart) | PASS |
| R5 | Tamper with a model file | Refused (hash mismatch); wrong key refused | REFUSED tampered copy (SHA-256 mismatch); REFUSED wrong key; original untouched | PASS |
| R6 | Promote a worse model | Refused (PR-AUC drop > 0.01) | REFUSED: 0.2491 vs production 0.9896; production unchanged | PASS |

---

## R1 - Stop the decision service (done in Phase 4)

1. Start a replay; wait 20 s. 2. Ctrl+C in the uvicorn window; wait ~1 min. 3. Start uvicorn again.

Expected: *Fallback: rules only* counts readings stored `UNSCORED`; exactly one `[PlantPulse DEGRADED]`
e-mail (rate limit 10 min); after restart *Decision service status* turns green, the first reading per
machine is `SUSPECT` (`GAP` - the API really missed those hours), then normal scoring.
Evidence: `python scripts/check_phase.py 4` (`p4_resume` PASS, INFO data quality shows UNSCORED / SUSPECT).
Screenshots: Fallback node status; the DEGRADED e-mail.

## R2 - Stop the database

1. Start a replay; wait 20 s.
2. `docker stop pp2-tsdb` - note the time.
3. Within the minute: open http://127.0.0.1:8000/ready (expected: still answers, database shown as not connected)
   and look at the *Store telemetry + prediction* node (expected: red error status).
4. After ~60 s: `docker start pp2-tsdb`, wait until `docker ps` shows it healthy (~20 s).
5. Evidence - readings stored per minute around the outage (a gap = readings that were lost):

```sql
SELECT date_trunc('minute', ingested_at) AS minute, count(*) FROM telemetry
WHERE ingested_at > now() - interval '15 minutes' GROUP BY 1 ORDER BY 1;
```

Observe and record: did the API keep running? how many minutes are missing / how many readings were lost
(about 5 per second of outage if nothing was buffered)? did storing resume by itself?
Honest note: Node-RED does not buffer failed database writes, so readings during a database outage are
expected to be lost - a durable queue (e.g. writing to disk first) would be the improvement.
Screenshots: /ready during the outage; the store node's error; the per-minute query.

## R2b - R2 again after the fix (run by Claude)

Fix: `scripts/start-nodered.ps1` now supervises Node-RED - a crash (non-zero exit) is restarted after 5 s and
logged to `nodered/userdir/restarts.log`; a clean stop or Ctrl+C really stops; 5 crashes in 10 minutes stop
the supervisor. Test: (1) the Node-RED process was killed to simulate a crash; (2) the database was stopped
for 60 s during a replay four times. The crash itself is not fixed (it is in the third-party node, also in
its newest release) - the system now recovers from it.

## R3 - Stop the broker

1. Start a replay; wait 20 s.
2. `docker stop pp2-hivemq` - note the time. *MQTT publish (edge-gw)* and *MQTT subscribe (ingest)* should
   show disconnected / connecting.
3. After ~60 s: `docker start pp2-hivemq` (keeps the TLS settings of docker-compose.secure.yml).
4. Watch both MQTT nodes return to *connected*.
5. Evidence:

```sql
SELECT date_trunc('minute', ingested_at) AS minute, count(*) FROM telemetry
WHERE ingested_at > now() - interval '15 minutes' GROUP BY 1 ORDER BY 1;
SELECT reason, count(*) FROM rejected_messages WHERE received_at > now() - interval '15 minutes' GROUP BY 1;
```

Observe and record: were messages lost or delivered late in a burst? any `STALE_OR_FUTURE` or replay
rejections after reconnecting (a burst older than PP_MAX_SKEW_S = 300 s would be rejected as stale)?
Screenshots: the MQTT nodes disconnected and reconnected; both queries.

## R4 - Restart Node-RED

1. Start a replay; note the *Edge: build + sign* status (e.g. `M013 seq 5154`).
2. Ctrl+C in the Node-RED window, then `powershell -ExecutionPolicy Bypass -File scripts\start-nodered.ps1`.
3. Log in again; click **Start replay v2**.
4. Expected: the edge status shows seq numbers CONTINUING (higher than in step 1, not restarting at 1),
   because `edge_seq` and `ingest_last_seq` are saved in flow context on disk (`contextStorage`
   localfilesystem in `nodered/settings_snippet.js`). If seq restarted at 1, ingest would reject every
   message as REPLAY_OR_OUT_OF_ORDER.
5. Evidence:

```sql
SELECT reason, count(*) FROM rejected_messages WHERE received_at > now() - interval '15 minutes' GROUP BY 1;
```

Observe and record: seq before and after; number of replay rejections (expected 0).
Note: the readings that were still waiting in the 5 msg/s queue when Node-RED stopped are not sent (the
replay is restarted from the start of the file).
Screenshots: edge status before / after; the query.

## R5 - Tamper with a model file (done by Claude, safe: works on a copy)

`python scripts/verify_model.py --demo-tamper` - changes one character in a COPY of `comp1.txt`.
Observed: `REFUSED tampered copy: comp1.txt has been modified (SHA-256 does not match the manifest)` and
`REFUSED wrong key: bad signature`; original folder not modified. The API runs the same check at startup and
refuses to start with a tampered production model (tests/test_pipeline_smoke.py).

## R6 - Promote a worse model (done by Claude, safe: refused, nothing changes)

`python -m ml.promote 20261102-005437-v1` (the v1 ablation).
Observed: `REFUSED: refused: mean PR-AUC 0.2491 is more than 0.01 below production 20261102-005351-v2
(0.9896). Use --force to override.`, exit code 1, `models/registry.json` production unchanged.
