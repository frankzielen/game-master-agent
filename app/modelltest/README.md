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

Seit dem zweiten Lauf übernimmt der Test, was später die App im Code erledigt (`app/kern/namen.py`): Vor dem Modell werden Schreibweisen gegen die Einträge des Almanachs (Titel, `alias:`, eindeutige Vornamen) abgeglichen und korrigiert, und das Modell erfährt, welche Einträge und Abenteuer erwähnt sind. Danach repariert die App falsche relative Links und verlinkt die erste Erwähnung jedes Eintrags. Mit `--ohne-hilfen` läuft der Test wie im ersten Lauf ohne diese Hilfen.
