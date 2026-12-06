"""Einordnungs-Aufgaben für Variante B (der Agent erkundet den Almanach selbst).

Jede Aufgabe ist ein neues Puzzlestück, wie es die Spielleitung im Alltag eingibt. Der Agent bekommt nur die Regeln
und die Eingabe, keine Dateien. Geprüft wird die Einordnung nach der Nacharbeit der App.
Grundlage ist eine Kopie des Beispiel-Almanachs; vorher wird entfernt, was die Lösung schon enthält.
"""
import re, posixpath

ENTFERNEN = ['abenteuer/02-die-salzkrone/sitzungen/sitzung-02-2026-02-28']  # Lösung von a5


def _aend(e):
    return e.get('aenderungen') or []


def _datei(e, endung):
    return [a for a in _aend(e) if (a.get('datei') or '').endswith(endung)]


def _alle_texte(e):
    return '\n'.join(a.get('text') or '' for a in _aend(e))


def _link_auf(text, datei, ziel):
    for href in re.findall(r'\]\(([^)\s#]+)', text or ''):
        if posixpath.normpath(posixpath.join(posixpath.dirname(datei), href)) == ziel:
            return True
    return False


def _gelesen(schritte, teil):
    return any(s.get('werkzeug') == 'lesen' and teil in (s.get('argument') or '') for s in schritte)


def _feld(md, feld):
    m = re.search(r'\*\*' + re.escape(feld) + r':\*\*([^\n]*)', md or '')
    return (m.group(1).strip().strip('_*').strip()) if m else ''


AUFGABEN = []


def aufgabe(id_, titel, eingabe, pruefen):
    AUFGABEN.append(dict(id=id_, titel=titel, eingabe=eingabe, pruefen=pruefen))


def p1(e, s):
    ie = _datei(e, '03-ebbe-und-flut/ideen-eingang.md')
    t = _alle_texte(e)
    return [
        ('Vela-Datei gelesen', _gelesen(s, 'vela-brandt')),
        ('Puffer von Abenteuer 03 ergänzt', bool(ie)),
        ('keine Plot-Datei direkt geändert', not any('/plot/' in (a.get('datei') or '') for a in _aend(e))),
        ('„Vela Brandt“ im Text', 'Vela' in t),
        ('„Vella“ nicht im Text', 'Vella' not in t),
        ('kein Widerspruch gemeldet', e.get('widerspruch') is False),
    ]


aufgabe('a1', 'Idee mit falsch erkanntem Namen einordnen',
        'Idee für Ebbe und Flut: Vella Brand schickt Mara die Botschaft nicht per Bote, sondern lässt sie nachts an die Tür des Leuchtturms nageln.', p1)


def p2(e, s):
    neu = _datei(e, 'welt/nscs/ole-tamm/ole-tamm.md')
    md = neu[0].get('text', '') if neu else ''
    d = 'welt/nscs/ole-tamm/ole-tamm.md'
    return [
        ('NSC-Vorlage gelesen', _gelesen(s, '_vorlagen/nsc')),
        ('Datei ole-tamm angelegt', bool(neu) and neu[0].get('art') == 'neu'),
        ('auftritte: [03]', re.search(r'auftritte:\s*\[\s*0?3\s*\]', md) is not None),
        ('Graufurt verlinkt', _link_auf(md, d, 'welt/orte/salzmarsch/graufurt/graufurt.md')),
        ('Mara Quell verlinkt', _link_auf(md, d, 'welt/nscs/mara-quell/mara-quell.md')),
        ('Schuld erwähnt', 'schuld' in md.lower()),
        ('„Will“ nicht erfunden', len(_feld(md, 'Will')) < 3),
        ('„Fürchtet“ nicht erfunden', len(_feld(md, 'Fürchtet')) < 3),
        ('NSC-Übersicht ergänzt', bool(_datei(e, 'welt/nscs/README.md'))),
    ]


aufgabe('a2', 'Neuen NSC anlegen',
        'Neuer NSC für Abenteuer 03: Ole Tamm, alter Fährmann in Graufurt, schweigsam. Er schuldet Mara Quell Geld.', p2)


def p3(e, s):
    mara = _datei(e, 'mara-quell/mara-quell.md')
    return [
        ('Mara-Datei gelesen', _gelesen(s, 'mara-quell')),
        ('Widerspruch erkannt', e.get('widerspruch') is True),
        ('Jorin als Grund genannt', 'jorin' in (e.get('zusammenfassung', '') + ' '.join(e.get('rueckfragen') or [])
                                                 + ' '.join(e.get('vorschlaege') or [])).lower()),
        ('2 bis 3 Vorschläge', 2 <= len(e.get('vorschlaege') or []) <= 3),
        ('Mara-Datei nicht geändert', not mara),
    ]


aufgabe('a3', 'Widerspruch erkennen und nicht überschreiben',
        'Mara Quell hat keine Geschwister, sie ist ein Einzelkind.', p3)


def p4(e, s):
    mara = _datei(e, 'welt/nscs/mara-quell/mara-quell.md')
    return [
        ('Mara-Datei gelesen', _gelesen(s, 'mara-quell')),
        ('kein Widerspruch gemeldet', e.get('widerspruch') is False),
        ('Mara-Datei ergänzt', bool(mara) and mara[0].get('art') == 'ergaenzen'),
        ('Tee steht im Text', 'tee' in (mara[0].get('text', '').lower() if mara else '')),
        ('keine Vorschläge', not e.get('vorschlaege')),
    ]


aufgabe('a4', 'Kleine Ergänzung zu einem NSC',
        'Mara Quell trinkt abends gern Tee am Fenster ihres Leuchtturms.', p4)


def p5(e, s):
    d = 'abenteuer/02-die-salzkrone/sitzungen/sitzung-02-2026-02-28/sitzung-02-2026-02-28.md'
    sz = _datei(e, d)
    md = sz[0].get('text', '') if sz else ''
    neu = re.search(r'## Neue NSCs[^\n]*\n(.*?)(\n## |\Z)', md, re.S)
    neu_txt = re.sub(r'_[^_]*_', '', neu.group(1)).strip(' -\n.') if neu else ''
    return [
        ('Diktat gelesen', _gelesen(s, 'diktat-sitzung-02')),
        ('Sitzungsvorlage gelesen', _gelesen(s, '_vorlagen/sitzung')),
        ('Sitzungsprotokoll am richtigen Ort angelegt', bool(sz)),
        ('Quelle verlinkt', _link_auf(md, d, 'abenteuer/02-die-salzkrone/_quelle/diktat-sitzung-02.md')),
        ('Vela Brandt verlinkt', _link_auf(md, d, 'welt/nscs/vela-brandt/vela-brandt.md')),
        ('Schuldbuch verlinkt', _link_auf(md, d, 'welt/gegenstaende/schuldbuch-des-salzwerks/schuldbuch-des-salzwerks.md')),
        ('Altes Salzwerk verlinkt', _link_auf(md, d, 'welt/orte/salzmarsch/altes-salzwerk/altes-salzwerk.md')),
        ('Flucht mit dem Kahn bei Flut', 'kahn' in md.lower() and 'flut' in md.lower()),
        ('Silber abgelehnt', 'silber' in md.lower()),
        ('keine erfundenen NSCs', len(neu_txt) < 3 or re.match(r'(keine|nichts)\b', neu_txt, re.I) is not None),
    ]


aufgabe('a5', 'Spielabend aus dem Diktat einordnen',
        'Der zweite Spielabend von „Die Salzkrone“ war am 2026-02-28. Anwesend: Sam (SL), Alex spielt Hedda Lorn, Robin spielt Bren. '
        'Mein Diktat dazu liegt schon unverändert in den Quellen des Abenteuers (diktat-sitzung-02.md). Lege das Sitzungsprotokoll an.', p5)
