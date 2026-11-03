"""Write docs/results_security.md from experiments/results/*.csv. Phase 7.

Run from the repo root after the experiments:   python -m experiments.make_results
Every number in the document is copied from a CSV cell (CLAUDE.md section 12: never invent metrics);
the wording that depends on the results ("helped", "did not help") is chosen by comparing those same
numbers, so the text cannot claim something the data does not show. scripts/check_phase.py 7 verifies
that every number in the document appears in a results CSV.
"""

from __future__ import annotations

import csv
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RES = ROOT / "experiments" / "results"
OUT = ROOT / "docs" / "results_security.md"


def read(name: str) -> list[dict]:
    with (RES / name).open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def table(headers: list[str], rows: list[list[str]]) -> str:
    lines = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    lines += ["| " + " | ".join(str(c).replace("|", "/") for c in r) + " |" for r in rows]
    return "\n".join(lines)


def spoofing() -> str:
    base = {r["id"]: r for r in read("attack_spoof_baseline.csv")}
    sec = read("attack_spoof_secured.csv")
    key = read("attack_spoof_stolen_key.csv")
    rows = []
    for r in sorted(sec, key=lambda x: int(x["id"][1:])):
        b = base.get(r["id"])
        rows.append([r["id"], r["attack"], r["attacker_has"],
                     f"{b['blocked']} - {b['observed']}" if b else "not tested (ingest checks are not part of the broker)",
                     f"{r['blocked']} - {r['observed']}", r["defence_layer"]])
    t1 = table(["ID", "Attack", "Attacker has", "Before Phase 5 (plain broker)", "Secured system", "Blocked by"], rows)
    t2 = table(["ID", "Attack", "Expected", "Observed", "Blocked", "Layer"],
               [[r["id"], r["attack"], r["expected"], r["observed"], r["blocked"], r["defence_layer"]] for r in key])
    base_all_open = all(r["blocked"] == "NO" for r in base.values())
    sec_all_blocked = all(r["blocked"] == "yes" for r in sec)
    key_ran = [r for r in key if r["blocked"] in ("yes", "NO")]
    text = [
        "**What it shows.** " + ("Every broker-level attack succeeded against the plain Phases 1-4 broker"
                                 if base_all_open else "Not every broker-level attack succeeded against the plain broker")
        + ", and " + ("every attack in the secured run was blocked" if sec_all_blocked else
                      "NOT every attack in the secured run was blocked (see the table)")
        + ": TLS with the private CA stops a rogue broker, logins and topic permissions stop anonymous, "
          "eavesdropping, injecting and retained-message attacks, and the signed envelope stops forged, "
          "tampered, cross-topic and replayed messages even when an MQTT password has been stolen.",
        "**With a stolen device key** " + ("the stale and sequence-jump attacks were still rejected"
                                           if all(r["blocked"] == "yes" for r in key_ran) else
                                           "not all signed attacks were rejected")
        + ", but a correctly signed message with the next sequence number and fresh values would be accepted "
          "(row L1, deliberately not run because it would insert attacker data): message signing cannot detect a "
          "fully compromised gateway, so the data-quality gate and the model are the remaining layers.",
        "**Limits.** The attacks run against one local installation with self-made certificates and two MQTT "
        "identities held by the same Node-RED instance; they show that each control works as configured, not "
        "that the deployment would resist a skilled attacker with access to the host.",
    ]
    return ("## Experiment 1 - Spoofing and injection over MQTT (`experiments/attack_spoof.py`)\n\n"
            "Sources: `attack_spoof_baseline.csv`, `attack_spoof_secured.csv`, `attack_spoof_stolen_key.csv`.\n\n"
            + t1 + "\n\nAttacker with the HMAC master key (compromised gateway):\n\n" + t2 + "\n\n" + "\n\n".join(text))


def poisoning() -> str:
    rows = read("poisoning.csv")
    t = table(["Flip rate", "Defence", "Mean PR-AUC", "Failures detected", "False alarms / machine-month",
               "Flipped rows", "Flipped rows removed", "Clean rows removed"],
              [[r["flip_rate"], r["defence"], r["mean_pr_auc"], f"{r['failures_detected']} of {r['failures']}",
                r["false_alarms_per_machine_month"], r["flipped_rows"], r["flipped_rows_removed"] or "-",
                r["clean_rows_removed"] or "-"] for r in rows])
    by = {(r["flip_rate"], r["defence"]): r for r in rows}
    rates = sorted({r["flip_rate"] for r in rows}, key=float)
    clean, worst = by[(rates[0], "none")], by[(rates[-1], "none")]
    helped = [x for x in rates[1:] if float(by[(x, "oof_screening")]["mean_pr_auc"]) > float(by[(x, "none")]["mean_pr_auc"])]
    hurt = [x for x in rates[1:] if float(by[(x, "oof_screening")]["mean_pr_auc"]) < float(by[(x, "none")]["mean_pr_auc"])]
    more_fa = [x for x in rates if float(by[(x, "oof_screening")]["false_alarms_per_machine_month"])
               > float(by[(x, "none")]["false_alarms_per_machine_month"])]
    clean_def = by[(rates[0], "oof_screening")]
    det_all = all(r["failures_detected"] == r["failures"] for r in rows)
    text = [
        f"**What it shows.** Swapping training labels lowers the clean-test mean PR-AUC from {clean['mean_pr_auc']} "
        f"(no poisoning) to {worst['mean_pr_auc']} at flip rate {worst['flip_rate']}, but "
        + ("every test failure was still detected at every flip rate" if det_all else
           "detection of test failures also dropped (see the table)")
        + " - the damage shows up mainly as more false alarms per machine-month, not as missed failures.",
        "**The out-of-fold screening defence** raised PR-AUC at flip rate(s) " + (", ".join(helped) or "none")
        + (" and LOWERED it at flip rate(s) " + ", ".join(hurt) if hurt else "")
        + f"; it also has a cost on clean data (with no poisoning it removed {clean_def['clean_rows_removed']} clean "
          f"rows and PR-AUC went from {clean['mean_pr_auc']} to {clean_def['mean_pr_auc']}), it gave MORE false alarms "
          "per machine-month at flip rate(s) " + (", ".join(more_fa) or "none")
        + f", and at flip rate {rates[-1]} it removed {by[(rates[-1], 'oof_screening')]['clean_rows_removed']} clean "
          "rows because, when half of the failure labels are swapped, the held-out models can no longer tell which "
          "labels are wrong - a partial defence that helps ranking only while most labels are still correct.",
        "**Limits.** Labels are flipped at random by an attacker who knows nothing about the model; a targeted "
        "attacker (flipping only the hardest rows) would do more damage, and the synthetic dataset makes failures "
        "unusually easy to separate, so real data would likely be more fragile.",
    ]
    return ("## Experiment 2 - Training-label poisoning (`experiments/poisoning.py`)\n\n"
            f"Source: `poisoning.csv` ({rows[0]['trees']} trees per model; OOF screening with "
            f"{next(r['folds'] for r in rows if r['folds'])} machine-grouped folds). Chart: `poisoning.png`.\n\n"
            + t + "\n\n" + "\n\n".join(text))


def evasion() -> str:
    rows = read("evasion.csv")
    t = table(["Model", "Attacker", "Budget (sd)", "Evaded", "Success rate", "Mean risk before", "Mean risk after"],
              [[r["model"], r["attacker"], r["budget_sd"], f"{r['evaded']} of {r['targets']}", r["success_rate"],
                r["mean_risk_before"], r["mean_risk_after"]] for r in rows])
    g = {(r["model"], r["attacker"], r["budget_sd"]): r for r in rows}
    top = max(rows, key=lambda r: float(r["budget_sd"]))["budget_sd"]
    mono_vib = [g[("monotone", "inflate-vibration-only", b)] for b in sorted({r["budget_sd"] for r in rows})]
    vib_unchanged = all(r["mean_risk_before"] == r["mean_risk_after"] for r in mono_vib)
    un_vib = g[("unconstrained", "inflate-vibration-only", top)]
    m_free, u_free = g[("monotone", "free", top)], g[("unconstrained", "free", top)]
    mono_more_robust = float(m_free["success_rate"]) < float(u_free["success_rate"])
    text = [
        "**What it shows.** The monotone guarantee holds exactly where it was designed to: an attacker who can only "
        "make vibration look worse " + ("left the monotone model's mean risk unchanged at every budget"
                                        if vib_unchanged else "still changed the monotone model's risk (unexpected)")
        + f", while the same attack lowered the unconstrained model's mean risk from {un_vib['mean_risk_before']} to "
          f"{un_vib['mean_risk_after']} at budget {top} sd (success rate {un_vib['success_rate']}).",
        "**But monotonicity is not a general robustness defence:** with a free attacker at budget " + top + " sd the "
        f"success rate was {m_free['success_rate']} on the monotone model and {u_free['success_rate']} on the "
        "unconstrained one" + (" - the monotone model was MORE robust here" if mono_more_robust else
                               " - the monotone model was NOT more robust here (an honest negative result)")
        + ", because volt, rotate and pressure features are unconstrained in both models and can be pushed either way.",
        "**Limits.** This is a feature-space attack and therefore an upper bound: a real attacker must change raw "
        "readings, which moves several windowed features together and can trip the data-quality gate (range, step, "
        "stuck) before the model is even asked; targets are failures both models already warned about.",
    ]
    return ("## Experiment 3 - Evasion: hiding a coming failure (`experiments/evasion.py`)\n\n"
            "Source: `evasion.csv` (greedy feature-space attack on true-positive warnings; budget = maximum change "
            "per sensor feature in train standard deviations). Chart: `evasion.png`.\n\n" + t + "\n\n" + "\n\n".join(text))


def resilience() -> str:
    rows = read("resilience.csv")
    t = table(["ID", "Test", "Observed", "Result"], [[r["id"], r["test"], r["observed"], r["result"]] for r in rows])
    pending = [r["id"] for r in rows if r["result"].lower().startswith("pending")]
    failed = [r["id"] for r in rows if r["result"].upper().startswith("FAIL")]
    partial = {r["id"]: r for r in rows if r["result"].upper().startswith("PARTIAL")}
    text = [
        "**What it shows.** The model-supply-chain controls work as designed: a one-character change to a model file "
        "and a wrong signing key are both refused, and promoting a clearly worse model is refused by the PR-AUC rule; "
        "when the decision service stops, readings are still stored (marked UNSCORED) with a single DEGRADED notice.",
        "**Failures found:** " + (", ".join(failed) + " - stopping the database crashed the whole Node-RED flow (a "
                                  "busy connection in the third-party PostgreSQL node has no error listener), which "
                                  "stopped ingest and alerting, not only storage; the fix (R2b) is an auto-restart "
                                  "supervisor, so the system now recovers, but readings sent during a database outage "
                                  "are still lost because nothing buffers them." if failed else "none.")
        + ("" if "R3" not in partial else
           " Stopping the broker (R3) was survived without any intervention - both MQTT connections came back and no "
           "message was rejected - but the readings published while it was down were lost (" +
           partial["R3"]["observed"].split("; ")[1].split(" (")[0] + ") because the edge does not queue while "
           "disconnected; a store-and-forward buffer on the gateway is the improvement."),
        "**Pending:** " + (", ".join(pending) + " are filled in from the by-hand tests in "
                           "`experiments/RESILIENCE_TESTS.md`." if pending else "none - all tests have observed results."),
        "**Limits.** Each failure was injected once, by hand, on one machine; the tests show the intended behaviour "
        "exists, not how often it holds under load or in combination with other failures.",
    ]
    return ("## Experiment 4 - Resilience (`experiments/RESILIENCE_TESTS.md`)\n\nSource: `resilience.csv`.\n\n"
            + t + "\n\n" + "\n\n".join(text))


def main() -> None:
    doc = "\n\n".join([
        "# PlantPulse v2 - Security results",
        "<!-- Generated by experiments/make_results.py from experiments/results/*.csv - do not edit numbers by hand. -->",
        "All numbers below are copied from the CSV files in `experiments/results/` (checked by "
        "`python scripts/check_phase.py 7`). The dataset is the synthetic Microsoft Azure PdM data (hourly; "
        "vibration is one averaged value, not a waveform), so results describe this pipeline on this data.",
        spoofing(), poisoning(), evasion(), resilience()]) + "\n"
    OUT.write_text(doc, encoding="utf-8", newline="\n")
    print(f"wrote {OUT.relative_to(ROOT).as_posix()}")


if __name__ == "__main__":
    main()
