"""Agent-Schleife der GMA-App: Das Modell erkundet den Almanach selbst mit Werkzeugen und ordnet dann ein.

Ablauf je Eingabe:
1. Das Modell bekommt die Regeln (AGENTS.md), die Eingabe und die Werkzeuge.
2. Schritt für Schritt wählt es ein Werkzeug: ordner (Inhalt eines Ordners), suchen (Volltextsuche),
   lesen (eine Datei) oder fertig. Die App führt das Werkzeug aus und gibt das Ergebnis zurück.
3. Bei „fertig“ schreibt das Modell seine Einordnung: welche Dateien neu angelegt oder geändert werden,
   mit welchem Text, dazu Rückfragen und offene Punkte. Es schreibt NICHT selbst; die App zeigt das als Vorschau.
4. Die App prüft und erledigt Mechanisches: Pfade gültig, Links aus den vom Modell genannten Verweisen
   setzen und reparieren, Schreibweisen nur dort ersetzen, wo das Modell eine Stelle als falsch markiert hat.

Grundsatz: Verstehen und Entscheiden macht das Modell, die Werkzeuge sind rein mechanisch.
"""
import os, re, json, posixpath, datetime
from . import namen as N

MAX_LESEN = 7000      # Zeichen je gelesener Datei
MAX_TREFFER = 25      # Zeilen je Suche

SCHRITT_SCHEMA = {'type': 'object', 'properties': {
    'ueberlegung': {'type': 'string', 'description': 'kurz: was du als Nächstes wissen musst und warum'},
    'werkzeug': {'type': 'string', 'enum': ['ordner', 'suchen', 'lesen', 'fertig']},
    'argument': {'type': 'string', 'description': 'ordner/lesen: Pfad relativ zum Almanach; suchen: Suchbegriff; fertig: leer'}},
    'required': ['ueberlegung', 'werkzeug', 'argument']}

VERWEIS = {'type': 'object', 'properties': {
    'textstelle': {'type': 'string', 'description': 'Stelle in deinem Text, Buchstabe für Buchstabe'},
    'eintrag': {'type': 'string', 'description': 'Pfad der Datei des gemeinten Eintrags'}},
    'required': ['textstelle', 'eintrag']}

ERGEBNIS_SCHEMA = {'type': 'object', 'properties': {
    'zusammenfassung': {'type': 'string', 'description': 'ein, zwei Sätze für die Spielleitung'},
    'korrekturen': {'type': 'array', 'description': 'nur falsch geschriebene oder falsch erkannte Namen aus der Eingabe',
                    'items': {'type': 'object', 'properties': {
                        'falsch': {'type': 'string'}, 'eintrag': {'type': 'string', 'description': 'Pfad des gemeinten Eintrags'}},
                        'required': ['falsch', 'eintrag']}},
    'widerspruch': {'type': 'boolean'},
    'aenderungen': {'type': 'array', 'items': {'type': 'object', 'properties': {
        'datei': {'type': 'string', 'description': 'Pfad relativ zum Almanach'},
        'art': {'type': 'string', 'enum': ['neu', 'ergaenzen']},
        'abschnitt': {'type': 'string', 'description': 'bei ergaenzen: Überschrift, unter der der Text angehängt wird'},
        'text': {'type': 'string', 'description': 'neu: vollständiger Inhalt; ergaenzen: nur der neue Text'},
        'verweise': {'type': 'array', 'items': VERWEIS}},
        'required': ['datei', 'art', 'abschnitt', 'text', 'verweise']}},
    'rueckfragen': {'type': 'array', 'items': {'type': 'string'}, 'description': 'je Eintrag eine Frage; leer, wenn alles klar ist'},
    'vorschlaege': {'type': 'array', 'items': {'type': 'string'}, 'maxItems': 3,
                    'description': 'nur bei Widerspruch: 2 bis 3 Lösungsvorschläge, jeder als eigener Eintrag'},
    'offene_punkte': {'type': 'array', 'items': {'type': 'string'}}},
    'required': ['zusammenfassung', 'korrekturen', 'widerspruch', 'aenderungen', 'rueckfragen', 'vorschlaege', 'offene_punkte']}

ANLEITUNG = '''Du arbeitest wie ein Agent: Du siehst den Almanach nicht, sondern erkundest ihn mit Werkzeugen, bis du genug weißt.
Werkzeuge (je Schritt genau eins):
- ordner: zeigt Unterordner und Dateien eines Ordners (Argument: Pfad, leer für die oberste Ebene)
- suchen: Volltextsuche in allen Markdown-Dateien, zeigt Datei und Zeile (Argument: Suchbegriff, ein Wort oder Wortteil wirkt am besten; Groß-/Kleinschreibung egal)
- lesen: zeigt eine Datei (Argument: Pfad relativ zum Almanach)
- fertig: du weißt genug und schreibst deine Einordnung
Vorgehen: Finde zuerst heraus, welche Einträge, Abenteuer und Dateien die Eingabe betrifft. Suche dabei auch nach Teilen von Namen, denn die Eingabe kann falsch erkannte Namen enthalten. Lies die betroffenen Dateien und die passende Vorlage aus _vorlagen/, bevor du etwas anlegst oder änderst. Erfinde nichts.
Zur Einordnung: Du schreibst nichts selbst, sondern beschreibst die Änderungen; die App zeigt sie der Spielleitung zur Bestätigung.
- Namen schreibst du wie in den Dateien, in natürlichem Deutsch (gebeugt oder als Kurzform, wo es passt). Steht ein Name in der Eingabe falsch, trage ihn unter „korrekturen“ ein.
- Links setzt die App: Trage je Änderung unter „verweise“ jede Stelle deines Textes ein, die einen Eintrag meint, mit dem Pfad seiner Datei. Schreibe selbst keine Links, außer sie stehen so in der Vorlage.
- Datum und Stand einer Zeile in ideen-eingang.md setzt die App; schreibe dort nur die Spalten Idee und Prüfung, getrennt durch „ | “.'''


class Almanach:
    """Rein mechanischer Zugriff auf den Almanach-Ordner (nur lesen)."""

    def __init__(self, root):
        self.root = os.path.abspath(root)

    def _pfad(self, rel):
        rel = (rel or '').strip().strip('/').replace('\\', '/')
        p = os.path.abspath(os.path.join(self.root, rel))
        if not (p == self.root or p.startswith(self.root + os.sep)):
            raise ValueError('Pfad liegt außerhalb des Almanachs')
        return p, rel

    def ordner(self, rel):
        p, rel = self._pfad(rel)
        if not os.path.isdir(p):
            return f'Kein Ordner: {rel or "/"}'
        z = []
        for n in sorted(os.listdir(p)):
            if n.startswith('.') or n in ('_site', 'werkzeuge', 'bilder', 'audio', 'karten'):
                continue
            q = os.path.join(p, n)
            if os.path.isdir(q):
                z.append(n + '/')
            elif n.endswith('.md') and n not in ('AGENTS.md', 'CLAUDE.md'):
                z.append(n)
        return f'Inhalt von {rel or "/"}:\n' + '\n'.join(z)

    def suchen(self, begriff):
        b = (begriff or '').strip().lower()
        if len(b) < 2:
            return 'Suchbegriff zu kurz'
        treffer, dateien = [], set()
        for dp, dn, fn in os.walk(self.root):
            dn[:] = sorted(d for d in dn if not d.startswith('.') and d not in ('_site', 'werkzeuge'))
            for f in sorted(fn):
                if not f.endswith('.md') or f in ('AGENTS.md', 'CLAUDE.md'):
                    continue
                rel = os.path.relpath(os.path.join(dp, f), self.root).replace(os.sep, '/')
                if b in rel.lower():
                    dateien.add(rel)
                for i, zeile in enumerate(open(os.path.join(dp, f), encoding='utf-8'), 1):
                    if b in zeile.lower():
                        treffer.append(f'{rel}:{i}: {zeile.strip()[:200]}')
        kopf = f'Dateinamen mit „{begriff}“: ' + (', '.join(sorted(dateien)) if dateien else 'keine') + '\n'
        if not treffer:
            return kopf + 'Keine Textstellen gefunden.'
        mehr = f'\n… und {len(treffer) - MAX_TREFFER} weitere Treffer' if len(treffer) > MAX_TREFFER else ''
        return kopf + f'{len(treffer)} Textstellen:\n' + '\n'.join(treffer[:MAX_TREFFER]) + mehr

    def lesen(self, rel):
        p, rel = self._pfad(rel)
        if os.path.isdir(p):
            kandidat = os.path.join(p, os.path.basename(p) + '.md')
            if os.path.isfile(kandidat):
                p, rel = kandidat, rel + '/' + os.path.basename(p) + '.md'
            else:
                return self.ordner(rel)
        if not os.path.isfile(p):
            return f'Datei nicht gefunden: {rel}'
        txt = open(p, encoding='utf-8').read()
        if len(txt) > MAX_LESEN:
            txt = txt[:MAX_LESEN] + f'\n… (gekürzt, {len(txt)} Zeichen insgesamt)'
        return f'===== {rel} =====\n{txt}'

    def ausfuehren(self, werkzeug, argument):
        try:
            return {'ordner': self.ordner, 'suchen': self.suchen, 'lesen': self.lesen}[werkzeug](argument)
        except Exception as e:
            return f'Fehler: {e}'


def _json(text):
    text = re.sub(r'<think>.*?</think>', '', text or '', flags=re.S).strip()
    try:
        return json.loads(text)
    except Exception:
        m = re.search(r'\{.*\}', text, re.S)
        return json.loads(m.group(0)) if m else None


def einordnen(llm, almanach, system, eingabe, n_ctx, max_schritte=14, temperatur=0.0, protokoll=None):
    """Führt die Agent-Schleife aus. Gibt dict mit ergebnis, schritte, tokens zurück."""
    alm = Almanach(almanach)
    nachrichten = [{'role': 'system', 'content': system + '\n\n' + ANLEITUNG},
                   {'role': 'user', 'content': f'Eingabe der Spielleitung:\n{eingabe}\n\n{alm.ordner("")}'}]
    schritte, erzeugt = [], 0

    def tokens():
        return sum(len(llm.tokenize(m['content'].encode('utf-8'))) for m in nachrichten) + 8 * len(nachrichten)

    for _ in range(max_schritte):
        if tokens() + 400 > n_ctx:
            break
        r = llm.create_chat_completion(messages=nachrichten, temperature=temperatur, max_tokens=300,
                                       response_format={'type': 'json_object', 'schema': SCHRITT_SCHEMA})
        erzeugt += r.get('usage', {}).get('completion_tokens', 0)
        roh = r['choices'][0]['message'].get('content') or ''
        s = _json(roh) or {}
        w, arg = s.get('werkzeug'), s.get('argument', '')
        schritte.append({'werkzeug': w, 'argument': arg, 'ueberlegung': s.get('ueberlegung', '')})
        if protokoll:
            protokoll(f'      {w}({arg})')
        nachrichten.append({'role': 'assistant', 'content': json.dumps(s, ensure_ascii=False)})
        if w == 'fertig' or w not in ('ordner', 'suchen', 'lesen'):
            break
        nachrichten.append({'role': 'user', 'content': 'Ergebnis:\n' + alm.ausfuehren(w, arg)})
    else:
        schritte.append({'werkzeug': 'abbruch', 'argument': 'zu viele Schritte', 'ueberlegung': ''})

    nachrichten.append({'role': 'user', 'content': 'Schreibe jetzt deine Einordnung als JSON.'})
    rest = n_ctx - tokens() - 50
    if rest < 800:
        return dict(ergebnis=None, schritte=schritte, erzeugt=erzeugt, fehler=f'Kontext voll ({tokens()} Tokens)')
    r = llm.create_chat_completion(messages=nachrichten, temperature=temperatur, max_tokens=min(3000, rest),
                                   response_format={'type': 'json_object', 'schema': ERGEBNIS_SCHEMA})
    erzeugt += r.get('usage', {}).get('completion_tokens', 0)
    ergebnis = _json(r['choices'][0]['message'].get('content') or '')
    if ergebnis is None:
        return dict(ergebnis=None, schritte=schritte, erzeugt=erzeugt, fehler='keine gültige Einordnung',
                    roh=r['choices'][0]['message'].get('content'))
    return dict(ergebnis=ergebnis, schritte=schritte, erzeugt=erzeugt, kontext=tokens())


def _pufferzeilen(text, datum=None):
    """Zeilen „Idee | Prüfung“ werden zur Tabellenzeile mit Datum und Stand „offen“ (rein mechanisch)."""
    datum = datum or datetime.date.today().isoformat()
    aus = []
    for z in text.splitlines():
        z = z.strip()
        if not z:
            continue
        if z.startswith('|'):
            aus.append(z)
            continue
        teile = [x.strip() for x in z.split(' | ')]
        idee, pruefung = (teile + [''])[:2]
        aus.append(f'| {datum} | {idee} | {pruefung} | offen |')
    return '\n'.join(aus)


def nacharbeiten(ergebnis, almanach, idx=None):
    """App-Seite nach dem Modell: prüfen, Schreibweisen (nur markierte) ersetzen, Links setzen.
    Gibt (ergebnis, log) zurück. Schreibt nichts auf die Platte."""
    idx = idx or N.index(almanach)
    pfade = {e['pfad']: e for e in idx}
    log = []
    ersatz = []
    for k in ergebnis.get('korrekturen') or []:
        e = pfade.get((k.get('eintrag') or '').strip('/'))
        if e and k.get('falsch') and e['art'] != 'abenteuer':
            ersatz.append((k['falsch'], e['name']))
        elif k.get('falsch'):
            log.append(f'Korrektur verworfen (Eintrag unbekannt): {k.get("falsch")} → {k.get("eintrag")}')
    for a in ergebnis.get('aenderungen') or []:
        d = (a.get('datei') or '').strip('/')
        a['datei'] = d
        vorhanden = os.path.isfile(os.path.join(almanach, d))
        if a.get('art') == 'ergaenzen' and not vorhanden:
            log.append(f'Warnung: {d} soll ergänzt werden, existiert aber nicht')
        if a.get('art') == 'neu' and vorhanden:
            log.append(f'Warnung: {d} soll neu angelegt werden, existiert aber schon')
        t = a.get('text') or ''
        if d.endswith('ideen-eingang.md') and a.get('art') == 'ergaenzen':
            t = _pufferzeilen(t)
        for alt, neu in ersatz:
            if alt in t:
                t = t.replace(alt, neu)
                log.append(f'Schreibweise in {d}: {alt} → {neu}')
        gueltig = []
        for v in a.get('verweise') or []:
            ziel = (v.get('eintrag') or '').strip('/')
            if ziel in pfade:
                gueltig.append({'textstelle': v.get('textstelle', ''), 'eintrag': ziel})
            else:
                log.append(f'Verweis verworfen (Eintrag unbekannt): {v.get("textstelle")} → {ziel}')
        t, l2 = N.verlinken(t, d, idx, gueltig, almanach)
        a['text'] = t
        log += [f'{d}: {x}' for x in l2]
    return ergebnis, log
