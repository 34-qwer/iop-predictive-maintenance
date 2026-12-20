# Predictive Maintenance in einem geschlossenen Regelkreis (Modul F: Drift und Nachtraining)

Internet of Production, Prof. Dr.-Ing. U. Triltsch, Ostfalia Hochschule
Bearbeiter: Rodi Ali
Abgabe: 21.12.2026
Repository: github.com/34-qwer/iop-predictive-maintenance

## 1. Einleitung

In einer simulierten 3D-Druckerei mit sechs Druckern verstopfen die Düsen manchmal. Dann bricht der Druck ab, Filament geht verloren und der Drucker steht still. Ziel der Arbeit ist ein Regelkreis, der diese Ausfälle vorhersagt und rechtzeitig eine Wartung auslöst. Der Kreis besteht aus drei Teilen: der Simulation, einem Prädiktor, der das Risiko berechnet, und einem Wartungsagenten, der die Wartung startet. Die Teile kommunizieren nur über OPC UA. Der Regelkreis wird mit Docker gestartet.

Die Arbeit ordnet sich in die Blöcke Digital Twin und KI ein. Der Regelkreis schreibt Befehle automatisch an die Anlage zurück. Nach der Klassifikation von Kritzinger ist er damit ein Digital Twin im Datenfluss, auch wenn das Modell nicht online aktualisiert wird. Die Blockaden sind selten. Das Klassenungleichgewicht wird deshalb mit gewichteten Klassen behandelt.

Das Modul F (Drift und Nachtraining) untersucht, wie sich die Wartungsstrategie auf die Trainingsdaten auswirkt.

## 2. Zusammenfassung

Das Modell der logistischen Regression erkennt Blockaden mit 48 Stunden Vorlauf. Bei der Schwelle 0,4 liegt die Precision bei 0,61 und der Recall bei 0,79, es gibt also viele Fehlalarme. Alle 61 Blockaden im Testzeitraum wurden vorher gewarnt, im Median 51,5 Stunden vorher.

Im Vergleich über zehn Simulationsläufe zu je 120 Tagen senkt jede Wartungsregel die Kosten deutlich. Ohne Wartung betragen die Kosten im Mittel 75.677 €, mit Wartung alle 14 Tage 70.598 €, alle 7 Tage 65.512 €. Die Schwellenregel (slope 0,3) kostet 51.698 €, der Agent mit dem nachtrainierten Modell 51.455 €. Beide Verfahren liegen damit gleichauf.

Das Nachtraining auf Daten mit Wartung hat den Agenten verbessert. In der frühen Auswertung sanken die Kosten von 64.554 € auf 53.932 € (Details in Abschnitt 6). Der Agent bleibt jedoch nicht eindeutig besser als die einfache Schwellenregel.

## 3. Konzept

Die Simulation erzeugt pro Minute Messwerte für jeden Drucker, darunter den kumulierten Stromverbrauch und den Zustand (idle, printing, ready, setup, error, maintenance). Aus dem Verbrauch berechnet der Prädiktor drei Merkmale: den Mittelwert der letzten 30 und 120 Minuten (E30, E120) und eine Steigung (slope). Das Merkmal E120 wird nur berechnet, wenn der Drucker mindestens 360 Minuten gedruckt hat. Längere Fenster über Auftragsgrenzen hinweg haben wir nicht untersucht. Die Merkmale stammen nur aus dem kumulierten Stromverbrauch. Die versteckten Größen der Simulation werden nicht als Merkmal genutzt.

Das Modell schätzt für jeden Drucker das Risiko, dass innerhalb des Horizonts eine Blockade auftritt. Der Prädiktor schreibt das Risiko als RiskScore zurück und setzt EarlyWarning, sobald das Risiko die Schwelle erreicht.

Der Wartungsagent startet eine Wartung über die Methode StartService, wenn alle Bedingungen erfüllt sind: Schicht aktiv, mindestens ein freier Techniker, Drucker im Zustand idle, ready oder setup, Risiko mindestens 0,4 und Start spätestens 16:15 Uhr. Er wartet nie einen laufenden Druck ab (kein force), sondern wählt nur Drucker, die gerade nicht drucken. Ein laufender Auftrag wird also zu Ende gedruckt. Der Agent prüft jede Minute neu, ob ein Drucker frei und die Schicht aktiv ist, so dass die nächste Wartung im selben Schichtfenster erfolgen kann. Die Startgrenze 16:15 Uhr sorgt dafür, dass eine Wartung von 30 bis 45 Minuten vor Schichtende abgeschlossen ist. Jede Entscheidung wird protokolliert.

## 4. Phase 1: Daten und Modell

**Daten.** Ein Referenzlauf ohne Wartung mit 1000 Aufträgen dauerte 207,9 Simulationstage und hatte 277 Blockaden bei einer Verfügbarkeit von 0,909.

**Training.** Vorhersage-Horizonte: 6 h, 24 h und 48 h. Zeitlicher Split ohne Mischen: 60 % Training, 20 % Validierung, 20 % Test. Verglichen wurden logistische Regression, Entscheidungsbaum (Tiefe 4) und kNN (k = 25). Die Auswahl erfolgte nur nach der Validierung (PR-AUC).

| Horizont | Modell | Val. PR-AUC | Test ROC-AUC | Test PR-AUC |
|---|---|---|---|---|
| 6 h | logistisch | 0,327 | 0,807 | 0,416 |
| 24 h | logistisch | 0,577 | 0,779 | 0,605 |
| 48 h | logistisch | 0,736 | 0,766 | 0,732 |

Die logistische Regression war in allen drei Horizonten auf der Validierung am besten.

**Begründung des Horizonts.** Wartung ist nur Montag bis Freitag von 8 bis 17 Uhr an stehenden Druckern möglich. Ein Horizont von 6 Stunden lässt oft keine Zeit für die nächste Schicht. Bei 48 Stunden steigt die Precision von 0,27 auf 0,61, der Recall bleibt bei rund 0,79. Ein Fehlalarm kostet eine Wartung von rund 55 €, eine verpasste Blockade rund 470 €. Deshalb wird der längere Horizont gewählt. Das Modell für 48 Stunden wurde in MLflow als `blockage-predictor` Version 1 mit dem Alias `production` registriert.

**Trefferquote bei Schwelle 0,4 (Test, pro Minute).**

| Horizont | Precision | Recall | Falsch-Alarme (Minuten) |
|---|---|---|---|
| 6 h | 0,267 | 0,784 | 3697 |
| 24 h | 0,462 | 0,801 | 3664 |
| 48 h | 0,611 | 0,786 | 2947 |

**Vorwarnzeit (48 h).** 61 von 61 Blockaden wurden vorher gewarnt. Median 51,5 h, 10-%-Quantil 7,1 h, Maximum 214,3 h. Die Zahl zählt jede frühere Warnung, auch Fehlalarme.

## 5. Phase 2: Regelkreis

Drei Container laufen nebeneinander: `sim` (OPC UA-Server, Seed 1, 2 Simulationsminuten pro Sekunde; der Kurs nennt 60 als Standard, bei höherer Geschwindigkeit hat der Prädiktor Minuten übersprungen), `predictor` und `maintenance`. Der Start erfolgt mit `docker compose up --build -d sim predictor maintenance`.

Das Entscheidungsprotokoll zeigt die erste Wartung am 06.01.2026 um 08:00:21 Uhr: Drucker 0, Risiko 0,8258, zwei freie Techniker, Ergebnis ACCEPTED. Die Protokolle `decision_log.csv` und `predictor_log.csv` liegen im Ordner `nachweis`.

**Entscheidungsregel und Kosten.** Das Risiko allein entscheidet nicht. Eine Wartung wird nur gestartet, wenn alle Bedingungen gleichzeitig gelten: Das Risiko liegt mindestens bei der Schwelle 0,4, der Drucker druckt gerade nicht (idle, ready oder setup), eine Schicht läuft, ein Techniker ist frei und der Service beginnt spätestens um 16:15 Uhr. Ein laufender Auftrag wird nicht unterbrochen; der Drucker kommt in das nächste Wartungsfenster, sobald er frei ist. Die Schwelle ist eine Kostenentscheidung. Aus den Kosten ergibt sich eine einfache Rechnung: Eine Wartung kostet rund 55 € (30 € plus 40 €/h für rund 37 Minuten). Eine Blockade kostet rund 470 €, weil sie im Mittel rund 11,7 Stunden Stillstand verursacht. Daraus folgt die Schwelle 55 / 470 ≈ 0,12. Auf den Validierungsseeds 102 und 103 (60 Tage) verursacht diese Schwelle Kosten von 22.040 €, die Schwelle 0,4 nur 20.600 €. Der Score des Modells ist keine kalibrierte Wahrscheinlichkeit (Median im Training 0,47). Deshalb wird die Schwelle über die simulierten Kosten bestimmt und nicht über die einfache Rechnung. Die Zeitlogik folgt aus dem Schichtkalender: Ein Service von 30 bis 45 Minuten muss vor 17 Uhr enden, deshalb die Startgrenze 16:15 Uhr. Ein Drucker, der mitten im Auftrag steht, wird nicht unterbrochen, weil ein Abbruch Filament und Druckzeit verschwendet; er wird im nächsten freien Moment der Schicht gewartet oder am folgenden Schichtbeginn.

## 6. Phase 2: Auswertung

Befehl: `docker compose run --rm evaluate`. Strategien: keine Wartung, periodisch 14 und 7 Tage, Schwelle slope 0,3, Agent (48 h, Schwelle 0,4). Seeds 1 bis 10, 120 Tage.

| Strategie | Blockaden (Ø) | Services (Ø) | Kosten (Ø) |
|---|---|---|---|
| keine Wartung | 161,4 | 0 | 75.677 € |
| periodisch 14 Tage | 141,6 | 49,5 | 70.598 € |
| periodisch 7 Tage | 121,9 | 96,3 | 65.512 € |
| Schwelle slope 0,3 | 54,6 | 265,6 | 51.698 € |
| Agent (48 h, 0,4) | 51,4 | 268,8 | 51.455 € |

Weitere Kennzahlen (Mittel über 10 Seeds): Stillstand 1.888 h ohne Wartung gegenüber 1.083 h mit dem Agenten, Verfügbarkeit 0,89 gegenüber 0,94, verlorenes Filament 6.540 g gegenüber 3.461 g.

Die Werte liegen nahe an der Referenz des Kurses (keine Wartung 163 Ausfälle und 75.625 €, 14 Tage 144 und 72.383 €, 7 Tage 122 und 64.928 €). Die Referenz nennt Mittelwerte über 5 Szenarien, wir haben 10 Seeds ausgewertet. Die Werte sind deshalb nicht identisch vergleichbar. Die finalen Seeds werden bei der Abgabe festgelegt; die Auswertung ist für sie wiederholbar.

Die Schwelle 0,4 wurde auf Validierungsseeds (102 und 103, 60 Tage) geprüft. In Docker ergab sie 20.600 €, die Schwelle 0,12 dagegen 22.040 €. Die Vergleichswerte für 0,2 (26.360 €), 0,3 (21.408 €), 0,5 (24.303 €) und 0,6 (22.737 €) stammen aus der frühen Umgebung und sind in Docker noch nicht nachgerechnet.

**Abweichung zu früheren Läufen.** Frühe Läufe entstanden in einer lokalen Python-Umgebung. Die Endauswertung läuft in Docker mit den Paketversionen aus der `requirements.txt`. Auf den Validierungsseeds 102 und 103 ergibt Schwelle 0,4 in beiden Umgebungen dasselbe Ergebnis (20.599,90 €). Bei den Kostenwerten der früheren Läufe gibt es Abweichungen, deren Ursache wir nicht vollständig geklärt haben. Die Docker-Werte sind die Endergebnisse.

## 7. Modul F: Drift und Nachtraining

Ich habe Modul F gewählt, weil die Wartung die Daten selbst verändert. Das ist die Kernfrage des Regelkreises. Das erste Modell wurde auf Daten ohne Wartung trainiert. Sobald der Agent wartet, ändern sich die Verläufe des Stromverbrauchs. Das Modell passt dann schlechter.

Für das Nachtraining wurde ein Datensatz mit der Schwellenregel (slope 0,3, Seed 201, 1000 Aufträge) erzeugt. Darauf wurde das Modell für 48 Stunden trainiert.

In der frühen Auswertung über zehn Seeds senkte das Nachtraining die Kosten des Agenten von 64.554 € auf 53.932 € und die Zahl der Blockaden von 62 auf 52. In der Docker-Auswertung liegen Agent und Schwellenregel gleichauf (51.455 € gegenüber 51.698 €). Die frühen Läufe in der lokalen Umgebung zeigten einen größeren Abstand zugunsten der Schwellenregel.

**Drift-Überwachung.** Das Skript `drift_monitor.py` liest das Prädiktor-Log und bildet jede Woche Median und Anteil der Warnungen ab. Die erste Woche dient als Referenz. Eine spätere Woche wird markiert, wenn der E120-Median um mehr als 10 %, der Risiko-Median um mehr als 0,05 oder der Anteil der Warnungen über 0,4 um mehr als 10 Prozentpunkte abweicht, oder wenn sich die Ausfallrate pro Drucker und Tag mehr als verdoppelt oder halbiert. Zwei markierte Wochen hintereinander heißen: Nachtraining prüfen. Der Prototyp wurde auf einem Log mit einer Woche getestet. Ein Befund über Drift braucht einen längeren Betrieb.

## 8. Reflexion

**1. Warum reicht hohe Genauigkeit allein nicht?** Ein Modell kann viele Ausfälle erkennen und trotzdem teuer sein. Bei 48 Stunden Vorlauf liegt die Precision bei 0,61. Rund 2.950 Minuten im Testzeitraum sind Fehlalarme. Jeder Fehlalarm kostet eine unnötige Wartung. Entscheidend ist deshalb das Kostenverhältnis von Fehlalarm und verpasstem Ausfall, nicht die Genauigkeit allein.

**2. Wie weit muss man voraussehen, und was kosten Fehlalarme?** Wartung ist nur Montag bis Freitag von 8 bis 17 Uhr möglich. Ein Wochenende ohne Schicht dauert von Freitag 17 Uhr bis Montag 8 Uhr rund 63 Stunden. Eine Blockade am Samstag kann deshalb frühestens am Montag gewartet werden. Um sie vorher zu verhindern, müsste die Warnung spätestens am Freitag um 17 Uhr kommen. Wie oft das Modell vor einem Wochenende rechtzeitig warnt, haben wir nicht gesondert ausgewertet. Die Kosten eines Fehlalarms bestehen aus Techniker- und Stillstandszeit, die einer verpassten Blockade aus Stillstand (im Mittel 11,7 Stunden) und verlorenem Filament.

**3. Wie verändert die Strategie die Trainingsdaten?** Wenn der Agent wartet, sehen die Verläufe anders aus als ohne Wartung. Ein Modell, das nur mit Daten ohne Wartung trainiert wurde, passt danach schlechter. Das Nachtraining auf Daten mit Wartung hat den Agenten verbessert. Nach einer Strategieänderung sollte man neu trainieren.

**4. Grenzen der Simulation gegenüber der realen Anlage.** Die Simulation kennt nur die Ursachen, die modelliert wurden. Echte Blockaden haben weitere Ursachen, etwa Filamentfeuchte, Düsenverschleiß oder Umgebungstemperatur. Auch die Schicht- und Technikerlogik ist im Simulator fest vorgegeben. Die Ergebnisse zeigen, wie sich die Regel unter diesen Bedingungen verhält, sie sind keine Garantie für eine Anlage.

**5. Welche Entscheidungen trifft der Agent allein, welche schlägt er nur vor?** Der Agent startet Wartungen selbst, wenn Schicht, Techniker, Drucker, Risiko und Zeitfenster passen. Die Aktion ist klein und betrifft einen Drucker. Ein Abbruch eines laufenden Drucks ist ausgeschlossen. Das Ändern der Schwelle und das Registrieren neuer Modelle entscheidet ein Mensch.

**6. Was muss sich für den echten Betrieb ändern?** Die Entscheidungsregel sollte Kosten je Fehlalarm und je verpasster Blockade berücksichtigen. Die Modellgüte im Betrieb muss überwacht werden, damit Drift früh auffällt. Nach Strategieänderungen ist Nachtraining mit Versionierung nötig. OPC UA braucht Zertifikate und Benutzerrechte, in der Simulation ist es anonym und unverschlüsselt. Die Protokolle müssen dauerhaft gespeichert und von einem Menschen geprüft werden. Dazu gehört, Labels aus dem Betrieb zu sammeln, denn eine Blockade wird erst nach dem Ereignis bekannt. Verantwortlich bleibt ein Mensch, der die Warnungen prüft und Entscheidungen freigibt.

## 9. Ausblick

Drei Punkte würden die Arbeit im Betrieb verbessern: Die Auswahl nach Risiko und Schicht übernimmt bisher der Wartungsagent. Eine eigene koordinierende Komponente, die knappe Techniker zwischen mehreren Agenten verteilt, haben wir nicht gebaut. Außerdem fehlen eine Kostenregel mit kalibrierten Wahrscheinlichkeiten und eine Drift-Überwachung über längere Betriebszeit mit geplantem Nachtraining.

## 10. Anhang: Reproduktion

1. Repository klonen.
2. Regelkreis starten: `docker compose up --build -d sim predictor maintenance`
3. Protokoll sichern: `docker compose cp maintenance:/app/decision_log.csv .\nachweis\decision_log.csv`
4. Auswertung: `docker compose run --rm evaluate`; die Ergebnisse stehen in `data/eval_final.csv`.
5. Training des Modells: Der Training-Schritt ist nicht im `docker-compose.yml` enthalten. Er läuft mit `python train.py data\train_seed101 --out models --register 2880` in einer Umgebung mit den Paketen aus der `requirements.txt`.
