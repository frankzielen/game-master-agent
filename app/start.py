#!/usr/bin/env python3
"""GMA-App starten.

Aufruf (aus dem Repository-Ordner):  python3 app/start.py [--almanach PFAD] [weitere Optionen]

Richtet beim ersten Mal die eigene Python-Umgebung mit llama-cpp-python ein (dieselbe wie der Modelltest,
in ~/.gma/venv) und startet dann den Server (app/server.py). Der Browser öffnet sich von selbst.
Optionen (werden an server.py durchgereicht):
  --almanach PFAD          Ordner des Almanachs (sonst der zuletzt benutzte oder Auswahl im Browser)
  --modell ID              Modell aus app/modelltest/modelle.json (Standard qwen36-35b-a3b-iq4)
  --port 8765              Port auf 127.0.0.1
  --gpu-schichten N        Schichten auf der Grafikkarte (-1 = alle)
  --neu-einrichten         Python-Umgebung neu aufbauen
"""
import os, sys, shutil, subprocess

HIER = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HIER, 'modelltest'))
import start as T   # Einrichtung der Python-Umgebung (gemeinsam mit dem Modelltest)


def main():
    args = sys.argv[1:]
    if '--neu-einrichten' in args:
        args.remove('--neu-einrichten')
        shutil.rmtree(T.VENV, ignore_errors=True)
    if not os.path.isfile(T.STEMPEL):
        T.einrichten()
    env = dict(os.environ, GMA_HOME=T.GMA_HOME, PYTHONUTF8='1')
    proc = subprocess.Popen([T.py(), os.path.join(HIER, 'server.py'), *args], env=env)
    while True:
        try:
            sys.exit(proc.wait())
        except KeyboardInterrupt:
            # Strg+C erreicht auch den Server; er liest bei Bedarf noch den Grundstand neu ein. Darauf warten.
            print('Beende GMA …', flush=True)


if __name__ == '__main__':
    main()
