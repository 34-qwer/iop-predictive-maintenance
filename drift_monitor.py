"""Drift-Überwachung (Modul F): prüft wöchentlich, ob sich das Modell im Betrieb verändert.

Eingabe: predictor_log.csv (Trennzeichen ;) aus dem Prädiktor.
Spalten: sim_time;printer;state;power_kwh;E30;E120;slope;risk;early_warning

Referenz: die erste Woche mit Modellwerten. Jede spätere Woche wird dagegen geprüft:
1. Eingabe: Median von E120 weicht um mehr als 10 % ab.
2. Ausgabe: Median des Risikos weicht um mehr als 0,05 ab, oder der Anteil der Minuten
   mit Risiko >= 0,4 weicht um mehr als 10 Prozentpunkte ab.
3. Ergebnis: Blockaden (Übergang in den Zustand "error") pro Drucker und Tag
   verändern sich um mehr als den Faktor 2.

Zwei markierte Wochen hintereinander heißen: Nachtraining prüfen.

Aufruf (im Ordner iop_repo):
    python drift_monitor.py nachweis\\predictor_log.csv
Ergebnis: drift_report.csv und eine Tabelle in der Konsole.
"""
import csv
import statistics
import sys
from collections import defaultdict
from datetime import datetime

THRESHOLD = 0.4
MAX_E120_REL = 0.10
MAX_RISK_ABS = 0.05
MAX_SHARE_ABS = 0.10
MAX_RATE_RATIO = 2.0


def load(path):
    rows = []
    with open(path, encoding="utf-8") as f:
        for r in csv.reader(f, delimiter=";"):
            if len(r) < 9 or r[0] == "sim_time":
                continue
            rows.append(r)
    return rows


def weekly_stats(rows):
    weeks = defaultdict(lambda: {"e120": [], "risk": [], "above": 0, "n": 0, "blockades": 0,
                                 "printers": set(), "days": set()})
    last_state = {}
    for sim_time, printer, state, _kwh, _e30, e120, _slope, risk, _ew in rows:
        t = datetime.fromisoformat(sim_time)
        iso = t.isocalendar()
        key = f"{iso.year}-KW{iso.week:02d}"
        w = weeks[key]
        w["printers"].add(printer)
        w["days"].add(t.date())
        if state == "error" and last_state.get(printer) != "error":
            w["blockades"] += 1
        last_state[printer] = state
        if e120 != "" and risk != "":
            w["e120"].append(float(e120))
            r = float(risk)
            w["risk"].append(r)
            w["n"] += 1
            if r >= THRESHOLD:
                w["above"] += 1

    result = []
    for key in sorted(weeks):
        w = weeks[key]
        if w["n"] == 0:
            continue
        days = max(len(w["days"]), 1)
        rate = w["blockades"] / (len(w["printers"]) * days) if w["printers"] else 0.0
        result.append({
            "woche": key,
            "n": w["n"],
            "e120": statistics.median(w["e120"]),
            "risk": statistics.median(w["risk"]),
            "share": w["above"] / w["n"],
            "rate": rate,
        })
    return result


def main(path):
    weeks = weekly_stats(load(path))
    if not weeks:
        raise SystemExit("Keine Modellwerte im Log gefunden.")
    ref = weeks[0]
    print(f"Referenz: {ref['woche']} (E120 {ref['e120']:.3f}, Risiko {ref['risk']:.3f}, "
          f"Anteil {ref['share']:.2f}, Ausfälle/Drucker/Tag {ref['rate']:.4f})\n")

    report = []
    print(f"{'Woche':<10}{'n':>7}{'E120':>8}{'Risiko':>9}{'>=0,4':>8}{'Ausf/Dr/Tag':>13}  Markierung")
    for w in weeks:
        flags = []
        if abs(w["e120"] - ref["e120"]) / ref["e120"] > MAX_E120_REL:
            flags.append("Eingabe")
        if abs(w["risk"] - ref["risk"]) > MAX_RISK_ABS:
            flags.append("Risiko")
        if abs(w["share"] - ref["share"]) > MAX_SHARE_ABS:
            flags.append("Anteil")
        if ref["rate"] > 0 and w["rate"] > 0:
            ratio = w["rate"] / ref["rate"]
            if ratio > MAX_RATE_RATIO or ratio < 1 / MAX_RATE_RATIO:
                flags.append("Ausfallrate")
        mark = ", ".join(flags) if flags else "ok"
        if w is ref:
            mark = "Referenz"
        report.append([w["woche"], w["n"], round(w["e120"], 3), round(w["risk"], 3),
                       round(w["share"], 3), round(w["rate"], 4), mark])
        print(f"{w['woche']:<10}{w['n']:>7}{w['e120']:>8.3f}{w['risk']:>9.3f}"
              f"{w['share']:>8.2f}{w['rate']:>13.4f}  {mark}")

    with open("drift_report.csv", "w", newline="", encoding="utf-8") as f:
        out = csv.writer(f, delimiter=";")
        out.writerow(["woche", "n", "e120_median", "risiko_median", "anteil_ueber_schwelle",
                      "ausfaelle_pro_drucker_tag", "markierung"])
        out.writerows(report)

    flagged = [r[0] for r in report if r[6] not in ("ok", "Referenz")]
    if len(flagged) >= 2:
        print("\nHinweis: mehrere Wochen markiert. Nachtraining prüfen.")
    print("\nBericht geschrieben: drift_report.csv")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Aufruf: python drift_monitor.py <predictor_log.csv>")
    main(sys.argv[1])
