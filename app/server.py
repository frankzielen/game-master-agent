"""GMA-App: kleiner Server auf dem eigenen Rechner, Oberfläche im Browser (app/web/index.html).

Wird von app/start.py in der eigenen Python-Umgebung gestartet. Nichts geht ins Netz: Der Server hört nur auf
127.0.0.1. Das Modell lädt im Hintergrund; die Oberfläche fragt den Stand regelmäßig ab.

Ablauf je Eingabe: einordnen (Modell) → Vorschau → Übernehmen (mit Sicherung) | Verwerfen (optional mit Kommentar,
dann „Neu versuchen“) | Antwort auf eine Rückfrage (wie Neu versuchen). Websites baut die App nur auf Knopfdruck.
"""
import os, sys, json, time, shutil, hashlib, threading, subprocess, argparse, traceback, webbrowser, mimetypes, urllib.parse
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler

HIER = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HIER)
sys.path.insert(0, HIER)
sys.path.insert(0, os.path.join(HIER, 'modelltest'))
from kern import schreiben as S, sitzung as Z

GMA_HOME = os.path.expanduser(os.environ.get('GMA_HOME', '~/.gma'))
APP_HOME = os.path.join(GMA_HOME, 'app')
EINST = os.path.join(APP_HOME, 'einstellungen.json')
STANDARD_MODELL = 'qwen36-35b-a3b-iq4'
MIN_RAM = 30   # GB; 32-GB-Rechner melden etwas weniger


def _json_lesen(p, standard):
    try:
        return json.load(open(p, encoding='utf-8'))
    except Exception:
        return standard


def _json_schreiben(p, daten):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + '.tmp'
    json.dump(daten, open(tmp, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    os.replace(tmp, p)


class App:
    def __init__(self, args):
        self.args = args
        self.einst = _json_lesen(EINST, {})
        self.phase, self.meldung, self.fehler = 'start', '', None
        self.log = []                 # Meldungen beim Laden und Einordnen (für die Oberfläche)
        self.vorschlag = None         # aktueller Vorschlag (Vorschau)
        self.halt = None              # offener Haltepunkt: dict(art, info, optionen)
        self.halt_antwort = None
        self.halt_event = threading.Event()
        self.fortschritt = None       # laufende Anzeige beim Einordnen
        self.sitzung = None
        self.almanach = None
        self.lock = threading.Lock()
        self.ram = 0
        try:
            from lauf import ram_gb
            self.ram = round(ram_gb())
        except Exception:
            pass

    # ---------- Zustand je Almanach ----------
    def _ablage(self):
        h = hashlib.sha256(os.path.realpath(self.almanach).encode('utf-8')).hexdigest()[:12]
        return os.path.join(APP_HOME, 'almanache', h)

    def _verlauf(self):
        return _json_lesen(os.path.join(self._ablage(), 'verlauf.json'), {'eintraege': [], 'seit_bau': 0})

    def _verlauf_speichern(self, v):
        _json_schreiben(os.path.join(self._ablage(), 'verlauf.json'), v)

    def _melden(self, text):
        with self.lock:
            self.log.append(dict(zeit=time.strftime('%H:%M:%S'), text=text))
            self.log = self.log[-300:]

    # ---------- Start ----------
    def almanach_setzen(self, pfad):
        pfad = os.path.realpath(os.path.expanduser(pfad))
        if not os.path.isfile(os.path.join(pfad, 'AGENTS.md')):
            raise ValueError(f'In {pfad} liegt kein Almanach (AGENTS.md fehlt).')
        self.almanach = pfad
        self.einst['almanach'] = pfad
        _json_schreiben(EINST, self.einst)
        threading.Thread(target=self._starten, daemon=True).start()

    def beispiel_anlegen(self):
        ziel = os.path.join(GMA_HOME, 'beispiel-almanach')
        quelle = os.path.join(REPO, 'beispiel')
        if not os.path.isdir(ziel):
            shutil.copytree(quelle, ziel, ignore=shutil.ignore_patterns('_site'))
        else:
            # Das System des Beispiels (Regeln, Vorlagen, Werkzeuge, Regelsystem) folgt dem Repo, die Inhalte bleiben.
            for d in ('systeme', '_vorlagen', 'werkzeuge'):
                if os.path.isdir(os.path.join(ziel, d)):
                    shutil.rmtree(os.path.join(ziel, d))
                shutil.copytree(os.path.join(quelle, d), os.path.join(ziel, d))
            shutil.copy2(os.path.join(quelle, 'AGENTS.md'), os.path.join(ziel, 'AGENTS.md'))
        self.almanach_setzen(ziel)

    def _starten(self):
        try:
            self.phase, self.fehler = 'laden', None
            modelle = json.load(open(os.path.join(HIER, 'modelltest', 'modelle.json'), encoding='utf-8'))['modelle']
            mid = self.args.modell or self.einst.get('modell') or STANDARD_MODELL
            m = next((x for x in modelle if x['id'] == mid), None)
            if not m:
                raise ValueError(f'Modell {mid} steht nicht in modelle.json')
            if self.args.modellpfad:
                pfad = self.args.modellpfad
            else:
                from lauf import modell_holen
                self.meldung = f'Modell {m["name"]} wird bereitgestellt (beim ersten Mal Download, etwa 18 GB) …'
                self._melden(self.meldung)
                pfad = modell_holen(m)
            self.meldung = f'Modell {m["name"]} wird geladen …'
            self._melden(self.meldung)
            self.sitzung = Z.Sitzung(self.almanach, pfad, os.path.join(GMA_HOME, 'cache', m['id']),
                                     n_ctx=self.args.n_ctx, gpu_schichten=self.args.gpu_schichten, protokoll=self._melden)
            self.modell_name = m['name']
            self.phase = 'grundstand'
            self.meldung = 'Regeln und Almanach-Karte werden eingelesen oder geladen …'
            self.sitzung.laden()
            self.phase, self.meldung = 'bereit', ''
        except Exception as ex:
            self.phase, self.fehler = 'fehler', f'{type(ex).__name__}: {ex}'
            self._melden(traceback.format_exc())

    # ---------- Einordnen ----------
    def einordnen(self, eingabe, basis=None, kommentar=None):
        if self.phase != 'bereit':
            raise RuntimeError('Die App ist gerade nicht bereit.')
        self.phase, self.vorschlag = 'arbeitet', None
        self.meldung = 'Ordne ein …'
        text = Z.wiederholung(basis['eingabe'], basis['ergebnis'], kommentar) if basis else eingabe
        original = basis['eingabe'] if basis else eingabe
        threading.Thread(target=self._einordnen, args=(text, original, kommentar), daemon=True).start()

    def _einordnen(self, text, original, kommentar):
        t0 = time.time()
        schritte = []

        def schritt(z):
            z = z.strip()
            schritte.append(z)
            self._melden(z)
            self.meldung = 'Ordne ein … ' + z[:120]
        def fortschritt(f):
            f['sekunden'] = round(time.time() - t0)
            self.fortschritt = f

        def halt(art, info):
            optionen = {'schritte': ['weiter', 'einordnen', 'abbrechen'], 'kontext': ['einordnen', 'abbrechen'],
                        'schreiben': ['weiter', 'abbrechen'], 'kontext_schreiben': ['abbrechen']}[art]
            self.halt_event.clear()
            self.halt_antwort = None
            self.halt = dict(art=art, info=info, optionen=optionen, sekunden=round(time.time() - t0))
            self.phase = 'halt'
            self._melden(f'Haltepunkt: {art}')
            while not self.halt_event.wait(1):
                if self.phase == 'beenden':
                    break
            e = self.halt_antwort if self.halt_antwort in optionen else 'abbrechen'
            self.halt, self.phase = None, 'arbeitet'
            self._melden(f'Entscheidung: {e}')
            return e

        self.fortschritt = None
        try:
            r = self.sitzung.einordnen(text, schritt, halt=halt, fortschritt=fortschritt)
            v = dict(id=str(int(time.time() * 1000)), eingabe=original, kommentar=kommentar,
                     dauer=round(time.time() - t0), schritte=[f'{s["werkzeug"]}({s["argument"]})' for s in r.get('schritte', [])])
            if r.get('ergebnis'):
                v['ergebnis'] = r['ergebnis']
                v['nacharbeit'] = r.get('nacharbeit', [])
                v['plan'] = S.planen(r['ergebnis'], self.almanach, original)
            else:
                v['fehler'] = r.get('fehler') or 'keine gültige Einordnung'
                v['roh'] = (r.get('roh') or '')[-6000:]
                v['gedacht'] = (r.get('gedacht') or '')[:3000]
            self.vorschlag = v
        except Exception as ex:
            self.vorschlag = dict(id=str(int(time.time() * 1000)), eingabe=original, fehler=f'{type(ex).__name__}: {ex}')
            self._melden(traceback.format_exc())
        try:
            self._vorschau_ablegen(self.vorschlag)
        except Exception:
            self._melden(traceback.format_exc())
        self.phase, self.meldung, self.fortschritt = 'bereit', '', None

    def _vorschau_ablegen(self, v):
        """Jede Vorschau als Datei ablegen (JSON vollständig + lesbares Markdown), damit man sie
        ohne Bildschirmfotos weitergeben kann: <Ablage>/vorschau/<zeit>.json|.md und letzte-vorschau.md."""
        ordner = os.path.join(self._ablage(), 'vorschau')
        os.makedirs(ordner, exist_ok=True)
        name = time.strftime('%Y-%m-%d-%H%M%S')
        _json_schreiben(os.path.join(ordner, name + '.json'), v)
        md = vorschau_markdown(v, self.almanach)
        for n in (name + '.md', 'letzte-vorschau.md'):
            with open(os.path.join(ordner, n), 'w', encoding='utf-8') as f:
                f.write(md)

    def entscheiden(self, e):
        if not self.halt:
            raise RuntimeError('Es wartet gerade keine Entscheidung.')
        self.halt_antwort = e
        self.halt_event.set()

    def uebernehmen(self, vid):
        v = self.vorschlag
        if not v or v.get('id') != vid or not v.get('plan'):
            raise RuntimeError('Kein passender Vorschlag.')
        sid, dateien = S.uebernehmen(v['plan'], self.almanach, os.path.join(self._ablage(), 'sicherung'), v['eingabe'])
        verlauf = self._verlauf()
        verlauf['eintraege'].insert(0, dict(sid=sid, zeit=time.strftime('%Y-%m-%d %H:%M'), eingabe=v['eingabe'],
                                            zusammenfassung=v['ergebnis'].get('zusammenfassung', ''), dateien=dateien))
        verlauf['eintraege'] = verlauf['eintraege'][:200]
        verlauf['seit_bau'] = verlauf.get('seit_bau', 0) + (1 if dateien else 0)
        self._verlauf_speichern(verlauf)
        self.vorschlag = None
        return dateien

    def verwerfen(self, vid, kommentar, neu):
        v = self.vorschlag
        if not v or v.get('id') != vid:
            raise RuntimeError('Kein passender Vorschlag.')
        self.vorschlag = None
        if neu:
            basis = dict(eingabe=v['eingabe'], ergebnis=v.get('ergebnis') or {'fehler': v.get('fehler')})
            self.einordnen(None, basis=basis, kommentar=kommentar or 'Bitte noch einmal sorgfältiger einordnen.')

    def rueckgaengig(self, sid):
        verlauf = self._verlauf()
        e = next((x for x in verlauf['eintraege'] if x['sid'] == sid), None)
        if not e or e.get('rueckgaengig'):
            raise RuntimeError('Diese Übernahme gibt es nicht oder sie ist schon rückgängig gemacht.')
        zurueck, uebersprungen = S.rueckgaengig(sid, self.almanach, os.path.join(self._ablage(), 'sicherung'))
        e['rueckgaengig'] = time.strftime('%Y-%m-%d %H:%M')
        e['uebersprungen'] = uebersprungen
        verlauf['seit_bau'] = verlauf.get('seit_bau', 0) + 1
        self._verlauf_speichern(verlauf)
        return zurueck, uebersprungen

    # ---------- Websites und Grundstand ----------
    def bauen(self):
        if self.phase == 'bauen':
            raise RuntimeError('Der Bau läuft schon.')
        alt, self.phase = self.phase, 'bauen'
        try:
            for skript in ('almanach-html.py', 'almanach-html-spieler.py'):
                p = subprocess.run([sys.executable, os.path.join('werkzeuge', skript)], cwd=self.almanach,
                                   capture_output=True, text=True, encoding='utf-8', errors='replace')
                if p.returncode != 0:
                    raise RuntimeError(f'{skript}: {(p.stderr or p.stdout)[-800:]}')
            verlauf = self._verlauf()
            verlauf['seit_bau'] = 0
            self._verlauf_speichern(verlauf)
        finally:
            self.phase = alt if alt != 'bauen' else 'bereit'

    def neu_einlesen(self, grund='auf Wunsch'):
        if self.phase != 'bereit':
            raise RuntimeError('Die App ist gerade nicht bereit.')
        self.phase, self.meldung = 'grundstand', 'Regeln und Almanach-Karte werden neu eingelesen …'

        def los():
            try:
                self.sitzung.neu_einlesen(grund)
            except Exception:
                self._melden(traceback.format_exc())
            self.phase, self.meldung = 'bereit', ''
        threading.Thread(target=los, daemon=True).start()

    def beenden(self):
        """Beim Beenden: Grundstand neu einlesen, wenn sich der Almanach seit dem Speichern geändert hat."""
        if self.sitzung and self.sitzung.gs and self.phase in ('bereit', 'bauen'):
            try:
                if self.sitzung.nachtrag_offen():
                    print('Lese Regeln und Almanach-Karte für den nächsten Start neu ein …', flush=True)
                    self.sitzung.neu_einlesen('Sitzungsende')
            except Exception:
                traceback.print_exc()

    def status(self):
        v = self._verlauf() if self.almanach else {'eintraege': [], 'seit_bau': 0}
        site = lambda n: os.path.isfile(os.path.join(self.almanach, '_site', n, 'index.html')) if self.almanach else False
        with self.lock:
            log = self.log[-40:]
        return dict(phase=self.phase, meldung=self.meldung, fehler=self.fehler, almanach=self.almanach,
                    modell=getattr(self, 'modell_name', None), ram=self.ram, ram_knapp=bool(self.ram and self.ram < MIN_RAM),
                    vorschlag=self.vorschlag, halt=self.halt, fortschritt=self.fortschritt, verlauf=v['eintraege'][:30], seit_bau=v.get('seit_bau', 0),
                    site_sl=site('sl'), site_spieler=site('spieler'), log=log)


def vorschau_markdown(v, almanach=''):
    z = [f'# Vorschau {time.strftime("%Y-%m-%d %H:%M")}', '', f'Almanach: {almanach}',
         f'Dauer: {v.get("dauer", "?")} s · Schritte: {len(v.get("schritte") or [])}', '']
    if v.get('kommentar'):
        z += ['## Kommentar zum neuen Versuch', '', v['kommentar'], '']
    z += ['## Eingabe', '', v.get('eingabe') or '', '']
    if v.get('schritte'):
        z += ['## Schritte', ''] + [f'{i}. {s}' for i, s in enumerate(v['schritte'], 1)] + ['']
    if v.get('fehler'):
        z += ['## Fehler', '', v['fehler'], '']
        if v.get('gedacht'):
            z += ['## Gedacht (Anfang)', '', '```', v['gedacht'], '```', '']
        if v.get('roh'):
            z += ['## Antwort des Modells (Ende)', '', '```', v['roh'], '```', '']
    erg = v.get('ergebnis') or {}
    for k, v2 in erg.items():
        if k != 'aenderungen' and v2:
            if isinstance(v2, list):
                inhalt = '\n'.join('- ' + (x if isinstance(x, str) else json.dumps(x, ensure_ascii=False)) for x in v2)
            else:
                inhalt = v2 if isinstance(v2, str) else json.dumps(v2, ensure_ascii=False, indent=1)
            z += [f'## {k}', '', inhalt, '']
    for i, e in enumerate(v.get('plan') or [], 1):
        z += [f'## Änderung {i}: {e.get("art")} · {e.get("datei")}' + ('' if e.get('ok') else ' (NICHT ausführbar)'), '']
        if e.get('abschnitt'):
            z.append(f'Abschnitt: {e["abschnitt"]}')
        for h in e.get('hinweise') or []:
            z.append(f'Hinweis: {h}')
        if e.get('begruendung'):
            z.append(f'Begründung: {e["begruendung"]}')
        if e.get('alt'):
            z += ['', 'Bisher' + (' (jedes Vorkommen)' if e.get('alle') else '') + ':', '```', e['alt'], '```']
        z += ['', 'Neu:', '```', e.get('text') or '', '```', '']
    if v.get('nacharbeit'):
        z += ['## Nacharbeit der App', ''] + [f'- {n}' for n in v['nacharbeit']] + ['']
    return '\n'.join(z)


def handler(app, beenden):
    web = os.path.join(HIER, 'web')

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _senden(self, code, daten, typ='application/json; charset=utf-8'):
            body = daten if isinstance(daten, bytes) else json.dumps(daten, ensure_ascii=False).encode('utf-8')
            self.send_response(code)
            self.send_header('Content-Type', typ)
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            self.wfile.write(body)

        def _datei(self, basis, rel):
            p = os.path.realpath(os.path.join(basis, rel))
            if not p.startswith(os.path.realpath(basis) + os.sep) or not os.path.isfile(p):
                return self._senden(404, {'fehler': 'nicht gefunden'})
            typ = mimetypes.guess_type(p)[0] or 'application/octet-stream'
            if typ.startswith('text/') or typ.endswith('javascript'):
                typ += '; charset=utf-8'
            self._senden(200, open(p, 'rb').read(), typ)

        def do_GET(self):
            pfad = urllib.parse.unquote(urllib.parse.urlparse(self.path).path)
            if pfad == '/':
                return self._datei(web, 'index.html')
            if pfad == '/api/status':
                return self._senden(200, app.status())
            if pfad.startswith('/site/') and app.almanach:
                rel = pfad[len('/site/'):]
                if rel.endswith('/'):
                    rel += 'index.html'
                return self._datei(os.path.join(app.almanach, '_site'), rel)
            return self._datei(web, pfad.lstrip('/'))

        def do_POST(self):
            if self.headers.get('Origin') not in (None, f'http://127.0.0.1:{self.server.server_port}',
                                                  f'http://localhost:{self.server.server_port}'):
                return self._senden(403, {'fehler': 'fremde Seite'})
            n = int(self.headers.get('Content-Length') or 0)
            d = json.loads(self.rfile.read(n) or b'{}')
            pfad = urllib.parse.urlparse(self.path).path
            try:
                if pfad == '/api/almanach':
                    app.beispiel_anlegen() if d.get('beispiel') else app.almanach_setzen(d.get('pfad', ''))
                    antwort = {}
                elif pfad == '/api/eingabe':
                    if not (d.get('text') or '').strip():
                        raise ValueError('Bitte etwas eingeben.')
                    app.einordnen(d['text'].strip())
                    antwort = {}
                elif pfad == '/api/uebernehmen':
                    antwort = {'dateien': app.uebernehmen(d.get('id'))}
                elif pfad == '/api/verwerfen':
                    app.verwerfen(d.get('id'), (d.get('kommentar') or '').strip(), bool(d.get('neu')))
                    antwort = {}
                elif pfad == '/api/rueckgaengig':
                    z, u = app.rueckgaengig(d.get('sid'))
                    antwort = {'wiederhergestellt': z, 'uebersprungen': u}
                elif pfad == '/api/bauen':
                    app.bauen()
                    antwort = {}
                elif pfad == '/api/neu_einlesen':
                    app.neu_einlesen()
                    antwort = {}
                elif pfad == '/api/entscheiden':
                    app.entscheiden(d.get('entscheidung'))
                    antwort = {}
                elif pfad == '/api/beenden':
                    threading.Thread(target=beenden, daemon=True).start()
                    antwort = {}
                else:
                    return self._senden(404, {'fehler': 'unbekannt'})
                self._senden(200, dict(ok=True, **antwort))
            except Exception as ex:
                self._senden(400, {'fehler': str(ex)})
    return H


def main():
    ap = argparse.ArgumentParser(description='GMA-App starten')
    ap.add_argument('--almanach', help='Ordner des Almanachs (sonst der zuletzt benutzte oder Auswahl im Browser)')
    ap.add_argument('--modell', help=f'Modell-id aus modelltest/modelle.json (Standard {STANDARD_MODELL})')
    ap.add_argument('--modellpfad', help='Pfad zu einer GGUF-Datei (statt Download)')
    ap.add_argument('--port', type=int, default=8765)
    ap.add_argument('--n-ctx', type=int, default=49152)
    ap.add_argument('--gpu-schichten', type=int, default=-1)
    ap.add_argument('--ohne-browser', action='store_true')
    a = ap.parse_args()
    app = App(a)
    server = ThreadingHTTPServer(('127.0.0.1', a.port), handler(app, lambda: None))
    fertig = threading.Event()

    def beenden():
        app.beenden()
        fertig.set()
        server.shutdown()
    server.RequestHandlerClass = handler(app, beenden)
    almanach = a.almanach or app.einst.get('almanach')
    if almanach and os.path.realpath(os.path.expanduser(almanach)) == os.path.realpath(os.path.join(GMA_HOME, 'beispiel-almanach')):
        app.beispiel_anlegen()
    elif almanach and os.path.isfile(os.path.join(os.path.expanduser(almanach), 'AGENTS.md')):
        app.almanach_setzen(almanach)
    url = f'http://127.0.0.1:{a.port}/'
    print(f'GMA läuft: {url}  (Beenden: Knopf in der App oder Strg+C)', flush=True)
    if not a.ohne_browser:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    if not fertig.is_set():
        app.beenden()
    server.server_close()


if __name__ == '__main__':
    main()
