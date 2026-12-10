"""Almanach-Karte: ein kompakter Überblick über alle Einträge, den das Modell zu Beginn jeder Einordnung bekommt.

Rein mechanisch aus den Dateien zusammengestellt, nichts davon schreibt das Modell:
je Datei Pfad, Überschrift, Kurznamen (alias:), Auftritte (auftritte:), die Kurzbeschreibung („**Kurz:**“,
sonst der erste Textabsatz, gekürzt) und die Welt-Einträge, auf die sie verlinkt (nicht bei Übersichten README.md).
Die App baut die Karte nach jeder Änderung neu; sie liegt nicht im Almanach.
"""
import os, re, posixpath

AUSLASSEN = {'_site', 'werkzeuge', 'bilder', 'audio', 'karten', 'srd'}   # srd: Regelwerk, per Werkzeug „regeln“
OHNE = {'AGENTS.md', 'CLAUDE.md'}
MAX_KURZ = 160


def _frontmatter(txt):
    m = re.match(r'---\n(.*?)\n---\n', txt, re.S)
    return (m.group(1), txt[m.end():]) if m else ('', txt)


def _liste(fm, feld):
    m = re.search(r'^' + feld + r':\s*\[(.*?)\]', fm, re.M)
    return [x.strip().strip('"\'') for x in m.group(1).split(',') if x.strip()] if m else []


def _kurz(text):
    m = re.search(r'^\*\*Kurz:\*\*\s*(.+)$', text, re.M)
    if m:
        k = m.group(1)
    else:
        k = ''
        for z in text.splitlines():
            z = z.strip()
            if not z or z.startswith(('#', '!', '_', '|', '<', '---', '>')):
                continue
            k = z
            break
    k = re.sub(r'\[([^\]]+)\]\([^)]*\)', r'\1', k).replace('**', '').strip()
    return k if len(k) <= MAX_KURZ else k[:MAX_KURZ].rsplit(' ', 1)[0] + ' …'


def _links(text, rel):
    ziele = []
    for href in re.findall(r'\]\(([^)\s#]+\.md)', text):
        z = posixpath.normpath(posixpath.join(posixpath.dirname(rel), href))
        if z.startswith('welt/') and not z.endswith('README.md') and z not in ziele and z != rel:
            ziele.append(z)
    return ziele


KOPF = ('Almanach-Karte (von der App aus den Dateien zusammengestellt). Je Zeile: Pfad · Überschrift · Kurznamen · '
        'Abenteuer, in denen es vorkommt · Kurzbeschreibung · → Welt-Einträge, auf die verlinkt wird.\n'
        'Die Karte ist nur ein Überblick. Lies eine Datei, bevor du dich auf ihren Inhalt beziehst.')


def bauen(root):
    """Gibt die Karte als Text zurück."""
    vorlagen, zeilen = eintraege(root)
    return KOPF + '\n\nVorlagen: ' + ', '.join(vorlagen) + '\n\n' + '\n'.join(zeilen.values())


def nachtrag(alt, neu):
    """Unterschied zweier Karten (je {pfad: zeile}) als Text: neue, geänderte und entfernte Einträge. Rein mechanisch."""
    z = [neu[p] for p in neu if alt.get(p) != neu[p]]
    weg = [p for p in alt if p not in neu]
    if not z and not weg:
        return ''
    return ('Nachtrag zur Almanach-Karte (seit dem gespeicherten Stand neu oder geändert; diese Zeilen ersetzen die alten):\n'
            + '\n'.join(z) + ('\nEntfernt: ' + ', '.join(weg) if weg else ''))


def eintraege(root):
    """Gibt (vorlagen, {pfad: zeile}) zurück."""
    zeilen, vorlagen = {}, []
    for dp, dn, fn in os.walk(root):
        dn[:] = sorted(d for d in dn if not d.startswith('.') and d not in AUSLASSEN)
        for f in sorted(fn):
            if not f.endswith('.md') or f in OHNE:
                continue
            rel = os.path.relpath(os.path.join(dp, f), root).replace(os.sep, '/')
            if rel.startswith('_vorlagen/'):
                vorlagen.append(rel)
                continue
            txt = open(os.path.join(dp, f), encoding='utf-8').read()
            fm, rumpf = _frontmatter(txt)
            t = re.search(r'^#\s+(.+)$', rumpf, re.M)
            teile = [rel, t.group(1).strip() if t else f]
            alias = _liste(fm, 'alias')
            if alias:
                teile.append('auch: ' + ', '.join(alias))
            auftr = _liste(fm, 'auftritte')
            if auftr:
                teile.append('Abenteuer: ' + ', '.join(auftr))
            k = _kurz(rumpf[t.end():] if t else rumpf)
            if k:
                teile.append(k)
            l = [] if f == 'README.md' else _links(rumpf, rel)
            if l:
                teile.append('→ ' + ', '.join(l))
            zeilen[rel] = ' · '.join(teile)
    return vorlagen, zeilen
