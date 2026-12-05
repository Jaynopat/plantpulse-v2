# PlantPulse: simple demo script (about 9½ minutes, non-technical audience)

Structured around backup slide 33, "the journey of one reading" (Seal, Guard, Sense check, Look back,
Score, Decide, Explain, Act). For setup, tabs and logins, follow Section B of `DEMO_SCRIPT.md`.
Log in to everything before you start recording, but do not press Start yet.

**Never show on camera:** `.env`, `config/nodered.env`, `broker/conf/config.xml`, or the Node-RED broker and
email node settings.

---

**0:00–1:00 · Show the "journey of one reading" slide**
Say: "Machines break without warning, and that stops production. PlantPulse warns a technician a day before a
part fails, explains why, and refuses fake data. Every reading takes this eight-step journey in about one
second. Let me show it live."

**1:00–2:00 · Step 1, Seal (Node-RED)**
- Do: click **Start**.
- Say: "I've started the machine data, using two months the system has never seen. One hour of machine data is
  sent every second."
- Point along the top row and say: "Each reading gets a digital seal, like a wax seal on a letter. It is sent
  through an encrypted post office that only accepts logged-in senders."

**2:00–3:00 · Steps 2–3, Guard and sense check (Node-RED second row, then the /ready tab)**
- Say: "A security guard checks every seal. Anything fake, copied or changed is thrown out and logged."
- Do: open the /ready tab.
- Say: "The brain is running, with its verified model loaded. First it checks that the reading makes sense:
  nothing missing, nothing impossible."

**3:00–3:30 · Steps 4–6, Look back, score, decide (Grafana risk chart)**
Say: "It looks back over the last 3 hours, the last day and the last week, and at error codes and repairs. Four
small models, one for each machine part, each give the chance of that part failing in the next 24 hours. Then
it decides how serious it is: none, info, warning or critical."

**3:30–5:00 · Steps 7–8, Explain and act (the alert email for machine 15)**
- Say: "Here's an alert for machine 15, about a day before its failure. It says which part is at risk, how
  serious it is, and the top three reasons."
- Do: click **Confirm**, then the button on the page that opens.
- Say: "The technician decides. Confirm means it's a real problem. Dismiss means it's a false alarm, and that
  mutes alerts for this machine for a day."
- If the email for machine 21 arrives (about 4:45), say: "And there's the next one."

**5:00–6:00 · The manager's view (Grafana)**
- Say: "Managers see the history: the risk for each machine, the alerts, and 'did we warn in time?'"
- Also say: "This scorecard is from an earlier full run."

**6:00–7:30 · Attack it**
- Do: run `python -m experiments.attack_spoof`.
- Say: "Now I'm the hacker. I try 11 ways to break in or send fake data."
- When it finishes, say: "All 11 were blocked, and each one is logged with the reason."
- Do: show the Grafana rejected-messages panel.

**7:30–8:15 · Trust the model**
- Do: run `python scripts\verify_model.py --demo-tamper`.
- Say: "If anyone changes even one character of the model file, the system refuses to use it."

**8:15–8:45 · Health check (Prometheus → Status → Targets)**
Say: "This is the health monitor. It checks that the brain is alive."

**8:45–9:30 · Close**
Say: "On the two test months it warned before all 121 failures, about a day ahead, with 13 times fewer false
alarms than a simple rule. The data is synthetic, so the next step is real plant data. Thank you."

---

After recording, restore the attack results file (Section B, step 4 of `DEMO_SCRIPT.md`).
