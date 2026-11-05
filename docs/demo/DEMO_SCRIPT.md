# PlantPulse v2 - 10-minute live demo (recording script)

<!-- Demo material. Timings checked against data/telemetry_replay.csv (5 machines, rows sorted by time,
5 msg/s = 1 machine-hour per second) and the failures table. Names checked against
nodered/plantpulse_v2_flows.json and grafana/dashboards/plantpulse_v2.json. -->

**Story in one line:** a machine reading leaves the plant, is signed, crosses a secured broker, is checked,
scored by a calibrated model, and becomes one explainable alert that a technician confirms. Then we
attack the system and watch it refuse.

**The key timing fact.** The replay sends 1 machine-hour per second, so the full replay takes about
27 minutes. You press **Start at about 1:00 in the video**, and the alerts arrive *during* the
recording:

| Seconds after Start | Video time (Start at 1:00) | What should happen | Failure it warns about |
|---|---|---|---|
| ~152 s | **~3:30** | First alert e-mail: **M015** | M015 comp2 + comp4 fail 2015-11-01 06:00 |
| ~224 s | **~4:45** | Alert e-mail: **M021** | M021 comp4 fails 2015-11-04 06:00 |
| ~488 s | ~9:10 | Alerts: **M020** and **M037** | comp2 failures 2015-11-15 06:00 |

These times are estimates: the alert opens after 3 warning readings in a row, about 22 machine-hours
before the failure. **Rehearse once** and write down your real times.

---

## A. The day before

1. **Recording tool.** Use **OBS Studio** (free, obsproject.com). Create a scene with "Display Capture"
   and one microphone source, and set the output to 1920×1080, 30 fps, MP4. The Windows Game Bar
   (Win+Alt+R) records only one app window, which is not enough here because you switch between the
   browser, PowerShell and e-mail. PowerPoint 2010 has no screen recording.
2. **Make the screen readable.** Set browser zoom to 125%. Set the PowerShell font to 20 or larger
   (right-click the title bar → Properties → Font). Turn on Windows "Focus assist" so no pop-ups appear.
3. **Rehearse the whole script once** with OBS recording, and check that your voice is audible.

## B. 15 minutes before recording: start the demo

**Step 0. Before any command:**
- Open **Docker Desktop** and wait until it says "Engine running".
- Close **v1's Node-RED** if it is running. Both versions use port 1880.
- Do **not** start uvicorn by hand. The API runs in Docker (the `container` profile below).

**Steps 1–5.** Open PowerShell and run:

```powershell
cd C:\Users\User\plantpulse_v2

# 1. Containers: broker (TLS), database, Grafana, Prometheus, API in Docker - ALWAYS both files
docker compose -f docker-compose.yml -f docker-compose.secure.yml --profile monitoring --profile container up -d
#    Expect: pp2-hivemq, pp2-tsdb, pp2-grafana, pp2-prometheus, pp2-api "Running"/"Started".
docker ps --format "table {{.Names}}\t{{.Status}}"
#    Wait until pp2-tsdb and pp2-api show "(healthy)" (about 30 s).

# 2. Node-RED: open a SECOND PowerShell window and run (leave it open, minimised):
cd C:\Users\User\plantpulse_v2
.\scripts\start-nodered.ps1
#    Expect a line like "Server now running at http://127.0.0.1:1880/".

# 3. Back in the first window: quick health check (secured broker) - every line should say PASS
.\.venv\Scripts\python.exe scripts\check_phase.py 5

# 4. Back up the attack results, because the live attack in section C rewrites this file
Copy-Item experiments\results\attack_spoof_secured.csv $env:TEMP\attack_spoof_secured.backup.csv

# 5. Get the venv ready for the demo commands, then clear the screen
.\.venv\Scripts\Activate.ps1
cls
```

**Logins.** Log in *before* you record, so no password ever appears on camera. The passwords are in
`.env` (see `docs/ACCESS.md`).

| Site | User | Password line in `.env` |
|---|---|---|
| Node-RED http://localhost:1880 | `admin` | `NODE_RED_ADMIN_PASSWORD` |
| Grafana http://localhost:3000 | `admin` | `GRAFANA_ADMIN_PASSWORD` |

**Ready to record when all of these are true:**
- In Node-RED, the two MQTT nodes show a green **connected** dot.
- The **Decision service status** node shows the model version.
- http://localhost:8000/ready shows `model_version` and `"db": true`.
- Prometheus Targets shows the API **UP**.
- **Do not press Start replay v2 yet.** You press it on camera at 1:00.

**Browser tabs, in this order:**
1. https://mermaid.live with `docs/architecture.mmd` pasted in. Alternatively, use slide 3 of
   `PlantPulse_v2_overview.pptx`.
2. Node-RED: http://localhost:1880, logged in, tab **PlantPulse v2**, with the Debug sidebar open.
3. API status: http://localhost:8000/ready
4. Grafana: http://localhost:3000 → Dashboards → PlantPulse → **PlantPulse v2**, time range
   **25 Oct 2015 – 1 Jan 2016**, auto-refresh 5 s.
5. Your e-mail inbox, the one that receives the alerts.
6. Prometheus: http://localhost:9090 → Status → Targets.

**A PowerShell window** with the venv active (`.\.venv\Scripts\Activate.ps1`) and the screen cleared
(`cls`).

> **Never show on camera:** `.env`, `config/nodered.env`, `broker/conf/config.xml`, or the Node-RED
> broker or e-mail node edit dialogs. Passwords live there. If you open one by accident, cut it out of
> the video.

---

## C. The recording (10:00)

### 0:00 – 1:00 · What PlantPulse v2 is (tab 1: diagram)

**Say:** "Machines fail without warning, and unplanned downtime is expensive. PlantPulse v2 predicts
which part of which machine is likely to fail in the next 24 hours, and tells a technician once, with
the reasons. It's built to be trusted: the data is signed, the connections are encrypted, and the model
is verified before it's used. Here's the path a reading takes. It starts at the plant on top, crosses a
secured broker in the middle, and is checked, scored and stored on the IT side. I'll show it running
live on test data the model has never seen: November and December 2015 from Microsoft's predictive
maintenance dataset."

**Do:** point at the three zones on the diagram as you name them.

### 1:00 – 2:15 · Start it: the edge and the broker (tab 2: Node-RED)

**Do:** click the button on the **Start replay v2** node. Point along the top row: Start replay v2 →
Read replay CSV → **5 msg/s** → **Edge: build + sign** → **MQTT publish (edge-gw)**.

**Say:** "I've just started the simulated gateway. It reads five machines' sensor data. For every
reading it adds a sequence number and a timestamp, then signs it with a key unique to that machine,
using HMAC-SHA256. It publishes over TLS to the HiveMQ broker, using a login that can only publish and
never read."

**Do:** point at the second row: **MQTT subscribe (ingest)** → **Ingest: verify + replay guard**.

**Say:** "On the IT side, a separate login that can only subscribe receives the message. Before
anything is trusted, ingest checks ten things in a fixed order: the shape, the topic, the signature,
the schema, the clock, and the sequence number, so a replayed or forged message is rejected with a
reason code."

### 2:15 – 3:30 · The decision service (tab 3: /ready, then back to Node-RED)

**Do:** show `/ready`, and point at `model_version` (`20261102-005351-v2`) and `db: true`.

**Say:** "Accepted readings go to the decision service, a FastAPI app in a hardened container. When it
started, it checked the model's SHA-256 manifest and signature. A tampered model would stop it from
starting, and I'll prove that later. For each reading it runs six steps:
1. a data-quality gate
2. the same feature code used in training (38 features: sensor averages and spreads over 3, 24 and
   168 hours, recent error codes, hours since each part was replaced, and machine age and model)
3. four LightGBM models, one per component, calibrated so a higher score matches a higher real failure
   rate
4. a vibration rule layer and a severity level
5. the top three reasons
6. an alert state machine, so the technician gets one alert, not hundreds."

**Do:** return to Node-RED and point at the **Decision service status** node, which shows the model
version, and at **Store telemetry + prediction (pp_ingest)**.

**Say:** "Every reading and its prediction is stored in TimescaleDB, using a database role that can
only insert."

### 3:30 – 5:00 · The alert arrives (tab 5: e-mail)  ← M015 at about 3:30

**Do:** open the newest PlantPulse e-mail for **M015**. Point at the severity, the component, the risk
and the three drivers.

**Say:** "Here's the first alert, for machine 15, about a day before its recorded failure. It names
the component, the severity and the risk, and it says *why*: the three features that pushed the risk
up most. The alert only opened after three high readings in a row, so a single spike doesn't wake
anyone up."

**Do:** click **Confirm**. A page opens; click its button, which sends the POST. Show the "confirmed"
page.

**Say:** "The link only opens a page, and the action happens when I press the button. That's
deliberate: e-mail security scanners open links automatically, and they must not confirm or dismiss
alerts. The link carries a signed token, so it can't be forged for another alert. A dismissal would
suppress that machine for 24 hours. That's the technician's feedback loop."

*(If the M021 e-mail arrives at about 4:45, just say "and there's the next one, machine 21".)*

### 5:00 – 6:30 · The dashboard (tab 4: Grafana)

**Do:** scroll through:
- **Failure risk per machine**: the M015 line climbing.
- **Vibration per machine**
- **Alerts**
- **Data quality of stored readings**
- **Did we warn in time? (real failures vs first alert)**

**Say:** "Grafana reads the same database with a read-only role. You can see machine 15's risk climb
before its failure. This panel is the honest scorecard. In a full replay of the test period, 13 of the
15 failures were warned in time, about 21 to 22 hours ahead. The two misses failed at the same moment
as another part on the same machine, which already had an open alert. That's a cost of allowing one
alert per machine, and I discuss it in the report."

> The 13-of-15 numbers come from an earlier full replay. Today's replay is only a few minutes in.
> **Say that out loud**, so nobody thinks it is the live run.

### 6:30 – 8:00 · Attack it live (PowerShell, then Grafana)

**Do:**
```powershell
python -m experiments.attack_spoof
```

**Say, while it runs:** "Now I'm the attacker. This script tries 11 attacks against the running
system:
- connecting anonymously
- guessing a password
- pretending to be the broker
- eavesdropping with the gateway's login
- injecting data with the ingest login
- leaving a poisoned retained message
- forging a signature
- sending garbage
- tampering with a real message
- replaying one
- moving one to another machine's topic."

**Do:** when it finishes, point at the last line (`11/11 attacks blocked`, as in the earlier run). Then
show Grafana → **Rejected MQTT messages by reason**, with the new BAD_SIGNATURE, REPLAY_OR_OUT_OF_ORDER
and MALFORMED_ENVELOPE rows.

**Say:** "Every attack was blocked, either by the broker or by the signature checks, and every
rejection is logged with its reason. Against the original v1 broker, none of the broker attacks were
blocked. To be honest about the limit: an attacker who steals the master signing key from the gateway
could still send believable data. Then only the data-quality gate and the model are left to stand in
the way."

### 8:00 – 9:00 · Trust the model (PowerShell)

**Do:**
```powershell
python scripts\verify_model.py --demo-tamper
python -m ml.promote 20261102-005437-v1
```

**Say:** "Models are a supply-chain risk too. The first command copies the production model, changes
one character, and the verifier refuses it, because the fingerprint no longer matches the signed
manifest. The second command tries to promote a worse model, the one trained on v1's features, to
production. It's refused, because its PR-AUC of 0.25 is far below production's 0.99. Models are never
loaded with pickle, so a model file can't run code."

### 9:00 – 10:00 · Results and close (Prometheus tab, then the summary)

**Do:** show Prometheus Targets → the API target **UP**. Then show slide 15 of
`PlantPulse_v2_overview.pptx` (Results at a glance). *(If M020 or M037 alerts arrive at about 9:10,
point at the e-mail.)*

**Say:** "Prometheus monitors the service itself. Overall, on test data the model never saw:
- It detected 121 of 121 component failures in the 24 hours before they happened, with a mean PR-AUC
  of 0.99.
- It averaged 0.17 false alarms per machine per month, against 3.2 using v1's features.
- All 64 system checks and 80 automated tests pass.

The honest caveat is that this dataset is synthetic and hourly, so the architecture and the method
transfer to a real plant, but the accuracy number must be re-measured on real data. Thank you."

---

## D. After recording

```powershell
# Restore the committed attack results, which the live attack rewrote
Copy-Item $env:TEMP\attack_spoof_secured.backup.csv experiments\results\attack_spoof_secured.csv
git status        # experiments/results/ should show no changes now
```

Stop the replay if you like (Node-RED keeps running happily). The extra readings and alerts from the
demo stay in the database. That is harmless, because the dashboards and checks count all runs.

## E. If something goes wrong on camera

| Problem | What to do |
|---|---|
| No e-mail by about 4:30 | Show Grafana → **Alerts** instead (the alert is there even if the e-mail is slow). Say "the e-mail is on its way". |
| Attack script is slow or hangs | Stop it (Ctrl+C) and show `docs/results_security.md`, with its table of the recorded run. |
| `/ready` shows `db: false` | Run `docker start pp2-tsdb`. The API reconnects by itself on the next call. |
| Node-RED crashed | `start-nodered.ps1` restarts it within about 10 seconds (resilience test R2b). |
| You lose your place | Pause OBS (it has a pause button), find your place, and resume. Cut the gap when editing. |

**Editing (optional):** Clipchamp is built into Windows 10 and 11, and it is enough to trim the start
and the end and to cut pauses. Keep the total under 10:00.
