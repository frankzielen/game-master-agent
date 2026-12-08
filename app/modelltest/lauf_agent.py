"""GMA-Modelltest, Variante B: Der Agent erkundet den Almanach selbst (app/kern/agent.py).
Aufruf über start.py mit --agent. Ergebnisse in $GMA_HOME/modelltest/ergebnisse/<datum>-agent/."""
import os, sys, json, time, gc, argparse, platform, shutil, tempfile, datetime, traceback

HIER = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HIER)
sys.path.insert(0, os.path.dirname(HIER))
import aufgaben as A               # Regeln aus AGENTS.md, Pfade
import aufgaben_agent as B
from kern import agent as G, namen as N, karte as K, grundstand as GS
from lauf import modell_holen, ram_gb, GMA_HOME


def testalmanach():
    ziel = tempfile.mkdtemp(prefix='gma-test-')
    shutil.copytree(A.BEISPIEL, os.path.join(ziel, 'almanach'), ignore=shutil.ignore_patterns('_site', '*.jpg', '*.png'))
    root = os.path.join(ziel, 'almanach')
    for rel in B.ENTFERNEN:
        shutil.rmtree(os.path.join(root, rel), ignore_errors=True)
    return root


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--modelle', default='qwen3-14b')
    ap.add_argument('--aufgaben', default='')
    ap.add_argument('--stufe', default='neu', choices=['basis', 'neu'],
                    help='basis: Stand vom 2026-12-06; neu: Denkmodus, Almanach-Karte, Hilfen, ganze AGENTS.md')
    ap.add_argument('--wiederholungen', type=int, default=3)
    ap.add_argument('--ohne-grundstand', action='store_true',
                    help='Regeln und Karte bei jeder Aufgabe neu einlesen statt den gespeicherten Stand zu laden')
    ap.add_argument('--gpu-schichten', type=int, default=-1,
                    help='Schichten auf der Grafikkarte (-1 = alle; bei kleiner Grafikkarte z. B. 12, 0 = nur Prozessor)')
    ap.add_argument('--temperatur', type=float, default=None)
    ap.add_argument('--n-ctx', type=int, default=None)
    a, _ = ap.parse_known_args()
    neu = a.stufe == 'neu'
    if a.temperatur is None:
        a.temperatur = 0.6 if neu else 0.0   # Denkmodelle: Herstellerempfehlung 0.6
    if a.n_ctx is None:
        a.n_ctx = 49152 if neu else 24576
    alle = json.load(open(os.path.join(HIER, 'modelle.json'), encoding='utf-8'))['modelle']
    gewaehlt = [m for m in alle if m['id'] in a.modelle.split(',')]
    aufg = [t for t in B.AUFGABEN if (t['id'] in a.aufgaben.split(',') if a.aufgaben else True)]
    from llama_cpp import Llama, __version__ as llv
    root = testalmanach()
    idx = N.index(root)
    if neu:
        agents = open(os.path.join(root, 'AGENTS.md'), encoding='utf-8').read()
        readme = open(os.path.join(root, 'README.md'), encoding='utf-8').read()
        system = ('Du bist der Assistent der Spielleitung für einen Rollenspiel-Almanach. Halte dich genau an diese Arbeitsanweisung (AGENTS.md):\n\n'
                  + agents + '\n\n===== README.md des Almanachs =====\n' + readme
                  + '\n\nIn dieser App schreibst du keine Dateien und führst keine Skripte aus: Speichern, Links prüfen und '
                  'Websites bauen übernimmt die App. Antworte auf Deutsch.')
        karte = K.bauen(root)
    else:
        system = ('Du bist der Assistent der Spielleitung für einen Rollenspiel-Almanach. Halte dich genau an diese Regeln:\n\n'
                  + A.regeln() + '\n\nDas Regelsystem dieses Almanachs ist D&D 5e. Antworte ausschließlich mit dem verlangten JSON, auf Deutsch.')
        karte = None
    stamp = datetime.datetime.now().strftime('%Y-%m-%d-%H%M') + '-agent-' + a.stufe
    aus = os.path.join(GMA_HOME, 'modelltest', 'ergebnisse', stamp)
    os.makedirs(aus, exist_ok=True)
    info = dict(datum=stamp, system=platform.platform(), ram_gb=round(ram_gb()), llama_cpp_python=llv,
                n_ctx=a.n_ctx, temperatur=a.temperatur, wiederholungen=a.wiederholungen, stufe=a.stufe, gpu_schichten=a.gpu_schichten,
                karte_zeichen=len(karte or ''), grundstand=bool(neu and not a.ohne_grundstand))
    print(json.dumps(info, ensure_ascii=False), flush=True)
    ergebnisse = []
    for m in gewaehlt:
        print(f'\n=== {m["name"]} ===', flush=True)
        e = dict(modell=m['id'], name=m['name'], laeufe={})
        ergebnisse.append(e)
        try:
            llm = Llama(model_path=modell_holen(m), n_ctx=a.n_ctx, n_gpu_layers=a.gpu_schichten, verbose=False)
        except Exception as ex:
            e['fehler'] = f'{type(ex).__name__}: {ex}'
            print(' ', e['fehler'], flush=True)
            continue
        gs = None
        if neu and not a.ohne_grundstand:
            gs = GS.Grundstand(llm, system + '\n\n' + G.ANLEITUNG, K, root,
                               ordner=os.path.join(GMA_HOME, 'cache', m['id']), protokoll=lambda x: print(x, flush=True))
            t0 = time.time()
            gs.vorbereiten()
            e['grundstand'] = dict(dauer=round(time.time() - t0, 1), tokens=len(gs.zustand[1]),
                                   mb=round(getattr(gs.zustand[2], 'llama_state_size', 0) / 1e6))
        for t in aufg:
            e['laeufe'][t['id']] = []
            for w in range(a.wiederholungen):
                print(f'  {t["id"]} Lauf {w + 1}: {t["titel"]}', flush=True)
                t0 = time.time()
                try:
                    r = G.einordnen(llm, root, system, t['eingabe'], a.n_ctx, temperatur=a.temperatur,
                                    protokoll=lambda x: print(x, flush=True), denken=neu, karte=karte, hilfen=neu, grundstand=gs)
                    if r.get('ergebnis'):
                        r['ergebnis'], r['nacharbeit'] = G.nacharbeiten(r['ergebnis'], root, idx)
                        r['pruefungen'] = [(n, bool(ok)) for n, ok in t['pruefen'](r['ergebnis'], r['schritte'])]
                except Exception as ex:
                    r = dict(fehler=f'{type(ex).__name__}: {ex}', trace=traceback.format_exc())
                r['dauer'] = round(time.time() - t0, 1)
                p = r.get('pruefungen', [])
                print(f'    → {sum(ok for _, ok in p)}/{len(p)} in {r["dauer"]} s' + (f' ({r["fehler"]})' if r.get('fehler') else ''), flush=True)
                e['laeufe'][t['id']].append(r)
                json.dump(dict(info=info, ergebnisse=ergebnisse), open(os.path.join(aus, 'ergebnisse.json'), 'w', encoding='utf-8'),
                          ensure_ascii=False, indent=1)
        del llm
        gc.collect()
    bericht(aus, info, ergebnisse, aufg)
    shutil.rmtree(os.path.dirname(root), ignore_errors=True)


def bericht(aus, info, ergebnisse, aufg):
    w = info['wiederholungen']
    stufe = {'basis': 'Stufe basis (Stand 2026-12-06)',
             'neu': f'Stufe neu (Denkmodus, Almanach-Karte {info.get("karte_zeichen", 0)} Zeichen, Hilfen, ganze AGENTS.md)'}
    z = [f'# GMA-Modelltest Variante B (Agent) {info["datum"]}', '', stufe.get(info.get('stufe'), ''), '',
         f'Rechner: {info["system"]}, {info["ram_gb"]} GB RAM · llama-cpp-python {info["llama_cpp_python"]} · Kontext {info["n_ctx"]} · '
         f'Temperatur {info["temperatur"]} · {w} Wiederholungen je Aufgabe', '',
         'Je Aufgabe: bestandene Prüfungen pro Lauf, Ø Dauer.', '',
         '| Modell | ' + ' | '.join(t['id'] for t in aufg) + ' | Summe | Ø Dauer je Aufgabe |',
         '|---|' + '---|' * len(aufg) + '---|---|']
    for e in ergebnisse:
        if e.get('fehler'):
            z.append(f'| {e["name"]} | ' + ' | '.join('–' for _ in aufg) + f' | {e["fehler"]} | |')
            continue
        zellen, ok_s, alle_s, dauer = [], 0, 0, []
        for t in aufg:
            teile = []
            for r in e['laeufe'].get(t['id'], []):
                p = r.get('pruefungen', [])
                ok = sum(1 for _, x in p if x)
                n = len(p) or len(t['pruefen']({}, []))
                ok_s += ok; alle_s += n
                teile.append(f'{ok}/{n}')
                dauer.append(r.get('dauer', 0))
            zellen.append(' · '.join(teile))
        dd = f'{sum(dauer) / len(dauer):.0f} s' if dauer else '–'
        z.append(f'| {e["name"]} | ' + ' | '.join(zellen) + f' | **{ok_s}/{alle_s}** ({100 * ok_s / max(alle_s, 1):.0f} %) | {dd} |')
    for e in ergebnisse:
        if e.get('grundstand'):
            g = e['grundstand']
            z.append(f'Grundstand {e["name"]}: {g["tokens"]} Tokens einmal eingelesen bzw. geladen in {g["dauer"]} s, Zustand {g["mb"]} MB.')
    z += ['', '## Aufgaben', ''] + [f'- **{t["id"]}** {t["titel"]}: „{t["eingabe"]}“' for t in aufg]
    z += ['', '## Häufig verfehlte Prüfungen', '']
    for e in ergebnisse:
        zaehler = {}
        for t in aufg:
            for r in e['laeufe'].get(t['id'], []):
                for n, ok in r.get('pruefungen', []):
                    if not ok:
                        zaehler[f'{t["id"]} {n}'] = zaehler.get(f'{t["id"]} {n}', 0) + 1
        z.append(f'**{e["name"]}:** ' + ('; '.join(f'{k} ({v}/{w})' for k, v in sorted(zaehler.items())) or 'keine'))
    z += ['', '## Einzelheiten (erster Lauf je Aufgabe vollständig, weitere nur Prüfungen)', '']
    for e in ergebnisse:
        z.append(f'### {e["name"]}')
        for t in aufg:
            for i, r in enumerate(e['laeufe'].get(t['id'], []), 1):
                z.append(f'**{t["id"]} Lauf {i}** ({r.get("dauer")} s, {len(r.get("schritte", []))} Schritte, Kontext {r.get("kontext", "-")} Tokens, wiederverwendet bisher {r.get("wiederverwendet", "-")})')
                if r.get('fehler'):
                    z.append(f'- Fehler: {r["fehler"]}')
                z += [f'- {"✓" if ok else "✗"} {n}' for n, ok in r.get('pruefungen', [])]
                if i == 1:
                    z.append('- Schritte: ' + ' → '.join(f'{s["werkzeug"]}({s["argument"]})' for s in r.get('schritte', [])))
                    if r.get('gedacht'):
                        z += ['', '<details><summary>Gedanken vor der Einordnung (gekürzt)</summary>', '', r['gedacht'][:2000], '', '</details>', '']
                    z += [f'- App: {x}' for x in r.get('nacharbeit', [])]
                    z += ['', '```json', json.dumps(r.get('ergebnis') or r.get('roh', ''), ensure_ascii=False, indent=1), '```']
                z.append('')
    p = os.path.join(aus, 'ergebnisse.md')
    open(p, 'w', encoding='utf-8').write('\n'.join(z) + '\n')
    print('\n' + '\n'.join(z[:10 + len(ergebnisse)]), flush=True)
    print(f'\nErgebnisse: {p}', flush=True)


if __name__ == '__main__':
    main()
