"""Wartungsagent (PA Phase 2): liest Risiko, Status und Schicht über OPC UA und ruft StartService auf.

Entscheidungsregel:
1. Nur während der Schicht (InShift = True) und wenn ein Techniker frei ist.
2. Nur Drucker, die nicht drucken (idle, ready, setup) und deren RiskScore >= Schwelle ist.
3. Nur wenn der Service (30 bis 45 Minuten) vor Schichtende fertig wird: Beginn bis 16:15 Uhr.
4. Höchstens so viele Services wie Techniker frei sind, der höchste Risikowert zuerst.
5. Jeder Aufruf und das Ergebnis werden in decision_log.csv protokolliert.
Kein force=True: ein laufender Druck wird nicht abgebrochen.

Aufruf (im Ordner C:\\Users\\siver\\iop_all, Simulation und Prädiktor laufen):
    .\\.venv\\Scripts\\python.exe maintenance_agent.py
"""
import asyncio
import csv
import os
from datetime import datetime

from asyncua import Client

URL = os.environ.get("OPC_URL", "opc.tcp://localhost:4840/printfarm")
THRESHOLD = float(os.environ.get("ASSIST_THRESHOLD", "0.4"))
LAST_START_MINUTE = 16 * 60 + 15  # Service muss bis 17:00 fertig sein (30 bis 45 Minuten)
LOG_FILE = "decision_log.csv"
POLL_SECONDS = 1.0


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
            "node": p,
            "state": await find(p, "State"),
            "risk": await find(p, "RiskScore"),
            "service": await find(p, "StartService"),
            "requested": False,  # wurde ein Service für diesen Drucker schon angefordert?
        })
        i += 1
    return printers


async def main():
    async with Client(URL) as client:
        root = client.nodes.objects
        clock = await find(root, "Clock")
        in_shift = await find(root, "InShift")
        techs = await find(root, "TechniciansFree")
        printers = await load_printers(root)
        print(f"Verbunden mit {URL}, {len(printers)} Drucker, Schwelle {THRESHOLD}")
        if None in (clock, in_shift, techs) or not printers:
            raise SystemExit("Clock, InShift, TechniciansFree oder Printer_i fehlt. Adressraum prüfen.")

        with open(LOG_FILE, "a", newline="", encoding="utf-8") as f:
            log = csv.writer(f, delimiter=";")
            if f.tell() == 0:
                log.writerow(["sim_time", "printer", "state", "risk", "free_techs", "result"])

            while True:
                now = await clock.read_value()
                shift = await in_shift.read_value()
                free = await techs.read_value()
                states = await client.read_values([p["state"] for p in printers])
                risks = await client.read_values([p["risk"] for p in printers])

                # Merken, welche Drucker wieder frei sind, damit neue Anforderungen möglich sind
                for p, state in zip(printers, states):
                    if state not in ("maintenance",) and p["requested"] and state in ("idle", "ready", "setup"):
                        p["requested"] = False

                sim_dt = datetime.fromisoformat(str(now)[:16])  # Clock kommt als Text
                minute_of_day = sim_dt.hour * 60 + sim_dt.minute
                timing_ok = minute_of_day <= LAST_START_MINUTE

                candidates = sorted(
                    [(r, p, s) for p, s, r in zip(printers, states, risks)
                     if s in ("idle", "ready", "setup") and r >= THRESHOLD and not p["requested"]],
                    key=lambda t: t[0], reverse=True,
                )

                if shift and timing_ok and free > 0:
                    for risk, p, state in candidates[:int(free)]:
                        result = await p["node"].call_method(p["service"].nodeid, False)
                        p["requested"] = True
                        log.writerow([now, p["id"], state, f"{risk:.4f}", free, result])
                        f.flush()
                        print(f"{now}  Drucker {p['id']}  Risiko {risk:.3f}  -> {result}")

                await asyncio.sleep(POLL_SECONDS)


if __name__ == "__main__":
    asyncio.run(main())
