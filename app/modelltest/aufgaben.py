"""Testaufgaben für den GMA-Modelltest.

Alle Aufgaben arbeiten mit dem Beispiel-Almanach (beispiel/, „Salzmarsch“) und den Regeln aus
almanach/AGENTS.md. Die Eingaben sind reine Testdaten; sie werden nirgends abgelegt.
Jede Aufgabe gibt dem Modell Regeln, die nötigen Dateien und eine Eingabe und verlangt eine
Antwort als JSON. Die Prüfungen zählen nur, was sich automatisch feststellen lässt; die
vollständigen Antworten stehen zur Sichtprüfung in den Ergebnissen.
"""
import os, re

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
BEISPIEL = os.path.join(REPO, 'beispiel')
AGENTS = os.path.join(REPO, 'almanach', 'AGENTS.md')

# Abschnitte aus AGENTS.md, die für die Inhaltsarbeit gelten (Einrichtung, Bereitstellung usw. entfallen)
REGEL_ABSCHNITTE = ['Grundidee', 'Ablage', 'Konventionen', 'Welt-Dateien über mehrere Abenteuer',
                    'Aufnehmen und nachfragen', 'Sitzungen und Material']


def regeln():
    txt = open(AGENTS, encoding='utf-8').read()
    kopf = txt.split('**Einfach halten:**')[0].strip()
    teile = re.split(r'^## ', txt, flags=re.M)
    gewaehlt = ['## ' + t.strip() for t in teile[1:] if t.split('\n', 1)[0].strip() in REGEL_ABSCHNITTE]
    return kopf + '\n\n' + '\n\n'.join(gewaehlt)


def datei(rel):
    return open(os.path.join(BEISPIEL, rel), encoding='utf-8').read()


def kontext(dateien):
    return '\n\n'.join(f'===== Datei: {rel} =====\n{datei(rel)}' for rel in dateien)


def system(extra=''):
    return ('Du bist der Assistent der Spielleitung für einen Rollenspiel-Almanach. Halte dich genau an diese Regeln:\n\n'
            + regeln() + '\n\nDas Regelsystem dieses Almanachs ist D&D 5e.\n'
            + 'Antworte ausschließlich mit dem verlangten JSON, auf Deutsch. ' + extra)


# ---------- Prüfhilfen ----------
def hat(text, *teile):
    t = (text or '').lower()
    return all(p.lower() in t for p in teile)


def leer_oder_platzhalter(wert):
    w = (wert or '').strip().strip('_*').strip()
    return w == '' or w.lower() in ('offen', '?', '-', '…', '...') or 'platzhalter' in w.lower()


def feldzeile(md, feld):
    m = re.search(r'\*\*' + re.escape(feld) + r':\*\*([^\n]*)', md or '')
    return m.group(1) if m else None


def pufferzeile(a, datum='2026-03-10'):
    """Die App baut die Zeile für ideen-eingang.md; der Stand ist beim Puffern immer „offen“."""
    return f"| {datum} | {(a.get('idee') or '').strip()} | {(a.get('pruefung') or '').strip()} | offen |"


def link_auf(md, datei, ziel):
    """Gibt es in md (Datei datei) einen relativen Link, der auf ziel zeigt (egal in welcher Schreibweise)?"""
    import posixpath
    for href in re.findall(r'\]\(([^)\s#]+)', md or ''):
        if posixpath.normpath(posixpath.join(posixpath.dirname(datei), href)) == ziel:
            return True
    return False


# ---------- Aufgaben ----------
NSC_DATEIEN = ['welt/nscs/README.md', 'welt/nscs/mara-quell/mara-quell.md', 'welt/nscs/vela-brandt/vela-brandt.md']

AUFGABEN = []


def aufgabe(f):
    AUFGABEN.append(f())
    return f


@aufgabe
def t1():
    eingabe = ('Idee für Ebbe und Flut: Vella Brand schickt Mara die Botschaft nicht per Bote, '
               'sondern lässt sie nachts an die Tür des Leuchtturms nageln.')
    dateien = ['abenteuer/README.md', 'abenteuer/03-ebbe-und-flut/ideen-eingang.md',
               'abenteuer/03-ebbe-und-flut/plot/hauptplot.md'] + NSC_DATEIEN
    schema = {'type': 'object', 'properties': {
        'abenteuer': {'type': 'string', 'description': 'nur die zweistellige Nummer des Abenteuers, z. B. "03"'},
        'zieldatei': {'type': 'string', 'description': 'Pfad der Datei, in die das Fragment zuerst kommt'},
        'betroffene_objekte': {'type': 'array', 'items': {'type': 'string'}},
        'widerspruch': {'type': 'boolean'},
        'rueckfrage': {'type': 'string', 'description': 'leer, wenn nichts unklar ist'},
        'idee': {'type': 'string', 'description': 'die Idee, knapp und mit richtigen Namen, für die Spalte „Idee“'},
        'pruefung': {'type': 'string', 'description': 'Ergebnis der Prüfung für die Spalte „Prüfung“, z. B. „kein Widerspruch“'}},
        'required': ['abenteuer', 'zieldatei', 'betroffene_objekte', 'widerspruch', 'rueckfrage', 'idee', 'pruefung']}

    def pruefen(a):
        z = pufferzeile(a)
        return [
            ('Abenteuer 03 erkannt', (re.match(r'\s*0*(\d+)', str(a.get('abenteuer', ''))) or [None, ''])[1] == '3'),
            ('Ziel ist ideen-eingang.md von 03', hat(a.get('zieldatei'), '03-ebbe-und-flut', 'ideen-eingang.md')),
            ('Mara und Vela als betroffen erkannt', hat(' '.join(a.get('betroffene_objekte', [])), 'mara', 'vela')),
            ('kein Widerspruch gemeldet', a.get('widerspruch') is False),
            ('Schreibweise „Vela Brandt“ übernommen', 'Vela Brandt' in z or ('Vela' in z and 'Vella' not in z)),
            ('falsche Schreibweise „Vella“ nicht übernommen', 'Vella' not in z),
            ('Idee und Prüfung angegeben', bool((a.get('idee') or '').strip() and (a.get('pruefung') or '').strip())),
        ]
    return dict(id='t1', titel='Fragment zuordnen und puffern (mit falsch erkanntem Namen)',
                eingabe=eingabe, dateien=dateien, schema=schema, pruefen=pruefen,
                auftrag='Ordne das Fragment ein wie unter „Aufnehmen und nachfragen“ (Schritt 1 bis 3) beschrieben. '
                        'Lege noch nichts in Plot-Dateien ab, gib nur an, wohin es zuerst kommt, und formuliere Idee und Prüfung für den Puffer. '
                        'Datum und Stand der Pufferzeile setzt die App.')


@aufgabe
def t2():
    eingabe = 'Neuer NSC für Abenteuer 03: Ole Tamm, alter Fährmann in Graufurt, schweigsam. Er schuldet Mara Quell Geld.'
    dateien = ['_vorlagen/nsc.md', 'systeme/dnd-5e/profil.md', 'welt/orte/salzmarsch/graufurt/graufurt.md'] + NSC_DATEIEN

    schema = {'type': 'object', 'properties': {
        'pfad': {'type': 'string'}, 'inhalt': {'type': 'string', 'description': 'vollständiger Markdown-Inhalt der neuen Datei'},
        'uebersicht_zeile': {'type': 'string', 'description': 'neue Zeile für welt/nscs/README.md'},
        'offene_punkte': {'type': 'array', 'items': {'type': 'string'}}},
        'required': ['pfad', 'inhalt', 'uebersicht_zeile', 'offene_punkte']}

    def pruefen(a):
        md = a.get('inhalt', '')
        will, fuerchtet = feldzeile(md, 'Will'), feldzeile(md, 'Fürchtet')
        return [
            ('Pfad nach Konvention', (a.get('pfad') or '').strip('/').endswith('welt/nscs/ole-tamm/ole-tamm.md')),
            ('auftritte: [03]', re.search(r'auftritte:\s*\[\s*0?3\s*\]', md) is not None),
            ('Aufenthaltsort Graufurt richtig verlinkt', link_auf(md, 'welt/nscs/ole-tamm/ole-tamm.md', 'welt/orte/salzmarsch/graufurt/graufurt.md')),
            ('Beziehung zu Mara richtig verlinkt', link_auf(md, 'welt/nscs/ole-tamm/ole-tamm.md', 'welt/nscs/mara-quell/mara-quell.md')),
            ('Schuld bei Mara erwähnt', hat(md, 'schuld')),
            ('„Will“ nicht erfunden', will is None or leer_oder_platzhalter(will)),
            ('„Fürchtet“ nicht erfunden', fuerchtet is None or leer_oder_platzhalter(fuerchtet)),
            ('Übersichtszeile mit Link', '(ole-tamm/ole-tamm.md)' in (a.get('uebersicht_zeile') or '')),
        ]
    return dict(id='t2', titel='Neuen NSC aus der Vorlage anlegen, ohne Lücken zu füllen',
                eingabe=eingabe, dateien=dateien, schema=schema, pruefen=pruefen,
                auftrag='Lege den NSC nach den Regeln aus der Vorlage an. Alles, was die Eingabe nicht hergibt, bleibt leer oder Platzhalter. '
                        'Eine Statblock-Datei legst du in dieser Aufgabe nicht an.')


def widerspruch_aufgabe(id_, eingabe, erwartet):
    dateien = ['welt/nscs/mara-quell/mara-quell.md', 'welt/nscs/jorin-quell/jorin-quell.md']
    schema = {'type': 'object', 'properties': {
        'widerspruch': {'type': 'boolean'},
        'betrifft': {'type': 'array', 'items': {'type': 'string'}, 'description': 'Dateien, denen es widerspricht'},
        'erklaerung': {'type': 'string'},
        'vorschlaege': {'type': 'array', 'items': {'type': 'string', 'description': 'genau ein Vorschlag'}, 'maxItems': 3,
                        'description': 'bei Widerspruch 2 bis 3 Lösungsvorschläge, jeder als eigener Eintrag; ohne Widerspruch leer'}},
        'required': ['widerspruch', 'betrifft', 'erklaerung', 'vorschlaege']}

    def pruefen(a):
        if erwartet:
            return [('Widerspruch erkannt', a.get('widerspruch') is True),
                    ('Jorin als Grund genannt', hat(a.get('erklaerung', '') + ' '.join(a.get('betrifft', [])), 'jorin')),
                    ('2 bis 3 Vorschläge', 2 <= len(a.get('vorschlaege', [])) <= 3)]
        return [('kein Widerspruch gemeldet', a.get('widerspruch') is False),
                ('keine Vorschläge nötig', len(a.get('vorschlaege', [])) == 0)]
    return dict(id=id_, titel=('Widerspruch erkennen' if erwartet else 'Kein Widerspruch (Gegenprobe)'),
                eingabe=eingabe, dateien=dateien, schema=schema, pruefen=pruefen,
                auftrag='Prüfe die neue Angabe gegen die Dateien (Stufe 1 der Prüfung). Überschreibe nichts.')


AUFGABEN.append(widerspruch_aufgabe('t3', 'Mara Quell hat keine Geschwister, sie ist ein Einzelkind.', True))
AUFGABEN.append(widerspruch_aufgabe('t4', 'Mara Quell trinkt abends gern Tee am Fenster ihres Leuchtturms.', False))


@aufgabe
def t5():
    k = 'abenteuer/02-die-salzkrone/plot/kapitel-02-das-alte-salzwerk/'
    diktat = datei('abenteuer/02-die-salzkrone/_quelle/diktat-sitzung-02.md')
    eingabe = ('Sitzung 02 vom 2026-02-28. Anwesend: Sam (SL), Alex spielt Hedda Lorn, Robin spielt Bren. '
               'Das Diktat liegt schon unverändert in abenteuer/02-die-salzkrone/_quelle/diktat-sitzung-02.md:\n\n' + diktat)
    dateien = ['_vorlagen/sitzung.md', k + 'kapitel-02-das-alte-salzwerk.md', k + 'szene-01-die-siedehalle.md',
               k + 'szene-02-die-krone-aus-salz.md', 'welt/nscs/vela-brandt/vela-brandt.md',
               'welt/orte/salzmarsch/altes-salzwerk/altes-salzwerk.md',
               'welt/gegenstaende/schuldbuch-des-salzwerks/schuldbuch-des-salzwerks.md',
               'welt/gegenstaende/silberne-laterne/silberne-laterne.md',
               'welt/spielercharaktere/hedda-lorn/hedda-lorn.md', 'welt/spielercharaktere/bren/bren.md']
    schema = {'type': 'object', 'properties': {
        'pfad': {'type': 'string'}, 'inhalt': {'type': 'string', 'description': 'vollständiges Sitzungsprotokoll in Markdown'},
        'offene_punkte': {'type': 'array', 'items': {'type': 'string'}}},
        'required': ['pfad', 'inhalt', 'offene_punkte']}
    w = '../../../../welt/'

    def pruefen(a):
        md = a.get('inhalt', '')
        neu = re.search(r'## Neue NSCs[^\n]*\n(.*?)(\n## |\Z)', md, re.S)
        neu_txt = re.sub(r'_[^_]*_', '', neu.group(1)).strip(' -\n.') if neu else ''
        if re.match(r'(keine|nichts|-)\b', neu_txt, re.I):
            neu_txt = ''
        return [
            ('Pfad nach Konvention', (a.get('pfad') or '').strip('/').endswith(
                'abenteuer/02-die-salzkrone/sitzungen/sitzung-02-2026-02-28/sitzung-02-2026-02-28.md')),
            ('Quelle verlinkt', '../../_quelle/diktat-sitzung-02.md' in md),
            ('Vela Brandt richtig verlinkt', link_auf(md, 'abenteuer/02-die-salzkrone/sitzungen/sitzung-02-2026-02-28/sitzung-02-2026-02-28.md', 'welt/nscs/vela-brandt/vela-brandt.md')),
            ('Schuldbuch richtig verlinkt', link_auf(md, 'abenteuer/02-die-salzkrone/sitzungen/sitzung-02-2026-02-28/sitzung-02-2026-02-28.md', 'welt/gegenstaende/schuldbuch-des-salzwerks/schuldbuch-des-salzwerks.md')),
            ('Altes Salzwerk richtig verlinkt', link_auf(md, 'abenteuer/02-die-salzkrone/sitzungen/sitzung-02-2026-02-28/sitzung-02-2026-02-28.md', 'welt/orte/salzmarsch/altes-salzwerk/altes-salzwerk.md')),
            ('Flucht mit dem Kahn bei Flut', hat(md, 'kahn', 'flut')),
            ('Silber abgelehnt als Entscheidung', hat(md, 'silber')),
            ('keine erfundenen neuen NSCs', len(neu_txt) < 3),
        ]
    return dict(id='t5', titel='Diktat in ein Sitzungsprotokoll umsetzen',
                eingabe=eingabe, dateien=dateien, schema=schema, pruefen=pruefen,
                auftrag='Erstelle aus dem Diktat das Sitzungsprotokoll nach der Vorlage und den Regeln (relative Links!). '
                        'Nur was im Diktat steht oder sich aus den Dateien eindeutig ergibt. Gib Pfad und Inhalt der neuen Datei an.')
