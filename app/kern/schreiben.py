"""Änderungen aus einer Einordnung in den Almanach schreiben: planen (Vorschau), übernehmen, rückgängig machen.

Rein mechanisch:
- „neu“ legt eine Datei an (nie über eine vorhandene).
- „ergaenzen“ hängt den Text am Ende des genannten Abschnitts an (Überschrift ohne # und Groß-/Kleinschreibung
  verglichen). Gibt es den Abschnitt nicht, kommt der Text ans Dateiende, und die Vorschau sagt das.
- „ersetzen“ tauscht die wörtlich genannte alte Stelle gegen den neuen Text, nur wenn es sie genau einmal gibt
  (Leerraum-Unterschiede wie Zeilenumbrüche oder Tabellen-Abstände zählen nicht). Sonst ändert die App nichts.
  Hat das Modell „alle“ gesetzt, ersetzt sie jedes Vorkommen und nennt die Anzahl in der Vorschau.
- Mehrere Änderungen an derselben Datei wirken nacheinander auf denselben Stand.
- Verweist eine neue oder geänderte Datei auf eine Datei in einem Ordner _quelle/, die es noch nicht gibt, legt die App
  sie mit der Eingabe unverändert an (Quellen-Regel: Rohfassung bleibt erhalten).
- Gesperrt sind Pfade außerhalb des Almanachs und das System des Almanachs (Regeln, Vorlagen, Werkzeuge, Einstellungen).
- Vor dem Schreiben sichert die App jede betroffene Datei; „Rückgängig“ stellt den Stand davor wieder her.
"""
import os, re, json, shutil, hashlib, datetime

GESPERRT_DATEIEN = {'AGENTS.md', 'CLAUDE.md', 'README.md', 'einstellungen.json'}   # nur auf oberster Ebene
GESPERRT_ORDNER = ('_vorlagen/', 'werkzeuge/', 'systeme/', '_site/', '.')


def _sperre(rel):
    if not rel or not rel.endswith('.md') or '..' in rel.split('/') or rel.startswith('/'):
        return 'kein gültiger Pfad zu einer Markdown-Datei'
    if rel in GESPERRT_DATEIEN:
        return 'Regeln und Einstellungen des Almanachs ändert die App nicht'
    if rel.startswith(GESPERRT_ORDNER):
        return 'Vorlagen, Werkzeuge und Regelsysteme ändert die App nicht'
    return None


def _voll(almanach, rel):
    root = os.path.realpath(almanach)
    p = os.path.realpath(os.path.join(root, rel))
    return p if p.startswith(root + os.sep) else None


def _hash(text):
    return hashlib.sha256((text or '').encode('utf-8')).hexdigest()[:16]


def _norm(ueberschrift):
    return re.sub(r'\s+', ' ', ueberschrift.strip().lstrip('#').strip()).lower()


def _einfuegen(alt, abschnitt, text):
    """Text am Ende des Abschnitts einfügen. Gibt (neuer Inhalt, Hinweis oder None) zurück."""
    text = text.strip('\n')
    zeilen = alt.split('\n')
    ziel = _norm(abschnitt or '')
    start = ebene = None
    if ziel:
        for i, z in enumerate(zeilen):
            m = re.match(r'^(#{1,6})\s+(.*)$', z)
            if m and _norm(m.group(2)) == ziel:
                start, ebene = i, len(m.group(1))
                break
    if start is None:
        rest = alt.rstrip('\n')
        hinweis = f'Abschnitt „{abschnitt}“ nicht gefunden, Text kommt ans Ende der Datei' if ziel else None
        return rest + '\n\n' + text + '\n', hinweis
    ende = len(zeilen)
    for j in range(start + 1, len(zeilen)):
        m = re.match(r'^(#{1,6})\s', zeilen[j])
        if m and len(m.group(1)) <= ebene:
            ende = j
            break
    k = ende
    while k > start + 1 and not zeilen[k - 1].strip():
        k -= 1
    vorher = zeilen[k - 1].strip() if k > start else ''
    # Tabellenzeile direkt an die Tabelle, sonst mit Leerzeile absetzen
    trenner = [] if (vorher.startswith('|') and text.lstrip().startswith('|')) or k == start + 1 else ['']
    neu = zeilen[:k] + trenner + text.split('\n') + ([''] if ende < len(zeilen) else []) + zeilen[ende:]
    inhalt = '\n'.join(neu)
    return (inhalt if inhalt.endswith('\n') else inhalt + '\n'), None


def _ersetzen(alt_inhalt, stelle, text, alle=False):
    """Ersetzt die Stelle, wenn es sie genau einmal gibt (oder jede, wenn alle). Gibt (neuer Inhalt oder None, Hinweis) zurück."""
    stelle = (stelle or '').strip('\n')
    neu = (text or '').strip('\n')
    if not stelle.strip():
        return None, 'Ersetzen ohne alte Stelle, nichts geändert'
    treffer = [(m.start(), m.end()) for m in re.finditer(re.escape(stelle), alt_inhalt)]
    if not treffer:
        # gleiche Wörter, beliebiger Leerraum dazwischen (rein mechanisch)
        muster = r'\s+'.join(re.escape(t) for t in stelle.split())
        treffer = [(m.start(), m.end()) for m in re.finditer(muster, alt_inhalt)]
    n = len(treffer)
    if n == 0:
        return None, 'Alte Stelle steht so nicht in der Datei, nichts geändert'
    if n > 1 and not alle:
        return None, f'Alte Stelle kommt {n}-mal vor, nicht eindeutig, nichts geändert'
    for a, b in reversed(treffer):
        alt_inhalt = alt_inhalt[:a] + neu + alt_inhalt[b:]
    return alt_inhalt, (f'Ersetzt an {n} Stellen' if n > 1 else None)


QUELL_LINK = re.compile(r'\]\(<?([^)>\s#]*_quelle/[^)>\s#]+\.md)>?(?:#[^)]*)?\)')


def _quellen(plan, almanach, eingabe):
    """Fehlende Quelldateien, auf die neue Inhalte verweisen, mit der Eingabe anlegen (rein mechanisch)."""
    if not (eingabe or '').strip():
        return
    geplant = {e['datei'] for e in plan if e.get('ok')}
    for e in list(plan):
        if not e.get('ok'):
            continue
        for ziel in QUELL_LINK.findall(e['text']):
            rel = os.path.normpath(os.path.join(os.path.dirname(e['datei']), ziel)).replace(os.sep, '/')
            if rel in geplant or _sperre(rel):
                continue
            p = _voll(almanach, rel)
            if not p or os.path.exists(p):
                continue
            geplant.add(rel)
            plan.append(dict(datei=rel, art='neu', abschnitt='', alt='', alle=False, text=eingabe.strip(),
                             begruendung='', hinweise=['Von der App angelegt: Eingabe unverändert als Quelle, '
                                                      f'weil {e["datei"]} darauf verweist'],
                             ok=True, neu_inhalt=eingabe.strip() + '\n', alt_hash=None))


def planen(ergebnis, almanach, eingabe=''):
    """Vorschau: je Änderung Datei, Art, alter und neuer Text, Begründung, Hinweise. Schreibt nichts.
    Änderungen an derselben Datei bauen aufeinander auf; neu_inhalt einer Änderung ist der Stand danach."""
    plan = []
    stand = {}   # rel -> (Inhalt oder None, Hash auf der Platte)
    for a in ergebnis.get('aenderungen') or []:
        rel = (a.get('datei') or '').strip().strip('/').replace('\\', '/')
        e = dict(datei=rel, art=a.get('art'), abschnitt=a.get('abschnitt') or '', alt=a.get('alt') or '', alle=bool(a.get('alle')),
                 text=a.get('text') or '', begruendung=a.get('begruendung') or '', hinweise=[], ok=False)
        plan.append(e)
        grund = _sperre(rel)
        p = None if grund else _voll(almanach, rel)
        if grund or not p:
            e['hinweise'].append('Gesperrt: ' + (grund or 'liegt außerhalb des Almanachs'))
            continue
        if rel not in stand:
            platte = open(p, encoding='utf-8').read() if os.path.isfile(p) else None
            stand[rel] = (platte, _hash(platte) if platte is not None else None)
        alt, platte_hash = stand[rel]
        if a.get('art') == 'neu':
            if alt is not None:
                e['hinweise'].append('Datei gibt es schon, sie wird nicht überschrieben')
                continue
            inhalt = e['text'].rstrip('\n') + '\n'
        elif a.get('art') == 'ergaenzen':
            if alt is None:
                e['hinweise'].append('Datei gibt es nicht, nichts zu ergänzen')
                continue
            inhalt, h = _einfuegen(alt, e['abschnitt'], e['text'])
            if h:
                e['hinweise'].append(h)
        elif a.get('art') == 'ersetzen':
            if alt is None:
                e['hinweise'].append('Datei gibt es nicht, nichts zu ersetzen')
                continue
            inhalt, h = _ersetzen(alt, e['alt'], e['text'], e['alle'])
            if h:
                e['hinweise'].append(h)
            if inhalt is None:
                continue
        else:
            e['hinweise'].append(f'Unbekannte Art „{a.get("art")}“')
            continue
        stand[rel] = (inhalt, platte_hash)
        e['neu_inhalt'] = inhalt
        e['alt_hash'] = platte_hash
        e['ok'] = True
    _quellen(plan, almanach, eingabe)
    return plan


def uebernehmen(plan, almanach, sicherung_ordner, eingabe=''):
    """Schreibt alle gültigen Einträge des Plans (je Datei den letzten Stand). Vorher Sicherung.
    Gibt (sicherungs_id, geschriebene Pfade) zurück.
    Hat sich eine Datei seit der Vorschau geändert, bricht die App ab, ohne etwas zu schreiben."""
    letzte = {}
    for e in plan:
        if e.get('ok'):
            letzte[e['datei']] = e
    gueltig = list(letzte.values())
    for e in gueltig:
        p = _voll(almanach, e['datei'])
        jetzt = _hash(open(p, encoding='utf-8').read()) if os.path.isfile(p) else None
        if jetzt != e['alt_hash']:
            raise RuntimeError(f'{e["datei"]} hat sich seit der Vorschau geändert. Bitte neu einordnen.')
    sid = datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    ziel = os.path.join(sicherung_ordner, sid)
    os.makedirs(ziel)
    manifest = dict(zeit=datetime.datetime.now().isoformat(timespec='seconds'), eingabe=eingabe, dateien=[])
    for i, e in enumerate(gueltig):
        p = _voll(almanach, e['datei'])
        vorher = os.path.isfile(p)
        if vorher:
            shutil.copy2(p, os.path.join(ziel, f'{i}.md'))
        manifest['dateien'].append(dict(datei=e['datei'], vorher=vorher, kopie=f'{i}.md' if vorher else None,
                                        nachher_hash=_hash(e['neu_inhalt'])))
    json.dump(manifest, open(os.path.join(ziel, 'manifest.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    for e in gueltig:
        p = _voll(almanach, e['datei'])
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, 'w', encoding='utf-8', newline='\n') as f:
            f.write(e['neu_inhalt'])
    return sid, [e['datei'] for e in gueltig]


def rueckgaengig(sid, almanach, sicherung_ordner):
    """Stellt den Stand vor der Übernahme wieder her. Wurde eine Datei danach noch einmal geändert, bleibt sie,
    wie sie ist, und die App meldet das. Gibt (wiederhergestellt, übersprungen) zurück."""
    ziel = os.path.join(sicherung_ordner, sid)
    manifest = json.load(open(os.path.join(ziel, 'manifest.json'), encoding='utf-8'))
    zurueck, uebersprungen = [], []
    for d in manifest['dateien']:
        p = _voll(almanach, d['datei'])
        jetzt = _hash(open(p, encoding='utf-8').read()) if p and os.path.isfile(p) else None
        if jetzt != d['nachher_hash']:
            uebersprungen.append(d['datei'])
            continue
        if d['vorher']:
            shutil.copy2(os.path.join(ziel, d['kopie']), p)
        else:
            os.remove(p)
            ordner = os.path.dirname(p)
            while ordner != os.path.realpath(almanach) and os.path.isdir(ordner) and not os.listdir(ordner):
                os.rmdir(ordner)
                ordner = os.path.dirname(ordner)
        zurueck.append(d['datei'])
    manifest['rueckgaengig'] = datetime.datetime.now().isoformat(timespec='seconds')
    json.dump(manifest, open(os.path.join(ziel, 'manifest.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    return zurueck, uebersprungen
