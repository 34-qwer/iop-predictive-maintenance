# Dokumentation: Internet of Production, Predictive Maintenance Control Loop

Stand: 15.12.2026, Rodi (Ostfalia, Maschinenbau). Modul F: Drift und Nachtraining.

## 1. Umgebung

- Phase 1 (Daten, Training, MLflow): Windows, Python-venv, mlflow 3.18.1, pandas 3.1.2, numpy 2.4.6, scikit-learn 1.9.1, joblib 1.6.0, holidays 0.110
- Phase 2 und Auswertung: Docker Desktop mit WSL 2, Image aus `Dockerfile`, Python 3.12, Paketversionen aus `requirements.txt`. Die Versionen sind identisch mit der venv.
- Repository: github.com/34-qwer/iop-predictive-maintenance

## 2. Phase 1: Daten erzeugen

Befehl:

```
python -m printfarm generate --jobs 1000 --seed 101 --truth --out data\train_seed101
```

Referenzlauf ohne Wartung: 1000 Aufträge in 207,9 Simulationstagen, 277 Blockaden, Verfügbarkeit 0,909, Kosten gesamt 108.943 €.

## 3. Phase 1: Modelle trainieren und in MLflow protokollieren

- Vorhersage-Horizonte: 6 h (360 min), 24 h (1440 min), 48 h (2880 min). Ziel: Blockade in diesem Zeitraum ja/nein.
- Zeitlicher Split ohne Mischen: 60 % Training, 20 % Validierung, 20 % Test.
- Modelle: logistische Regression, Entscheidungsbaum (Tiefe 4), kNN (k = 25).
- Auswahl nur nach Validierungsdaten (PR-AUC). Testdaten nur zur Kontrolle.

| Horizont | Modell | Val. PR-AUC | Test ROC-AUC | Test PR-AUC |
|---|---|---|---|---|
| 6 h | logistisch | 0,327 | 0,807 | 0,416 |
| 6 h | Baum | 0,294 | 0,803 | 0,368 |
| 6 h | kNN | 0,294 | 0,768 | 0,322 |
| 24 h | logistisch | 0,577 | 0,779 | 0,605 |
| 24 h | Baum | 0,554 | 0,776 | 0,577 |
| 24 h | kNN | 0,532 | 0,743 | 0,548 |
| 48 h | logistisch | 0,736 | 0,766 | 0,732 |
| 48 h | Baum | 0,716 | 0,760 | 0,709 |
| 48 h | kNN | 0,702 | 0,728 | 0,684 |

Befund: Die logistische Regression ist auf der Validierung in allen drei Horizonten am besten. Mit längerem Horizont steigt die PR-AUC.

Registrierung: Lauf `h2880_logistic` als Modell `blockage-predictor`, Version 1, Alias `production`.

### Trefferquote bei Schwelle 0,4 (Testdaten, pro Minute)

| Horizont | Precision | Recall | Falsch-Alarme |
|---|---|---|---|
| 6 h | 0,267 | 0,784 | 3697 |
| 24 h | 0,462 | 0,801 | 3664 |
| 48 h | 0,611 | 0,786 | 2947 |

### Vorwarnzeit (48 h, Schwelle 0,4)

61 Blockaden im Testzeitraum, 61 davon mit einer Warnung vorher (100 %). Median 51,5 h, 10-%-Quantil 7,1 h, Maximum 214,3 h. Die Zahl zählt jede frühere Warnung, auch Fehlalarme. Die Trefferquote pro Ereignis weicht deshalb von der Quote pro Minute ab.

## 4. Phase 2: Regelschleife über OPC UA

Drei Container laufen nebeneinander: `sim` (OPC UA-Server, Seed 1, 2 Simulationsminuten pro Sekunde), `predictor` (Risiko je Drucker, schreibt `RiskScore` und `EarlyWarning`), `maintenance` (startet Wartungen über `StartService`).

Start: `docker compose up --build -d sim predictor maintenance`

Der Wartungsagent wartet nur, wenn alle Bedingungen gelten: Schicht aktiv, freier Techniker, Drucker steht (Idle, Ready oder Setup), Risiko ≥ 0,4, Start spätestens 16:15 Uhr. Das erste Protokoll zeigt eine angenommene Wartung am 06.01.2026 um 08:01:21 Uhr (Drucker 0, Risiko 0,8258, zwei freie Techniker).

Der Wartungsagent entscheidet nur nach Schwelle und Zeitfenster. Er rechnet keine Kosten je Entscheidung. Das ist ein Punkt für die Reflexion.

## 5. Phase 2: Auswertung der Strategien

Befehl: `docker compose run --rm evaluate`
Strategien: keine Wartung, Wartung alle 14 Tage, alle 7 Tage, Schwelle `slope:0.3`, Agent (Horizont 48 h, Schwelle 0,4). Seeds 1 bis 10, 120 Tage.

| Strategie | Blockaden (Ø) | Services (Ø) | Kosten (Ø) |
|---|---|---|---|
| keine Wartung | 161,4 | 0 | 75.677 € |
| periodisch 14 Tage | 141,6 | 49,5 | 70.598 € |
| periodisch 7 Tage | 121,9 | 96,3 | 65.512 € |
| Schwelle (slope:0.3) | 54,6 | 265,6 | 51.698 € |
| Agent (48 h, 0,4) | 51,4 | 268,8 | 51.455 € |

Die Docker-Werte liegen nahe an der Kurs-Referenz (keine Wartung 163 / 75.625 €, 14 Tage 144 / 72.383 €, 7 Tage 122 / 64.928 €).

Befund: Beide Wartungsregeln senken die Kosten deutlich gegenüber keiner Wartung. Der Agent liegt 243 € unter der Schwellenregel. Dieser Unterschied liegt innerhalb der Streuung über die Seeds. Ich schreibe deshalb „vergleichbar“, nicht „besser“.

Modell-Nachtraining (Modul F): Das Modell für den Agenten wurde auf Daten aus einem Lauf mit Schwellen-Wartung (Seed 201) trainiert, nicht auf Daten ohne Wartung. Auf Seeds 1 bis 10 in der venv ergab das 53.932 €, mit dem alten Modell (ohne Wartungsdaten) 64.554 €. Die Docker-Auswertung nutzt das nachtrainierte Modell und kommt auf 51.455 €. Die venv-Zahlen für none (86.750 €) und slope (49.205 €) weichen von den Docker-Zahlen ab. Die Versionen der Pakete sind gleich, die Ursache ist nicht geklärt. Die Docker-Werte sind die Endergebnisse.

Schwelle: Auf Validierungsseeds 102 bis 103 (60 Tage) war 0,4 mit 20.600 € am günstigsten. Schwellen 0,2 (26.360 €), 0,3 (21.408 €), 0,5 (24.303 €) und 0,6 (22.737 €) lagen darüber.

Die Ergebnisdateien liegen in `nachweis/eval_final.csv` (pro Seed) und `nachweis/decision_log.csv` (Wartungsentscheidungen).

## 6. Fehler und Lösungen

- `mlflow` nicht erkannt: über `python -m mlflow` starten.
- `python` nicht gefunden (Windows-Store-Alias): vollen Pfad zu Anaconda nutzen.
- `Activate.ps1` durch Ausführungsrichtlinie blockiert: `.\.venv\Scripts\python.exe` direkt nutzen.
- Anaconda Navigator startet nicht: nicht behoben, das Projekt läuft im eigenen venv.
- `No module named printfarm`: falsche Kopie der Simulation. Richtig ist der Ordner aus dem Kurszip.
- MLflow-Speicherung schlug fehl (skops verweigert `sklearn.tree._tree.Tree`, `KDTree`, `EuclideanDistance64`). Lösung: `serialization_format="cloudpickle"`. Die Modelle haben wir selbst trainiert.
- Docker Desktop: erste Installation war für die falsche Architektur. Mit der AMD64-Version lief es.
- Prädiktor sendete bei hoher Geschwindigkeit unvollständige Minuten, Energiemerkmale waren falsch. Lösung: gebündelte OPC-UA-Zugriffe und Geschwindigkeit 2.
- Prädiktor hielt das Risiko bei stehenden Druckern auf 0, der Wartungsagent konnte sie nicht warten. Lösung: letztes Risiko halten, nur bei Fehler oder Wartung auf 0 setzen.
- Wartungsagent: Die Uhr kommt als Text, die Umwandlung in Datum schlug fehl. Lösung mit `datetime.fromisoformat`.
- Wartungsagent startete beim Hochfahren vor dem Simulationsserver. Der Verbindungsfehler verschwand nach dem zweiten Versuch.

## 7. Offene Punkte

- Dokumentation (max. 10 Seiten) mit Konzept, Ergebnissen und Reflexion finalisieren.
- Reflexion mit den sechs Pflichtfragen (Folie 18).
- Demo-Video (max. 5 Minuten) mit Live-Lauf.
- Klären mit Prof. Triltsch, welche Anforderungen gelten (Prüfungsvorleistung oder Projektarbeits-PDF).
- Logs des Prädiktors und Wartungsagenten bleiben im Container. Die Kopien in `nachweis/` sind Momentaufnahmen.
- MLflow-Einträge aus den Fehlversuchen (z. B. h360_knn25, h360_tree_depth4) sind Reste und können gelöscht werden.
