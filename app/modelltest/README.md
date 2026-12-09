# Modelltest

Prüft, wie gut lokale Sprachmodelle die Arbeit des GMA-Agenten schaffen: Fragment zuordnen, NSC aus der Vorlage anlegen, Widerspruch erkennen (mit Gegenprobe) und ein Diktat in ein Sitzungsprotokoll umsetzen. Grundlage sind der Beispiel-Almanach und die Regeln aus `almanach/AGENTS.md`.

## Starten

Aus dem Repository-Ordner:

```
python3 app/modelltest/start.py
```

Unter Windows `python` statt `python3`. Beim ersten Start richtet das Skript eine eigene Python-Umgebung mit llama-cpp-python ein (Mac: Metal, Nvidia: CUDA, sonst CPU) und lädt die Modelle. Beides liegt in `~/.gma/` und wird bei jedem weiteren Test wiederverwendet; nur neue Modelle werden nachgeladen.

- `--liste` zeigt Modelle und Aufgaben
- `--modelle qwen3-8b,gemma3-12b` testet nur diese Modelle
- `--aufgaben t1,t5` nur diese Aufgaben
- `--neu-einrichten` baut die Python-Umgebung neu auf

Weitere Modelle trägst du in `modelle.json` ein (jedes GGUF-Modell von Hugging Face). Modelle löschen: Ordner `~/.gma/modelle/<id>` entfernen.

## Ergebnisse

Unter `~/.gma/modelltest/ergebnisse/<Datum-Uhrzeit>/`: `ergebnisse.md` (Tabelle und alle Antworten zur Sichtprüfung) und `ergebnisse.json`. Die automatischen Prüfungen zählen nur Feststellbares (richtige Datei, richtige Links, nichts Erfundenes in Pflichtfeldern); ob der Text gut ist, zeigt erst das Lesen der Antworten.

## App-Hilfen

Grundsatz: Was Verständnis braucht, entscheidet das Modell; die App liefert Listen, prüft und erledigt das Mechanische. Keine Regeln im Code, die Sprache oder Bedeutung auslegen.

Mit Hilfen (Standard) bekommt das Modell die Liste aller Einträge des Almanachs (Titel, `alias:`, Pfad) und meldet in seiner Antwort, welche Stelle der Eingabe (`erwaehnt`) und seines eigenen Textes (`verweise`) welchen Eintrag meint; es kann dabei nur Pfade aus der Liste wählen. Die App (`app/kern/namen.py`) ersetzt danach abweichende Schreibweisen durch die des Almanachs, repariert tote relative Links und verlinkt die genannten Stellen. Mit `--ohne-hilfen` läuft der Test wie im ersten Lauf.

## Variante B: der Agent erkundet den Almanach selbst

`python3 app/modelltest/start.py --agent --modelle qwen36-35b-a3b` startet den Agent-Test (`lauf_agent.py`, Aufgaben in `aufgaben_agent.py`).
Das Modell sieht keine Dateien vorab, es ruft selbst Werkzeuge auf (Ordner, Suchen, Lesen) und liefert dann eine Einordnung als Vorschau.

- `--stufe neu` (Standard): Das Modell darf vor jeder Antwort frei nachdenken, bekommt die ganze AGENTS.md und README.md
  und die Almanach-Karte (`app/kern/karte.py`: je Datei Pfad, Überschrift, Kurznamen, Abenteuer, Kurzbeschreibung,
  verlinkte Welt-Einträge; mechanisch aus den Dateien). Hilfen: Eine wiederholte Abfrage wird nicht erneut ausgeführt,
  ein falscher Pfad zeigt den nächsthöheren vorhandenen Ordner. Temperatur 0.6, Kontext 49152.
- `--stufe basis`: Stand vom 2026-12-06 zum Vergleich (Teil der AGENTS.md, festes Antwortformat ohne Denken, Temperatur 0).

**Grundstand (ab Stufe neu, Standard):** Regeln, Anleitung und Almanach-Karte stehen fest vorn. Das Modell liest sie einmal ein,
die App speichert seinen Zustand (`app/kern/grundstand.py`, Datei unter `$GMA_HOME/cache/<modell>/`) und lädt ihn bei jeder
Eingabe in Sekunden. Was sich seit dem Speichern an der Karte geändert hat, hängt die App als kurzen Nachtrag an (mechanisch
durch Vergleich). Neu eingelesen wird auf Wunsch (`auffrischen()`), bei geänderten Regeln/Modell/Einstellungen oder wenn der
Nachtrag größer als 2.000 Tokens wird. Innerhalb einer Eingabe hängt der Fortsetzer (`agent.py`) je Schritt nur das Neue an.
`--ohne-grundstand` schaltet das für Vergleiche ab.

**Schritte robust:** Im Schrittformat stehen Werkzeug und Argument vor der Überlegung. Schneidet die Längengrenze eine zu lange
Überlegung ab, nutzt die App Werkzeug und Argument trotzdem. Ein ungültiger Schritt beendet die Suche nicht, das Modell bekommt
den Hinweis, kürzer zu antworten (nach drei ungültigen Schritten in Folge ist Schluss). Jeder Aufruf erhält einen eigenen
Zufallswert, damit Wiederholungen nach dem Laden des Grundstands nicht identisch ablaufen.
