"""Namensindex des Almanachs, Abgleich von Schreibweisen und automatisches Verlinken.

- index(root): alle Welt-Einträge (Titel, alias:) und Abenteuer mit ihren Pfaden.
- abgleichen(text, idx): findet erwähnte Einträge und korrigiert falsch erkannte Schreibweisen
  (z. B. aus der Spracherkennung) auf die Schreibweise im Almanach.
- verlinken(md, datei, idx): repariert falsche relative Links und verlinkt die erste Erwähnung
  jedes Eintrags, der noch keinen Link hat.
Alles ohne Sprachmodell, nur mit festen Regeln.
"""
import os, re, posixpath, difflib

WORT = r"[A-Za-zÄÖÜäöüß][A-Za-zÄÖÜäöüß'-]*"
ENDUNGEN = ('es', 'er', 'en', 'em', 'e')


def _frontmatter(txt):
    m = re.match(r'---\n(.*?)\n---\n', txt, re.S)
    return m.group(1) if m else ''


def index(root):
    eintraege = []
    welt = os.path.join(root, 'welt')
    for dp, _, fn in os.walk(welt):
        ordner = os.path.basename(dp)
        if ordner + '.md' not in fn:
            continue
        rel = os.path.relpath(os.path.join(dp, ordner + '.md'), root).replace(os.sep, '/')
        txt = open(os.path.join(dp, ordner + '.md'), encoding='utf-8').read()
        m = re.search(r'^#\s+(.+)$', txt, re.M)
        if not m:
            continue
        fm = _frontmatter(txt)
        a = re.search(r'^alias:\s*\[(.*?)\]', fm, re.M)
        alias = [x.strip().strip('"\'') for x in a.group(1).split(',') if x.strip()] if a else []
        art = rel.split('/')[1]
        eintraege.append(dict(name=m.group(1).strip(), alias=alias, pfad=rel, art=art))
    abt = os.path.join(root, 'abenteuer')
    if os.path.isdir(abt):
        for d in sorted(os.listdir(abt)):
            p = os.path.join(abt, d, 'README.md')
            mm = re.match(r'(\d+)-', d)
            if mm and os.path.isfile(p):
                t = re.search(r'^#\s+(?:\d+\s*·\s*)?(.+)$', open(p, encoding='utf-8').read(), re.M)
                if t:
                    eintraege.append(dict(name=t.group(1).strip(), alias=[], pfad=f'abenteuer/{d}/README.md',
                                          art='abenteuer', nummer=mm.group(1)))
    # Vornamen von Figuren als zusätzliche Form, wenn eindeutig
    vor = {}
    for e in eintraege:
        if e['art'] in ('nscs', 'spielercharaktere') and ' ' in e['name']:
            vor.setdefault(e['name'].split()[0], []).append(e)
    for v, es in vor.items():
        if len(es) == 1 and len(v) >= 3:
            es[0]['vorname'] = v
    return eintraege


def _formen(e, fuer_links=False):
    """Schreibweisen, unter denen ein Eintrag im Text vorkommen kann."""
    formen = [e['name']] + ([] if fuer_links else e['alias'])
    w = e['name'].split()
    if len(w) >= 2 and w[0][0].isupper() and w[0].lower().endswith(ENDUNGEN) and e['art'] in ('orte', 'gegenstaende'):
        for end in ENDUNGEN:
            if w[0].lower().endswith(end):
                stamm = w[0][:-len(end)]
                break
        formen += [' '.join([stamm + s] + w[1:]) for s in ENDUNGEN]
        formen += [' '.join([(stamm + s).lower()] + w[1:]) for s in ENDUNGEN]
    if e.get('vorname'):
        formen.append(e['vorname'])
    return list(dict.fromkeys(formen))


def abgleichen(text, idx, schwelle=0.82):
    """Gibt (korrigierter_text, gefunden, korrekturen) zurück.
    gefunden: Liste der erwähnten Einträge; korrekturen: Liste (alt, neu)."""
    woerter = [(m.start(), m.end(), m.group(0)) for m in re.finditer(WORT, text)]
    kandidaten = []
    for e in idx:
        for f in _formen(e):
            n = len(f.split())
            if len(f) < 3:
                continue
            for i in range(len(woerter) - n + 1):
                st, en = woerter[i][0], woerter[i + n - 1][1]
                stueck = text[st:en]
                if not stueck[0].isupper() and not f[0].islower():
                    continue
                if re.search(r'[.,;:!?]', stueck):
                    continue
                r = 1.0 if stueck == f else difflib.SequenceMatcher(None, stueck.lower(), f.lower()).ratio()
                if r >= schwelle and (r == 1.0 or len(f) >= 4):
                    kandidaten.append((r, n, st, en, stueck, f, e))
    # Treffer aus mehr Wörtern zuerst (voller Name vor Vorname), dann die genaueren; keine Überlappungen
    kandidaten.sort(key=lambda k: (-k[1], -k[0]))
    belegt, treffer = [], []
    for k in kandidaten:
        if any(k[2] < b[1] and b[0] < k[3] for b in belegt):
            continue
        belegt.append((k[2], k[3]))
        treffer.append(k)
    gefunden, korrekturen, neu = [], [], text
    for r, _, st, en, stueck, f, e in sorted(treffer, key=lambda k: -k[2]):
        if e not in gefunden:
            gefunden.append(e)
        if stueck != f and stueck.lower() != f.lower():
            ziel = f if f in (e['name'], e.get('vorname')) else e['name']
            # Vorname allein bleibt Vorname, Nachname wird mitkorrigiert, wenn er mitgesprochen wurde
            korrekturen.append((stueck, ziel))
            neu = neu[:st] + ziel + neu[en:]
    return neu, gefunden[::-1], korrekturen[::-1]


def _rel(von_datei, zu_datei):
    return posixpath.relpath(zu_datei, posixpath.dirname(von_datei) or '.')


def verlinken(md, datei, idx, root=None):
    """Repariert Links und verlinkt erste Erwähnungen. datei = Pfad der Datei relativ zum Almanach.
    Gibt (neuer_text, aenderungen) zurück."""
    aenderungen = []
    nach_name = {posixpath.basename(e['pfad']): e for e in idx if e['art'] != 'abenteuer'}

    # 1. vorhandene Links reparieren: Ziel gibt es nicht, aber eine Datei mit diesem Namen
    def reparieren(m):
        text, href = m.group(1), m.group(2)
        if href.startswith(('http', '#', 'mailto:')):
            return m.group(0)
        pfad, anker = (href.split('#', 1) + [''])[:2]
        ziel = posixpath.normpath(posixpath.join(posixpath.dirname(datei), pfad))
        ok = (root and os.path.isfile(os.path.join(root, ziel))) or any(e['pfad'] == ziel for e in idx)
        if ok:
            return m.group(0)
        e = nach_name.get(posixpath.basename(pfad))
        if not e:
            return m.group(0)
        neu = _rel(datei, e['pfad']) + ('#' + anker if anker else '')
        aenderungen.append(f'Link repariert: {href} → {neu}')
        return f'[{text}]({neu})'
    md = re.sub(r'(?<!!)\[([^\]]*)\]\(([^)\s]+)\)', reparieren, md)

    # 2. erste Erwähnung ohne Link verlinken
    fm = re.match(r'---\n.*?\n---\n', md, re.S)
    start = fm.end() if fm else 0
    for e in sorted(idx, key=lambda e: -len(e['name'])):
        if e['pfad'] == datei or e['art'] == 'abenteuer':
            continue
        ziel = _rel(datei, e['pfad'])
        if re.search(r'\]\(' + re.escape(ziel) + r'[)#]', md):
            continue
        for f in sorted(_formen(e, fuer_links=True), key=len, reverse=True):
            gefunden = None
            for m in re.finditer(r'(?<![\wÄÖÜäöüß])' + re.escape(f) + r'(?![\wÄÖÜäöüß])', md[start:]):
                pos = start + m.start()
                zeile_anf = md.rfind('\n', 0, pos) + 1
                zeile = md[zeile_anf:md.find('\n', pos) if md.find('\n', pos) >= 0 else len(md)]
                if zeile.lstrip().startswith('#'):
                    continue
                vorher = md[zeile_anf:pos]
                if vorher.rfind('[') > vorher.rfind(']') or vorher.rfind('](') > vorher.rfind(')'):
                    continue  # steht schon in einem Link
                gefunden = (pos, pos + len(f))
                break
            if gefunden:
                a, b = gefunden
                md = md[:a] + f'[{md[a:b]}]({ziel})' + md[b:]
                aenderungen.append(f'verlinkt: {f} → {ziel}')
                break
    return md, aenderungen
