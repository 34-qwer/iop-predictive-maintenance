"""Prädiktor-Agent (PA Phase 2), Version 3: liest die Simulation über OPC UA, berechnet das
Blockade-Risiko mit dem Modell aus Phase 1 und schreibt RiskScore und EarlyWarning zurück.

Version 3: zusätzlich werden die Merkmale E30, E120 und slope mitprotokolliert,
damit wir prüfen können, warum das Risiko so hoch ist.

Aufruf (im Ordner C:\\Users\\siver\\iop_all, Simulation läuft in einem anderen Fenster):
    .\\.venv\\Scripts\\python.exe predictor_agent.py
"""
import asyncio
import csv
import os

import joblib
import pandas as pd
from asyncua import Client

from features import FEATURES, FeatureBuffer

URL = os.environ.get("OPC_URL", "opc.tcp://localhost:4840/printfarm")
MODEL_DIR = os.environ.get("ASSIST_MODELS", "models")
MODEL_FILE = os.path.join(MODEL_DIR, "h2880_logistic.joblib")
THRESHOLD = float(os.environ.get("ASSIST_THRESHOLD", "0.4"))
LOG_FILE = "predictor_log.csv"
POLL_SECONDS = 0.1


async def find(node, name, depth=0):
    """Sucht einen Knoten nach Namen im Adressraum (begrenzte Tiefe)."""
    if depth > 5:
        return None
    for child in await node.get_children():
        browse = await child.read_browse_name()
        if browse.Name == name:
            return child
        found = await find(child, name, depth + 1)
        if found is not None:
            return found
    return None


async def load_printers(root):
    printers = []
    i = 0
    while True:
        p = await find(root, f"Printer_{i}")
        if p is None:
            break
        printers.append({
            "id": i,
            "state": await find(p, "State"),
            "power": await find(p, "TotalPower"),
            "risk": await find(p, "RiskScore"),
            "warn": await find(p, "EarlyWarning"),
            "buf": FeatureBuffer(),
        })
        i += 1
    return printers


async def main():
    model = joblib.load(MODEL_FILE)
    print(f"Modell geladen: {MODEL_FILE}, Schwelle {THRESHOLD}")

    async with Client(URL) as client:
        root = client.nodes.objects
        clock = await find(root, "Clock")
        printers = await load_printers(root)
        print(f"Verbunden mit {URL}, {len(printers)} Drucker gefunden")
        if clock is None or not printers:
            raise SystemExit("Clock oder Printer_i nicht gefunden. Adressraum prüfen.")

        state_nodes = [p["state"] for p in printers]
        power_nodes = [p["power"] for p in printers]
        write_nodes = []
        for p in printers:
            write_nodes += [p["risk"], p["warn"]]

        with open(LOG_FILE, "a", newline="", encoding="utf-8") as f:
            log = csv.writer(f, delimiter=";")
            if f.tell() == 0:
                log.writerow(["sim_time", "printer", "state", "power_kwh", "E30", "E120", "slope",
                              "risk", "early_warning"])

            last_key = None
            while True:
                now = await clock.read_value()
                key = str(now)[:16]  # eine Simulationsminute
                if key != last_key:
                    last_key = key
                    states = await client.read_values(state_nodes)
                    powers = await client.read_values(power_nodes)
                    values = []
                    for p, state, power in zip(printers, states, powers):
                        feats = p["buf"].update(state, power)
                        e30 = e120 = slope = ""
                        if feats is not None:
                            x = pd.DataFrame([feats])[FEATURES]
                            risk = float(model.predict_proba(x)[:, 1][0])
                            p["last"] = risk
                            e30, e120, slope = feats["E30"], feats["E120"], feats["slope"]
                        elif state in ("error", "maintenance"):
                            risk = 0.0  # Verschleiß wurde durch Störung oder Wartung zurückgesetzt
                            p["last"] = 0.0
                        else:
                            # Drucker steht (idle/ready/setup): letzten Risikowert halten,
                            # sonst kann der Wartungsagent ihn nie anfordern
                            risk = p.get("last", 0.0)
                        warn = risk >= THRESHOLD
                        values += [risk, warn]
                        log.writerow([key, p["id"], state, power, e30, e120, slope,
                                      f"{risk:.4f}", warn])
                    await client.write_values(write_nodes, values)
                    f.flush()
                await asyncio.sleep(POLL_SECONDS)


if __name__ == "__main__":
    asyncio.run(main())
