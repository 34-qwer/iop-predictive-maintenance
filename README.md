# IoP Predictive Maintenance – Modul F (Drift und Nachtraining)

Vorhersage von Düsenverstopfungen (Blockaden) in einer simulierten 3D-Druckerei mit Wartungsagent, Kopplung über OPC UA.

## Voraussetzungen

- Docker Desktop (mit WSL 2)
- Für Training und MLflow zusätzlich eine Python-Umgebung mit `requirements.txt`

## Start der Regelschleife (Phase 2)

```powershell
docker compose up --build -d sim predictor maintenance
docker compose ps
docker compose logs --tail 30 predictor
docker compose logs --tail 30 maintenance
```

- `sim`: OPC UA-Server der Simulation auf Port 4840, Geschwindigkeit 2 Simulationsminuten pro Sekunde, Seed 1
- `predictor`: liest Leistung und Zustand je Drucker, berechnet das Ausfallrisiko und schreibt `RiskScore` und `EarlyWarning` zurück
- `maintenance`: startet Wartungen über `StartService`, wenn Risiko, Schicht und freie Techniker es erlauben

Andere Seeds: `SEED=17 docker compose up --build -d sim predictor maintenance`

Stoppen: `docker compose down`

## Entscheidungs- und Prädiktionsprotokoll

- `nachweis/decision_log.csv`: jede Wartungsentscheidung (Zeit, Drucker, Zustand, Risiko, freie Techniker, Ergebnis)
- `nachweis/predictor_log.csv`: Risiko je Drucker und Simulationsminute
- Aus dem Container kopieren: `docker compose cp maintenance:/app/decision_log.csv .\nachweis\decision_log.csv`

## Auswertung der Wartungsstrategien

```powershell
docker compose run --rm evaluate
```

Vergleicht „none“, „periodic:14“, „periodic:7“, „slope:0.3“ und den Assistenten über 10 Seeds und 120 Tage. Ergebnis: `data/eval_final.csv` (Kopie in `nachweis/eval_final.csv`).

## Modell (Phase 1)

- `train.py`: trainiert Logistische Regression, Entscheidungsbaum und kNN, protokolliert mit MLflow und registriert das Modell `blockage-predictor` (Alias `production`)
- MLflow-Server: `python -m mlflow server --backend-store-uri sqlite:///mlflow.db --port 5000`
- Trainierte Modelle für 6, 24 und 48 Stunden Horizont liegen in `models/`. Das Modell für die Regelschleife ist `models/h2880_logistic.joblib` (Horizont 48 h, nachtrainiert auf Daten mit Wartung).

## Dateien

| Datei | Zweck |
|---|---|
| `docker-compose.yml` | Dienste sim, predictor, maintenance, evaluate |
| `Dockerfile` | Image mit Simulation, Agenten und Modell |
| `predictor_agent.py` | OPC UA-Client, Risikoberechnung |
| `maintenance_agent.py` | Entscheidungsregel und Wartungsaufträge |
| `assistant.py`, `features.py` | Merkmale (E30, E120, Steigung) und Assistenten-Policy |
| `dataset.py`, `train.py` | Datensatz und Training mit MLflow |
| `phase1_metrics.py`, `lead_time.py` | Präzision, Recall, Vorwarnzeit |
| `printfarm/` | Simulation (Kurs) |
