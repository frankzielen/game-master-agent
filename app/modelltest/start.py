#!/usr/bin/env python3
"""GMA-Modelltest starten.

Aufruf (aus dem Repository-Ordner):  python3 app/modelltest/start.py [Optionen]

Richtet beim ersten Mal eine eigene Python-Umgebung mit llama-cpp-python ein und
startet dann den Test (lauf.py). Umgebung und Modelle liegen dauerhaft in ~/.gma/
(änderbar mit der Umgebungsvariable GMA_HOME). Ein Folgetest nutzt sie wieder und
lädt nur fehlende Modelle nach.

Optionen werden an lauf.py durchgereicht, z. B.:
  --liste                  Modelle und Aufgaben anzeigen
  --modelle qwen3-8b,...   nur diese Modelle testen
  --aufgaben t1,t3         nur diese Aufgaben
  --neu-einrichten         Python-Umgebung neu aufbauen
  --agent                  Variante B: der Agent erkundet den Almanach selbst (lauf_agent.py)
  --agent --stufe basis    Variante B auf dem Stand vom 2026-12-06 (ohne Denkmodus, Karte, Hilfen)
"""
import os, sys, subprocess, platform, shutil, json, venv

HIER = os.path.dirname(os.path.abspath(__file__))
GMA_HOME = os.path.expanduser(os.environ.get('GMA_HOME', '~/.gma'))
VENV = os.path.join(GMA_HOME, 'venv')
STEMPEL = os.path.join(VENV, 'gma-eingerichtet.json')
WHL = 'https://abetlen.github.io/llama-cpp-python/whl/'


def py():
    return os.path.join(VENV, 'Scripts', 'python.exe') if os.name == 'nt' else os.path.join(VENV, 'bin', 'python')


def pip(*args, env=None):
    cmd = [py(), '-m', 'pip', 'install', '--disable-pip-version-check', *args]
    print('>', ' '.join(cmd), flush=True)
    return subprocess.call(cmd, env=env) == 0


def variante():
    s, m = platform.system(), platform.machine().lower()
    if s == 'Darwin' and m in ('arm64', 'aarch64'):
        return 'metal'
    if shutil.which('nvidia-smi'):
        return 'cuda'
    return 'cpu'


def einrichten():
    if sys.version_info < (3, 9):
        sys.exit('Bitte Python 3.9 oder neuer verwenden.')
    os.makedirs(GMA_HOME, exist_ok=True)
    if not os.path.isfile(py()):
        print(f'Lege Python-Umgebung an: {VENV}', flush=True)
        venv.EnvBuilder(with_pip=True).create(VENV)
    pip('--upgrade', 'pip')
    if not pip('huggingface_hub>=0.23', 'jinja2'):
        sys.exit('Installation von huggingface_hub fehlgeschlagen.')
    v = variante()
    ok = False
    # 1. fertig gebaute Pakete (kein Compiler nötig)
    index = {'metal': WHL + 'metal', 'cuda': WHL + 'cu124', 'cpu': WHL + 'cpu'}[v]
    ok = pip('llama-cpp-python', '--prefer-binary', '--extra-index-url', index)
    # 2. Rückfall: selbst bauen (braucht Compiler, auf dem Mac die Xcode-Kommandozeilenwerkzeuge)
    if not ok:
        env = dict(os.environ)
        if v == 'metal':
            env['CMAKE_ARGS'] = '-DGGML_METAL=on'
        elif v == 'cuda':
            env['CMAKE_ARGS'] = '-DGGML_CUDA=on'
        ok = pip('llama-cpp-python', '--no-binary', 'llama-cpp-python', env=env)
    if not ok:
        sys.exit('llama-cpp-python konnte nicht installiert werden (siehe Meldungen oben).')
    json.dump({'variante': v, 'python': sys.version.split()[0]}, open(STEMPEL, 'w'))
    print(f'Umgebung eingerichtet ({v}).', flush=True)


def main():
    args = sys.argv[1:]
    if '--neu-einrichten' in args:
        args.remove('--neu-einrichten')
        shutil.rmtree(VENV, ignore_errors=True)
    if not os.path.isfile(STEMPEL):
        einrichten()
    else:
        print(f'Python-Umgebung vorhanden: {VENV}', flush=True)
    env = dict(os.environ, GMA_HOME=GMA_HOME, PYTHONUTF8='1')
    skript = 'lauf.py'
    if '--agent' in args:
        args.remove('--agent')
        skript = 'lauf_agent.py'
    sys.exit(subprocess.call([py(), os.path.join(HIER, skript), *args], env=env))


if __name__ == '__main__':
    main()
