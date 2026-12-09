"""Einträge des Almanachs, Zuordnungen und Links.

Grundsatz: Was Verständnis braucht, entscheidet das Sprachmodell (welche Textstelle welchen Eintrag meint,
auch bei Kurzformen, Beugungen oder falsch erkannten Namen). Die App liefert nur die Liste der Einträge,
prüft die Antwort des Modells und erledigt das Mechanische (Schreibweise ersetzen, Links setzen und reparieren).

- index(root): alle Welt-Einträge (Titel, alias:) und Abenteuer mit ihren Pfaden, gelesen aus dem Almanach.
- eintragsliste(idx): die Liste als Text für das Modell.
- schema_erweitern(schema, idx): ergänzt das Antwortschema um „erwaehnt“ (Eingabe) und „verweise“ (eigener Text);
  das Modell kann dort nur Pfade aus der Liste wählen.
- schreibweise_angleichen(daten, erwaehnt, idx): ersetzt Textstellen, die das Modell einem Eintrag zugeordnet hat,
  durch die Schreibweise des Almanachs, wenn sie davon abweichen (z. B. falsch erkannte Namen).
- verlinken(md, datei, idx, verweise): repariert tote relative Links und verlinkt je Eintrag die erste Textstelle,
  die das Modell genannt hat.
"""
import os, re, posixpath


def _frontmatter(txt):
    m = re.match(r'---\n(.*?)\n---\n', txt, re.S)
    return m.group(1) if m else ''


def index(root):
    eintraege = []
    for dp, _, fn in os.walk(os.path.join(root, 'welt')):
        ordner = os.path.basename(dp)
        if ordner + '.md' not in fn:
            continue
        rel = os.path.relpath(os.path.join(dp, ordner + '.md'), root).replace(os.sep, '/')
        txt = open(os.path.join(dp, ordner + '.md'), encoding='utf-8').read()
        m = re.search(r'^#\s+(.+)$', txt, re.M)
        if not m:
            continue
        a = re.search(r'^alias:\s*\[(.*?)\]', _frontmatter(txt), re.M)
        alias = [x.strip().strip('"\'') for x in a.group(1).split(',') if x.strip()] if a else []
        eintraege.append(dict(name=m.group(1).strip(), alias=alias, pfad=rel, art=rel.split('/')[1]))
    abt = os.path.join(root, 'abenteuer')
    if os.path.isdir(abt):
        for d in sorted(os.listdir(abt)):
            p = os.path.join(abt, d, 'README.md')
            mm = re.match(r'(\d+)-', d)
            if mm and os.path.isfile(p):
                t = re.search(r'^#\s+(.+)$', open(p, encoding='utf-8').read(), re.M)
                if t:
                    eintraege.append(dict(name=t.group(1).strip(), alias=[], pfad=f'abenteuer/{d}/README.md',
                                          art='abenteuer', nummer=mm.group(1)))
    return sorted(eintraege, key=lambda e: e['pfad'])


ARTEN = {'nscs': 'NSC', 'spielercharaktere': 'Spielercharakter', 'orte': 'Ort', 'gegenstaende': 'Gegenstand',
         'fraktionen': 'Fraktion', 'abenteuer': 'Abenteuer'}


def eintragsliste(idx):
    return '\n'.join(f'- {e["name"]}' + (f' (auch: {", ".join(e["alias"])})' if e['alias'] else '')
                     + f' · {ARTEN.get(e["art"], e["art"])} · {e["pfad"]}' for e in idx)


def schema_erweitern(schema, idx):
    """Gibt ein neues Schema zurück: 'erwaehnt' zuerst (Zuordnung der Eingabe, bevor das Modell schreibt),
    'verweise' zuletzt, wenn die Antwort einen Text 'inhalt' enthält."""
    zuordnung = {'type': 'array', 'items': {'type': 'object', 'properties': {
        'textstelle': {'type': 'string'}, 'eintrag': {'type': 'string', 'enum': [e['pfad'] for e in idx]}},
        'required': ['textstelle', 'eintrag']}}
    props = {'erwaehnt': zuordnung}
    props.update(schema['properties'])
    req = ['erwaehnt'] + schema['required']
    if 'inhalt' in schema['properties']:
        props['verweise'] = zuordnung
        req.append('verweise')
    return {**schema, 'properties': props, 'required': req}


ANWEISUNG = (
    'Zuordnungen: Trage unter „erwaehnt“ jede Stelle der Eingabe ein, die einen Eintrag aus der Liste meint, '
    'Buchstabe für Buchstabe so, wie sie in der Eingabe steht (auch Vornamen, Kurzformen, gebeugte oder falsch erkannte Namen), '
    'mit dem gemeinten Eintrag. Nur Namen oder Bezeichnungen, keine ganzen Sätze. '
    'In deinem eigenen Text schreibst du Namen so wie in der Liste, aber in natürlichem Deutsch: gebeugt, mit Artikel '
    'oder als Kurzform, wo es passt (z. B. „ins alte Salzwerk“, „Vela“). Enthält deine Antwort einen Text „inhalt“, trage unter „verweise“ '
    'jede Stelle dieses Textes ein, die einen Eintrag meint, Buchstabe für Buchstabe so, wie sie in deinem Text steht. '
    'Links setzt die App daraus selbst, du musst keine setzen.')


def _woerter(s):
    return set(re.findall(r'\w+', s.lower()))


def _gueltig(z, idx):
    pfade = {e['pfad']: e for e in idx}
    return [(z_['textstelle'], pfade[z_['eintrag']]) for z_ in z or []
            if isinstance(z_, dict) and z_.get('eintrag') in pfade and (z_.get('textstelle') or '').strip()]


def schreibweise_angleichen(daten, erwaehnt, idx):
    """Ersetzt in allen Texten der Antwort abweichende Schreibweisen durch die des Almanachs.
    Nur Textstellen, deren Wörter nicht im Namen oder einem Alias vorkommen (also nicht „Mara“ für „Mara Quell“)."""
    ersatz = []
    for stelle, e in _gueltig(erwaehnt, idx):
        bekannt = set().union(_woerter(e['name']), *[_woerter(a) for a in e['alias']])
        if e['art'] != 'abenteuer' and not _woerter(stelle) <= bekannt:
            ersatz.append((stelle, e['name']))
    log = []

    def ersetze(x):
        if isinstance(x, str):
            for alt, neu in ersatz:
                if alt in x:
                    x = x.replace(alt, neu)
                    if f'{alt} → {neu}' not in log:
                        log.append(f'{alt} → {neu}')
            return x
        if isinstance(x, list):
            return [ersetze(v) for v in x]
        if isinstance(x, dict):
            return {k: (v if k in ('erwaehnt', 'verweise') else ersetze(v)) for k, v in x.items()}
        return x
    return ersetze(daten), log


def _rel(von, zu):
    return posixpath.relpath(zu, posixpath.dirname(von) or '.')


def verlinken(md, datei, idx, verweise=(), root=None):
    """Gibt (neuer_text, aenderungen) zurück. datei = Pfad relativ zum Almanach."""
    log = []
    nach_datei = {posixpath.basename(e['pfad']): e for e in idx if e['art'] not in ('abenteuer', 'datei')}

    def reparieren(m):
        text, href = m.group(1), m.group(2)
        if href.startswith(('http', '#', 'mailto:')):
            return m.group(0)
        pfad, _, anker = href.partition('#')
        ziel = posixpath.normpath(posixpath.join(posixpath.dirname(datei), pfad))
        if (root and os.path.isfile(os.path.join(root, ziel))) or any(e['pfad'] == ziel for e in idx):
            return m.group(0)
        e = nach_datei.get(posixpath.basename(pfad))
        if not e:
            return m.group(0)
        neu = _rel(datei, e['pfad']) + ('#' + anker if anker else '')
        log.append(f'Link repariert: {href} → {neu}')
        return f'[{text}]({neu})'
    md = re.sub(r'(?<!!)\[([^\]]*)\]\(([^)\s]+)\)', reparieren, md)

    fm = re.match(r'---\n.*?\n---\n', md, re.S)
    start = fm.end() if fm else 0
    erledigt = set()
    for stelle, e in _gueltig(verweise, idx):
        if e['art'] == 'abenteuer' or e['pfad'] == datei or e['pfad'] in erledigt:
            continue
        ziel = _rel(datei, e['pfad'])
        if re.search(r'\]\(' + re.escape(ziel) + r'[)#]', md):
            erledigt.add(e['pfad'])
            continue
        for m in re.finditer(r'(?<!\w)' + re.escape(stelle) + r'(?!\w)', md[start:]):
            a = start + m.start()
            z0 = md.rfind('\n', 0, a) + 1
            vorher = md[z0:a]
            if vorher.lstrip().startswith('#') or vorher.rfind('[') > vorher.rfind(']') or vorher.rfind('](') > vorher.rfind(')'):
                continue
            md = md[:a] + f'[{stelle}]({ziel})' + md[a + len(stelle):]
            log.append(f'verlinkt: {stelle} → {ziel}')
            erledigt.add(e['pfad'])
            break
    return md, log
