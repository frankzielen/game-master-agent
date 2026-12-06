"""GMA-Modelltest: lädt die Modelle aus modelle.json, löst die Aufgaben aus aufgaben.py und schreibt die Ergebnisse.
Wird von start.py in der eigenen Python-Umgebung aufgerufen. Modelle liegen in $GMA_HOME/modelle/,
Ergebnisse in $GMA_HOME/modelltest/ergebnisse/<datum-uhrzeit>/."""
import os, sys, json, time, re, gc, argparse, platform, shutil, subprocess, fnmatch, datetime, traceback

HIER = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HIER)
import aufgaben as A
sys.path.insert(0, os.path.dirname(HIER))
from kern import namen as N

IDX = N.index(A.BEISPIEL)

GMA_HOME = os.path.expanduser(os.environ.get('GMA_HOME', '~/.gma'))
MODELLE = os.path.join(GMA_HOME, 'modelle')


def ram_gb():
    try:
        if platform.system() == 'Darwin':
            return int(subprocess.check_output(['sysctl', '-n', 'hw.memsize'])) / 2**30
        if platform.system() == 'Windows':
            import ctypes
            class M(ctypes.Structure):
                _fields_ = [('l', ctypes.c_ulong), ('m', ctypes.c_ulong), ('t', ctypes.c_ulonglong)] + [(f'x{i}', ctypes.c_ulonglong) for i in range(6)]
            m = M(); m.l = ctypes.sizeof(M); ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
            return m.t / 2**30
        return os.sysconf('SC_PAGE_SIZE') * os.sysconf('SC_PHYS_PAGES') / 2**30
    except Exception:
        return 0


def modell_holen(m):
    """Lädt die GGUF-Datei, falls sie noch nicht in $GMA_HOME/modelle liegt. Gibt den Pfad zurück."""
    from huggingface_hub import HfApi, hf_hub_download
    ziel = os.path.join(MODELLE, m['id'])
    vorhanden = sorted(f for f in os.listdir(ziel) if f.endswith('.gguf')) if os.path.isdir(ziel) else []
    if vorhanden:
        return os.path.join(ziel, vorhanden[0])
    api = HfApi()
    for repo in m['quelle']:
        try:
            dateien = api.list_repo_files(repo)
        except Exception as e:
            print(f'  {repo}: nicht erreichbar ({type(e).__name__})', flush=True)
            continue
        treffer = sorted(f for f in dateien if f.lower().endswith('.gguf') and m['datei'].lower() in f.lower()
                         and '/' not in f.strip('/'))
        if not treffer:
            print(f'  {repo}: keine Datei mit {m["datei"]}', flush=True)
            continue
        teile = [f for f in treffer if re.search(r'-0*1-of-\d+\.gguf$', f)]
        if teile:  # aufgeteilte Datei: alle Teile laden
            stamm = teile[0].split('-00001-of-')[0]
            treffer = [f for f in treffer if f.startswith(stamm)]
        else:
            treffer = treffer[:1]
        os.makedirs(ziel, exist_ok=True)
        frei = shutil.disk_usage(ziel).free / 2**30
        print(f'  lade {repo} / {", ".join(treffer)} (frei: {frei:.0f} GB)', flush=True)
        for f in treffer:
            hf_hub_download(repo, f, local_dir=ziel)
        return os.path.join(ziel, sorted(treffer)[0])
    raise RuntimeError('keine Quelle erreichbar')


def antwort_lesen(text):
    text = re.sub(r'<think>.*?</think>', '', text or '', flags=re.S).strip()
    try:
        return json.loads(text), None
    except Exception:
        m = re.search(r'\{.*\}', text, re.S)
        if m:
            try:
                return json.loads(m.group(0)), None
            except Exception as e:
                return {}, f'JSON fehlerhaft: {e}'
        return {}, 'keine JSON-Antwort'


def hinweise(eingabe):
    """App-Hilfe vor dem Modell: Schreibweisen korrigieren und erwähnte Einträge nennen."""
    text, gefunden, korr = N.abgleichen(eingabe, IDX)
    z = []
    if gefunden:
        z.append('- Erwähnte Einträge: ' + '; '.join(
            (f'{e["name"]} = Abenteuer {e["nummer"]} ({posixpath_dir(e["pfad"])})' if e['art'] == 'abenteuer'
             else f'{e["name"]} ({e["pfad"]})') for e in gefunden))
    if korr:
        z.append('- Korrigierte Schreibweisen: ' + ', '.join(f'„{a}“ → „{b}“' for a, b in korr)
                 + '. Verwende nur die Schreibweise aus dem Almanach.')
    z.append('- Links zu Welt-Einträgen prüft und ergänzt die App nach deiner Antwort.')
    return text, 'Hinweise der App (verlässlich, aus dem Almanach):\n' + '\n'.join(z), korr


def posixpath_dir(p):
    return p.rsplit('/', 1)[0] + '/'


def nacharbeiten(daten):
    """App-Hilfe nach dem Modell: Links reparieren und erste Erwähnungen verlinken."""
    log = []
    if isinstance(daten, dict) and isinstance(daten.get('inhalt'), str) and isinstance(daten.get('pfad'), str):
        daten['inhalt'], log = N.verlinken(daten['inhalt'], daten['pfad'].strip('/'), IDX, A.BEISPIEL)
    return log


def aufgabe_loesen(llm, t, n_ctx, hilfen=True):
    eingabe, hinweis, korr = hinweise(t['eingabe']) if hilfen else (t['eingabe'], '', [])
    nachricht = (f'Auftrag: {t["auftrag"]}\n\nVorhandene Dateien des Almanachs:\n\n{A.kontext(t["dateien"])}\n\n'
                 + (hinweis + '\n\n' if hinweis else '')
                 + f'===== Eingabe der Spielleitung =====\n{eingabe}')
    messages = [{'role': 'system', 'content': A.system()}, {'role': 'user', 'content': nachricht}]
    prompt_tokens = len(llm.tokenize((messages[0]['content'] + messages[1]['content']).encode('utf-8')))
    max_tokens = 2500
    if prompt_tokens + max_tokens > n_ctx:
        return dict(fehler=f'Kontext zu klein ({prompt_tokens} + {max_tokens} > {n_ctx})', prompt_tokens=prompt_tokens)
    t0 = time.time()
    r = llm.create_chat_completion(messages=messages, temperature=0.2, max_tokens=max_tokens,
                                   response_format={'type': 'json_object', 'schema': t['schema']})
    dauer = time.time() - t0
    text = r['choices'][0]['message'].get('content') or ''
    erzeugt = r.get('usage', {}).get('completion_tokens', 0)
    daten, fehler = antwort_lesen(text)
    nacharbeit = nacharbeiten(daten) if (hilfen and not fehler) else []
    pruef = []
    if not fehler:
        try:
            pruef = [(n, bool(ok)) for n, ok in t['pruefen'](daten)]
        except Exception as e:
            fehler = f'Prüfung fehlgeschlagen: {e}'
    return dict(antwort=text, daten=daten, fehler=fehler, pruefungen=pruef, korrekturen=korr, nacharbeit=nacharbeit, dauer=round(dauer, 1),
                prompt_tokens=prompt_tokens, erzeugt=erzeugt, tok_s=round(erzeugt / dauer, 1) if dauer else 0)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--liste', action='store_true')
    ap.add_argument('--modelle', default='')
    ap.add_argument('--aufgaben', default='')
    ap.add_argument('--n-ctx', type=int, default=20480)
    ap.add_argument('--ohne-hilfen', action='store_true', help='ohne Namensabgleich und Verlinken durch die App (wie 1. Lauf)')
    ap.add_argument('--nur-laden', action='store_true', help='Modelle nur herunterladen, nicht testen')
    a = ap.parse_args()
    alle = json.load(open(os.path.join(HIER, 'modelle.json'), encoding='utf-8'))['modelle']
    if a.liste:
        for m in alle:
            print(f'{m["id"]:20} {m["name"]:28} ab {m["ram_gb"]} GB  {"Standard" if m["standard"] else "optional"}')
        for t in A.AUFGABEN:
            print(f'{t["id"]:5} {t["titel"]}')
        return
    gewaehlt = [m for m in alle if (m['id'] in a.modelle.split(',') if a.modelle else m['standard'])]
    aufg = [t for t in A.AUFGABEN if (t['id'] in a.aufgaben.split(',') if a.aufgaben else True)]
    ram = ram_gb()
    from llama_cpp import Llama, __version__ as llv
    stamp = datetime.datetime.now().strftime('%Y-%m-%d-%H%M')
    aus = os.path.join(GMA_HOME, 'modelltest', 'ergebnisse', stamp)
    os.makedirs(aus, exist_ok=True)
    info = dict(datum=stamp, system=platform.platform(), maschine=platform.machine(), ram_gb=round(ram),
                llama_cpp_python=llv, n_ctx=a.n_ctx, hilfen=not a.ohne_hilfen)
    print(json.dumps(info, ensure_ascii=False), flush=True)
    ergebnisse = []
    for m in gewaehlt:
        print(f'\n=== {m["name"]} ===', flush=True)
        e = dict(modell=m['id'], name=m['name'], aufgaben={})
        ergebnisse.append(e)
        if ram and ram + 0.5 < m['ram_gb']:
            e['fehler'] = f'übersprungen: braucht {m["ram_gb"]} GB, Rechner hat {ram:.0f} GB'
            print(' ', e['fehler'], flush=True)
            continue
        try:
            pfad = modell_holen(m)
            e['datei'] = os.path.basename(pfad)
            e['groesse_gb'] = round(sum(os.path.getsize(os.path.join(os.path.dirname(pfad), f))
                                        for f in os.listdir(os.path.dirname(pfad)) if f.endswith('.gguf')) / 2**30, 1)
            if a.nur_laden:
                continue
            t0 = time.time()
            llm = Llama(model_path=pfad, n_ctx=a.n_ctx, n_gpu_layers=-1, verbose=False)
            e['ladezeit'] = round(time.time() - t0, 1)
        except Exception as ex:
            e['fehler'] = f'{type(ex).__name__}: {ex}'
            print(' ', e['fehler'], flush=True)
            continue
        for t in aufg:
            print(f'  {t["id"]} {t["titel"]} …', end=' ', flush=True)
            try:
                r = aufgabe_loesen(llm, t, a.n_ctx, hilfen=not a.ohne_hilfen)
            except Exception as ex:
                r = dict(fehler=f'{type(ex).__name__}: {ex}', trace=traceback.format_exc())
            e['aufgaben'][t['id']] = r
            ok = sum(1 for _, x in r.get('pruefungen', []) if x)
            print(f'{ok}/{len(r.get("pruefungen", []))}  {r.get("dauer", "-")} s' + (f'  ({r["fehler"]})' if r.get('fehler') else ''), flush=True)
            json.dump(ergebnisse, open(os.path.join(aus, 'ergebnisse.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        del llm
        gc.collect()
    json.dump(dict(info=info, ergebnisse=ergebnisse), open(os.path.join(aus, 'ergebnisse.json'), 'w', encoding='utf-8'),
              ensure_ascii=False, indent=1)
    bericht(aus, info, ergebnisse, aufg)


def bericht(aus, info, ergebnisse, aufg):
    z = [f'# GMA-Modelltest {info["datum"]}', '',
         f'Rechner: {info["system"]} ({info["maschine"]}), {info["ram_gb"]} GB RAM · llama-cpp-python {info["llama_cpp_python"]} · Kontext {info["n_ctx"]} · App-Hilfen: {"ja" if info.get("hilfen", True) else "nein"}', '',
         '| Modell | Größe | Laden | ' + ' | '.join(t['id'] for t in aufg) + ' | Summe | Zeit gesamt | Tokens/s |',
         '|---|---|---|' + '---|' * len(aufg) + '---|---|---|']
    for e in ergebnisse:
        if e.get('fehler'):
            z.append(f'| {e["name"]} | {e.get("groesse_gb", "")} | – | ' + ' | '.join('–' for _ in aufg) + f' | {e["fehler"]} | | |')
            continue
        zellen, s_ok, gesamt, zeit, tps = [], 0, 0, 0, []
        for t in aufg:
            r = e['aufgaben'].get(t['id'], {})
            p = r.get('pruefungen', [])
            ok = sum(1 for _, x in p if x)
            s_ok += ok
            gesamt += len(p)
            zellen.append(f'{ok}/{len(p)}' if p else 'Fehler')
            zeit += r.get('dauer', 0) or 0
            if r.get('tok_s'):
                tps.append(r['tok_s'])
        tps_txt = f'{sum(tps) / len(tps):.1f}' if tps else '–'
        z.append(f'| {e["name"]} | {e.get("groesse_gb", "")} GB | {e.get("ladezeit", "")} s | ' + ' | '.join(zellen)
                 + f' | **{s_ok}/{gesamt}** | {zeit:.0f} s | {tps_txt} |')
    z += ['', '## Aufgaben', ''] + [f'- **{t["id"]}** {t["titel"]}' for t in aufg] + ['', '## Einzelheiten', '']
    for e in ergebnisse:
        z.append(f'### {e["name"]}')
        for t in aufg:
            r = e['aufgaben'].get(t['id'])
            if not r: continue
            z.append(f'**{t["id"]} · {t["titel"]}** ({r.get("dauer", "-")} s, {r.get("prompt_tokens", "-")} Eingabe-Tokens)')
            if r.get('fehler'): z.append(f'- Fehler: {r["fehler"]}')
            if r.get('korrekturen'): z.append('- App korrigierte vorab: ' + ', '.join(f'{a} → {b}' for a, b in r['korrekturen']))
            z += [f'- App danach: {x}' for x in r.get('nacharbeit', [])]
            z += [f'- {"✓" if ok else "✗"} {n}' for n, ok in r.get('pruefungen', [])]
            z += ['', '```json', json.dumps(r.get('daten') or r.get('antwort', ''), ensure_ascii=False, indent=1), '```', '']
    p = os.path.join(aus, 'ergebnisse.md')
    open(p, 'w', encoding='utf-8').write('\n'.join(z) + '\n')
    print('\n' + '\n'.join(z[:6 + len(ergebnisse)]), flush=True)
    print(f'\nErgebnisse: {p}', flush=True)


if __name__ == '__main__':
    main()
