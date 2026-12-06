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
