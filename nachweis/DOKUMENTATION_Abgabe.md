# Predictive Maintenance in einem geschlossenen Regelkreis (Modul F: Drift und Nachtraining)

Internet of Production, Prof. Dr.-Ing. U. Triltsch, Ostfalia Hochschule
Bearbeiter: Rodi Ali
Abgabe: 21.12.2026
Repository: github.com/34-qwer/iop-predictive-maintenance

## 1. Einleitung

In einer simulierten 3D-Druckerei mit sechs Druckern verstopfen die Düsen manchmal. Dann bricht der Druck ab, Filament geht verloren und der Drucker steht still. Ziel der Arbeit ist ein Regelkreis, der diese Ausfälle vorhersagt und rechtzeitig eine Wartung auslöst. Der Kreis besteht aus drei Teilen: der Simulation, einem Prädiktor, der das Risiko berechnet, und einem Wartungsagenten, der die Wartung startet. Die Teile kommunizieren nur über OPC UA. Der Regelkreis wird mit Docker gestartet.

Das Modul F (Drift und Nachtraining) untersucht, wie sich die Wartungsstrategie auf die Trainingsdaten auswirkt.

## 2. Zusammenfassung

Das Modell der logistischen Regression sagt Blockaden mit 48 Stunden Vorlauf zuverlässig voraus. Bei der Schwelle 0,4 liegt die Precision bei 0,61 und der Recall bei 0,79. Alle 61 Blockaden im Testzeitraum wurden vorher gewarnt, im Median 51,5 Stunden vorher.

Im Vergleich über zehn Simulationsläufe zu je 120 Tagen senkt jede Wartungsregel die Kosten deutlich. Ohne Wartung betragen die Kosten im Mittel 75.677 €, mit Wartung alle 14 Tage 70.598 €, alle 7 Tage 65.512 €. Die Schwellenregel (slope 0,3) kostet 51.698 €, der Agent mit dem nachtrainierten Modell 51.455 €. Beide Verfahren liegen damit gleichauf.

Das Nachtraining auf Daten mit Wartung hat den Agenten verbessert. In der früheren Auswertung in der Python-Umgebung sanken die Kosten von 64.554 € auf 53.932 €. Der Agent bleibt jedoch nicht eindeutig besser als die einfache Schwellenregel.

## 3. Konzept

Die Simulation erzeugt pro Minute Messwerte für jeden Drucker, darunter den kumulierten Stromverbrauch und den Zustand (idle, printing, ready, setup, error, maintenance). Aus dem Verbrauch berechnet der Prädiktor drei Merkmale: den Mittelwert der letzten 30 und 120 Minuten (E30, E120) und eine Steigung (slope). Das Merkmal E120 wird nur berechnet, wenn der Drucker mindestens 360 Minuten gedruckt hat.

Das Modell schätzt für jeden Drucker das Risiko, dass innerhalb des Horizonts eine Blockade auftritt. Der Prädiktor schreibt das Risiko als RiskScore zurück und setzt EarlyWarning, sobald das Risiko die Schwelle erreicht.

Der Wartungsagent startet eine Wartung über die Methode StartService, wenn alle Bedingungen erfüllt sind: Schicht aktiv, mindestens ein freier Techniker, Drucker im Zustand idle, ready oder setup, Risiko mindestens 0,4 und Start spätestens 16:15 Uhr. Er wartet nie einen laufenden Druck ab (kein force). Jede Entscheidung wird protokolliert.

## 4. Phase 1: Daten und Modell

**Daten.** Ein Referenzlauf ohne Wartung mit 1000 Aufträgen dauerte 207,9 Simulationstage und hatte 277 Blockaden bei einer Verfügbarkeit von 0,909.

**Training.** Vorhersage-Horizonte: 6 h, 24 h und 48 h. Zeitlicher Split ohne Mischen: 60 % Training, 20 % Validierung, 20 % Test. Verglichen wurden logistische Regression, Entscheidungsbaum (Tiefe 4) und kNN (k = 25). Die Auswahl erfolgte nur nach der Validierung (PR-AUC).

| Horizont | Modell | Val. PR-AUC | Test ROC-AUC | Test PR-AUC |
|---|---|---|---|---|
| 6 h | logistisch | 0,327 | 0,807 | 0,416 |
| 24 h | logistisch | 0,577 | 0,779 | 0,605 |
| 48 h | logistisch | 0,736 | 0,766 | 0,732 |

Die logistische Regression war in allen drei Horizonten auf der Validierung am besten. Das Modell für 48 Stunden wurde in MLflow als `blockage-predictor` Version 1 mit dem Alias `production` registriert.

**Trefferquote bei Schwelle 0,4 (Test, pro Minute).**

| Horizont | Precision | Recall | Falsch-Alarme (Minuten) |
|---|---|---|---|
| 6 h | 0,267 | 0,784 | 3697 |
| 24 h | 0,462 | 0,801 | 3664 |
| 48 h | 0,611 | 0,786 | 2947 |

**Vorwarnzeit (48 h).** 61 von 61 Blockaden wurden vorher gewarnt. Median 51,5 h, 10-%-Quantil 7,1 h, Maximum 214,3 h. Die Zahl zählt jede frühere Warnung, auch Fehlalarme.

## 5. Phase 2: Regelkreis

Drei Container laufen nebeneinander: `sim` (OPC UA-Server, Seed 1, 2 Simulationsminuten pro Sekunde), `predictor` und `maintenance`. Der Start erfolgt mit `docker compose up --build -d sim predictor maintenance`.

Das Entscheidungsprotokoll zeigt die erste Wartung am 06.01.2026 um 08:01:21 Uhr: Drucker 0, Risiko 0,8258, zwei freie Techniker, Ergebnis ACCEPTED. Die Protokolle `decision_log.csv` und `predictor_log.csv` liegen im Ordner `nachweis`.

Die Entscheidungsregel berücksichtigt nur Schwelle und Zeitfenster, nicht die Kosten je Entscheidung. Das ist eine bewusste Vereinfachung, die in der Reflexion behandelt wird.

## 6. Phase 2: Auswertung

Befehl: `docker compose run --rm evaluate`. Strategien: keine Wartung, periodisch 14 und 7 Tage, Schwelle slope 0,3, Agent (48 h, Schwelle 0,4). Seeds 1 bis 10, 120 Tage.

| Strategie | Blockaden (Ø) | Services (Ø) | Kosten (Ø) |
|---|---|---|---|
| keine Wartung | 161,4 | 0 | 75.677 € |
| periodisch 14 Tage | 141,6 | 49,5 | 70.598 € |
| periodisch 7 Tage | 121,9 | 96,3 | 65.512 € |
| Schwelle slope 0,3 | 54,6 | 265,6 | 51.698 € |
| Agent (48 h, 0,4) | 51,4 | 268,8 | 51.455 € |

Die Werte liegen nahe an der Referenz des Kurses (keine Wartung 163 Ausfälle und 75.625 €, 14 Tage 144 und 72.383 €, 7 Tage 122 und 64.928 €).

Die Schwelle 0,4 wurde auf Validierungsseeds (102 und 103, 60 Tage) geprüft. Sie war mit 20.600 € am günstigsten. Die Schwellen 0,2 (26.360 €), 0,3 (21.408 €), 0,5 (24.303 €) und 0,6 (22.737 €) waren teurer.

**Abweichung zu früheren Läufen.** Die früheren Auswertungen in der Python-Umgebung ergaben für keine Wartung 86.750 € und für die Schwellenregel 49.205 €. Die Paketversionen stimmen mit dem Container überein, die Ursache ist nicht geklärt. Ich verwende deshalb nur die Docker-Werte.

## 7. Modul F: Drift und Nachtraining

Das erste Modell wurde auf Daten ohne Wartung trainiert. Sobald der Agent wartet, ändern sich die Verläufe des Stromverbrauchs. Das Modell passt dann schlechter.

Für das Nachtraining wurde ein Datensatz mit der Schwellenregel (slope 0,3, Seed 201, 1000 Aufträge) erzeugt. Darauf wurde das Modell für 48 Stunden trainiert.

Im Vergleich über zehn Seeds in der Python-Umgebung senkte das Nachtraining die Kosten des Agenten von 64.554 € auf 53.932 € und die Zahl der Blockaden von 62 auf 52. Der Agent blieb damit knapp hinter der Schwellenregel (49.205 € in derselben Umgebung).

## 8. Reflexion

**1. Warum reicht hohe Genauigkeit allein nicht?** Ein Modell kann viele Ausfälle erkennen und trotzdem teuer sein. Bei 48 Stunden Vorlauf liegt die Precision bei 0,61. Rund 2.950 Minuten im Testzeitraum sind Fehlalarme. Jeder Fehlalarm kostet eine unnötige Wartung. Entscheidend ist deshalb das Kostenverhältnis von Fehlalarm und verpasstem Ausfall, nicht die Genauigkeit allein.

**2. Wie weit muss man voraussehen, und was kosten Fehlalarme?** Die Vorwarnung muss ausreichen, um die Wartung in der nächsten Schicht durchzuführen. Über das Wochenende ohne Techniker muss die Warnung am Freitag kommen. Der Vorlauf von 48 Stunden deckt die 61 Ausfälle im Test ab. Die Kosten eines Fehlalarms bestehen aus Techniker- und Stillstandszeit, die einer verpassten Blockade aus Stillstand und verlorenem Filament.

**3. Wie verändert die Strategie die Trainingsdaten?** Wenn der Agent wartet, sehen die Verläufe anders aus als ohne Wartung. Ein Modell, das nur mit Daten ohne Wartung trainiert wurde, passt danach schlechter. Das Nachtraining auf Daten mit Wartung hat den Agenten verbessert. Nach einer Strategieänderung sollte man neu trainieren.

**4. Grenzen der Simulation gegenüber der realen Anlage.** Die Simulation kennt nur die Ursachen, die modelliert wurden. Echte Blockaden haben weitere Ursachen, etwa Filamentfeuchte, Düsenverschleiß oder Umgebungstemperatur. Auch die Schicht- und Technikerlogik ist im Simulator fest vorgegeben. Die Ergebnisse zeigen, wie sich die Regel unter diesen Bedingungen verhält, sie sind keine Garantie für eine Anlage.

**5. Welche Entscheidungen trifft der Agent allein, welche schlägt er nur vor?** Der Agent startet Wartungen selbst, wenn Schicht, Techniker, Drucker, Risiko und Zeitfenster passen. Die Aktion ist klein und betrifft einen Drucker. Ein Abbruch eines laufenden Drucks ist ausgeschlossen. Schwellen ändert und Modelle registriert nur ein Mensch.

**6. Was muss sich für den echten Betrieb ändern?** Die Entscheidungsregel sollte Kosten je Fehlalarm und je verpasster Blockade berücksichtigen. Die Modellgüte im Betrieb muss überwacht werden, damit Drift früh auffällt. Nach Strategieänderungen ist Nachtraining mit Versionierung nötig. OPC UA braucht Zertifikate und Benutzerrechte, in der Simulation ist es anonym und unverschlüsselt. Die Protokolle müssen dauerhaft gespeichert und von einem Menschen geprüft werden.

## 9. Anhang: Reproduktion

1. Repository klonen, `docker compose up --build -d sim predictor maintenance`
2. Protokolle: `docker compose cp maintenance:/app/decision_log.csv .\nachweis\decision_log.csv`
3. Auswertung: `docker compose run --rm evaluate`
4. Training (venv): `python train.py data\train_seed101 --out models --register 2880`
