# GMA-App (in Entwicklung)

GMA als eigenständige App mit eingebautem lokalem Sprachmodell, ohne Claude oder ChatGPT. Die App läuft komplett auf dem
eigenen Rechner. Sie nutzt denselben Almanach (`almanach/`), dasselbe Beispiel (`beispiel/`), dieselbe `AGENTS.md` und
dieselben Werkzeuge wie der Chat-GMA. Grundregel wie dort: Die KI erfindet nichts.

## Starten

```
python3 app/start.py                       # beim ersten Mal: Python-Umgebung einrichten, dann Almanach im Browser wählen
python3 app/start.py --almanach /pfad/zum/almanach
```

Unter Windows `python` statt `python3`. Der Browser öffnet `http://127.0.0.1:8765/`. Beim ersten Start lädt die App das
Modell (etwa 18 GB nach `~/.gma/modelle/`) und liest Regeln und Almanach-Karte ein. Beenden über den Knopf in der App oder
Strg+C im Terminal.

**Voraussetzung:** mindestens 32 GB Arbeitsspeicher. Gut geeignet sind Macs mit Apple-Chip (gemeinsamer Speicher für
Prozessor und Grafik) oder Windows-/Linux-Rechner mit NVIDIA-Grafikkarte; ohne eigene Grafikkarte läuft es, aber langsam.

## Was die App kann (Stufe 1)

- **Links** die Almanach-Website, umschaltbar zwischen Spielleitung und Spielern (gebaut mit `werkzeuge/`).
- **Rechts** die Eingabe: Idee, Ergänzung, Spielabend. Diktieren über das Diktat des Systems.
- **Einordnen:** Das Modell sucht und liest im Almanach und schlägt Änderungen vor. Es schreibt nichts selbst.
- **Vorschau:** welche Datei wie geändert wird, dazu Rückfragen, offene Punkte und bei einem Widerspruch 2 bis 3 Vorschläge.
  Die App setzt Links und korrigiert Schreibweisen nur dort, wo das Modell sie markiert hat.
- **Drei Arten von Änderungen:** neue Datei, ergänzen (Text am Ende eines Abschnitts) und ersetzen. Beim Ersetzen nennt
  das Modell die bisherige Stelle wörtlich und den neuen Wortlaut; die App tauscht sie nur, wenn es sie genau einmal gibt,
  und zeigt in der Vorschau „bisher“ und „neu“. Ist wirklich jedes Vorkommen gemeint (z. B. ein geänderter Name), setzt das
  Modell „alle“; die Vorschau nennt dann die Anzahl. Mehrere Änderungen an einer Datei bauen aufeinander auf.
- **Folgewerte:** Ändert sich ein Wert, von dem andere abhängen (z. B. RK nach Geschicklichkeit), schlägt das Modell jede
  Anpassung als eigene Änderung mit Begründung vor. Die Begründung steht nur in der Vorschau, nie in der Datei.
- **Haltepunkte statt fester Grenzen:** Nach 20 Lese-Schritten hält die App an: weiterlesen (+10), jetzt einordnen oder
  abbrechen. Ist die Antwort nach 20.000 Tokens (Nachdenken und Einordnung) nicht fertig: weiterschreiben (+6.000) oder
  abbrechen; das Modell setzt genau dort fort. Wird der Kontext knapp, bleibt nur Einordnen oder Abbrechen. Während des
  Laufs zeigt die App Schritte, geschriebene Tokens, Kontext und Zeit. Mehr Kontext: Startoption `--n-ctx`.
- **Quelle:** Verweist eine neue oder geänderte Datei auf eine noch fehlende Datei in `_quelle/`, legt die App sie mit der
  Eingabe unverändert an (steht als eigene Änderung in der Vorschau).
- **Vorschau als Datei:** Jede Vorschau liegt zusätzlich unter `~/.gma/app/almanache/<Kennung>/vorschau/`
  (`letzte-vorschau.md` lesbar, dazu je Lauf `.md` und vollständiges `.json`), z. B. zum Weitergeben statt Bildschirmfotos.
- **Übernehmen:** Erst dann schreibt die App. Vorher sichert sie jede betroffene Datei; **Rückgängig** stellt den Stand
  wieder her (nicht bei Dateien, die danach noch einmal geändert wurden).
- **Verwerfen … :** optional mit Kommentar. „Neu versuchen“ startet einen neuen Lauf, in dem das Modell die Eingabe,
  seinen verworfenen Vorschlag und den Kommentar bekommt. Auf Rückfragen antwortet man auf demselben Weg.
- **Websites neu bauen:** unabhängig von den Eingaben, wann man will. Der Knopf zeigt, wie viele Änderungen anstehen.
- **Neu einlesen:** Regeln und Almanach-Karte frisch einlesen (siehe Grundstand). Passiert sonst automatisch.

Gesperrt für die App: Pfade außerhalb des Almanachs, `AGENTS.md`, `CLAUDE.md`, `README.md` und `einstellungen.json`
auf oberster Ebene sowie `_vorlagen/`, `werkzeuge/` und `systeme/`. „Neu“ überschreibt nie eine vorhandene Datei.

Noch nicht enthalten: Installer, Veröffentlichen der Websites, Beiträge der Gruppe, Bilder, Ablage auf einem Server.

## Grundstand

Zu Beginn jeder Eingabe kennt das Modell die Regeln (`AGENTS.md`, `README.md`), die Arbeitsanleitung für seine Werkzeuge
und die **Almanach-Karte**: ein von der App mechanisch gebautes Inhaltsverzeichnis mit einer Zeile je Eintrag (Name, Alias,
Art, Pfad, erster Satz, Auftritte, Verweise). Die Dateien selbst liest das Modell je Eingabe gezielt mit seinem
Lesen-Werkzeug. Das Modell lernt dabei nichts dauerhaft.

Diesen eingelesenen Zustand speichert die App (`~/.gma/cache/<modell>/`) und lädt ihn je Eingabe in Sekunden. Was sich
danach am Almanach ändert, hängt sie als kurzen Nachtrag an. **Neu eingelesen** wird automatisch beim Beenden (wenn sich
etwas geändert hat), wenn sich Regeln oder Modell ändern und wenn der Nachtrag größer als 2.000 Tokens wird, sonst auf
Knopfdruck. Auf dem Mac dauert das etwa 30 Sekunden.

## Aufbau

| Datei | Aufgabe |
|---|---|
| `start.py` | Python-Umgebung einrichten (gemeinsam mit dem Modelltest), Server starten |
| `server.py` | lokaler Server (nur 127.0.0.1), Ablauf Eingabe → Vorschau → Übernehmen/Verwerfen, Websites bauen |
| `web/index.html` | Oberfläche im Browser |
| `kern/sitzung.py` | Modell laden, Regeln zusammenstellen, Einordnen mit Grundstand |
| `kern/agent.py` | Agent-Schleife (Werkzeuge ordner/suchen/lesen/fertig), Nacharbeit (Links, Schreibweisen) |
| `kern/grundstand.py` | Grundstand speichern, laden, Nachtrag, neu einlesen |
| `kern/karte.py` | Almanach-Karte |
| `kern/namen.py` | Einträge und Links |
| `kern/schreiben.py` | Vorschau planen, übernehmen mit Sicherung, rückgängig |
| `modelltest/` | Modelltests, siehe [modelltest/README.md](modelltest/README.md) |

Verlauf und Sicherungen je Almanach liegen in `~/.gma/app/almanache/`, nicht im Almanach.

## Entscheidungen

- **Engine:** llama-cpp-python direkt in der App, keine fremde Plattform (kein Ollama, kein v7). Nur so lässt sich der
  Zustand des Modells speichern und wieder laden (Grundstand).
- **Modell:** Qwen3.6 35B-A3B in der Fassung IQ4_XS (passt auf einem Mac mit 32 GB ganz in den Grafikspeicher).
- **Mindest-Hardware:** 32 GB. 16 GB verworfen (Qualität und Tempo zu schlecht, siehe unten).
- **Programmier-Prinzip:** Keine Logik im Code, die auf Verstehen beruht (keine Regeln für Beugungen, Kurzformen,
  Ähnlichkeit). Verstehen macht das Modell; die App liefert Listen, prüft gegen den Almanach und erledigt Mechanisches.
- **Nichts ohne Bestätigung:** Das Modell schlägt vor, die Spielleitung übernimmt. Fehler des Modells (Erfundenes, falsche
  Datei) fängt die Vorschau ab.

## Testergebnisse (Modelltest Variante B, 5 Aufgaben)

| Datum | Rechner | Modell | Stand | Ergebnis | Ø je Aufgabe |
|---|---|---|---|---|---|
| 2026-12-07 | Mac M2 Pro, 32 GB | Qwen3.6 35B-A3B IQ4_XS | Denkmodus, Karte, Hilfen | 90/105 (86 %) | 6,5 Min. |
| 2026-12-08 | Mac M2 Pro, 32 GB | Qwen3.6 35B-A3B IQ4_XS | + Grundstand | 69/105 (66 %)¹ | 4,5 Min. |
| 2026-12-09 | Mac M2 Pro, 32 GB | Qwen3.6 35B-A3B IQ4_XS | + robuste Schritte | 85/105 (81 %) | 6,2 Min. |
| 2026-12-08/09 | Surface Book 3, 16 GB, GTX 1650 4 GB | Qwen3.5 9B | ohne Grundstand | abgebrochen² | 3–5 Std. |
| 2026-12-09 | Surface Book 3, 16 GB, GTX 1650 4 GB | Qwen3.5 9B | + Grundstand, Links | 24/35 (69 %)³ | 27 Min. |

¹ Zu lange Überlegungen machten Schritte ungültig, und alle Wiederholungen liefen gleich ab; behoben.
² Windows-Update-Neustart in der Nacht. ³ Inhaltlich schlechter als die Zahl: erfundene Handlung, Änderungen in fremden
Dateien, eine Aufgabe ganz ohne Ergebnis. Grundstand auf dem Surface: 21 Min. einmalig, auf dem Mac 31 s.
