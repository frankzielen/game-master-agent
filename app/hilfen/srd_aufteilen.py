"""SRD 5.2.1 (PDF) in Markdown-Dateien zum Nachschlagen aufteilen, rein mechanisch.

Aufruf: python3 srd_aufteilen.py <SRD.pdf> <Zielordner>
- Ordner je Kapitel und Datei je Abschnitt laut Inhaltsverzeichnis (Lesezeichen) des PDFs.
- Abschnitte über GRENZE Zeichen werden an Zeilengrenzen in Teile geteilt, damit das Lesen-Werkzeug der App
  (bis 7000 Zeichen) jede Datei ganz sieht.
- Kopf- und Seitenzeilen entfernt, Trennungen mit weichem Trennstrich am Zeilenende zusammengefügt.
Der Text bleibt sonst unverändert. Braucht pypdf.
"""
import os, re, sys, shutil, unicodedata
import pypdf

GRENZE = 6500


def slug(t):
    t = t.replace('­', '').replace('ä', 'ae').replace('ö', 'oe').replace('ü', 'ue').replace('ß', 'ss')
    t = t.replace('Ä', 'Ae').replace('Ö', 'Oe').replace('Ü', 'Ue')
    t = unicodedata.normalize('NFKD', t).encode('ascii', 'ignore').decode().lower()
    return re.sub(r'[^a-z0-9]+', '-', t).strip('-')[:50]


def seite_text(p, nr):
    z = (p.extract_text() or '').split('\n')
    z = [x for x in z if x.strip() not in ('Systemreferenzdokument 5.2.1', str(nr))]
    t = '\n'.join(z)
    return re.sub(r'­\s*\n', '', t).replace('­', '')


def gliederung(r):
    """[(ebene, titel, seite)] für Ebene 0 und 1."""
    aus = []
    def lauf(o, e):
        for x in o:
            if isinstance(x, list):
                lauf(x, e + 1)
            elif e <= 1:
                aus.append((e, x.title.replace('­', '').strip(), r.get_destination_page_number(x) + 1))
    lauf(r.outline, 0)
    return aus


def teile(text):
    stuecke, akt = [], ''
    for zeile in text.split('\n'):
        if len(akt) + len(zeile) + 1 > GRENZE and akt:
            stuecke.append(akt)
            akt = ''
        akt += zeile + '\n'
    if akt.strip():
        stuecke.append(akt)
    return stuecke


def nach_namen(text, namen):
    """Text an der ersten Zeile teilen, die genau einem noch offenen Namen entspricht. [(name, text)]"""
    rest = set(namen)
    stuecke, akt_name, akt = [], None, []
    for z in text.split('\n'):
        if z.strip() in rest:
            if akt_name or ''.join(akt).strip():
                stuecke.append((akt_name, '\n'.join(akt)))
            akt_name, akt = z.strip(), []
            rest.discard(akt_name)
        akt.append(z)
    stuecke.append((akt_name, '\n'.join(akt)))
    if rest:
        print('nicht gefunden:', ', '.join(sorted(rest)))
    return stuecke


def main(pdf, ziel):
    r = pypdf.PdfReader(pdf)
    seiten = {i + 1: seite_text(p, i + 1) for i, p in enumerate(r.pages)}
    g = gliederung(r)
    letzte = len(r.pages)
    # Wertekästen: die Einträge der obersten Ebene nach „Tiere“ sind Kreaturen (alphabetisch, Seiten gemischt)
    i_tiere = next(i for i, x in enumerate(g) if x[0] == 0 and x[1] == 'Tiere')
    kreaturen = sorted([(x[2], x[1]) for x in g[i_tiere + 1:]])
    g = g[:i_tiere + 1]
    kreatur_kapitel = {x[1]: x[2] for x in g if x[0] == 0 and x[1] in ('Monster von A–Z', 'Tiere')}
    # Abschnitte: jeder Gliederungspunkt bis vor die Seite des nächsten; gleiche Startseite → zusammenfassen
    abschnitte = []   # (kapitel, titel, von, bis)
    kapitel = None
    for i, (e, titel, s) in enumerate(g):
        nxt = next((x[2] for x in g[i + 1:] if x[2] > s), letzte + 1)
        if e == 0:
            kapitel = titel
            hat_unter = i + 1 < len(g) and g[i + 1][0] == 1
            if hat_unter and g[i + 1][2] == s:
                continue   # Kapitelanfang gehört zum ersten Abschnitt
        if abschnitte and abschnitte[-1][0] == kapitel and abschnitte[-1][2] == s:
            k, t, v, b = abschnitte[-1]
            abschnitte[-1] = (k, t + ', ' + titel, v, max(b, nxt - 1))
            continue
        abschnitte.append((kapitel, titel, s, nxt - 1))
    if os.path.isdir(ziel):
        shutil.rmtree(ziel)
    os.makedirs(ziel)
    index = []
    kap_nr = {}

    def schreiben(k, t, v, b, text):
        if k not in kap_nr:
            kap_nr[k] = (len(kap_nr), 0)
        kn, an = kap_nr[k]
        kap_nr[k] = (kn, an + 1)
        ordner = f'{kn:02d}-{slug(k)}'
        os.makedirs(os.path.join(ziel, ordner), exist_ok=True)
        stuecke = teile(text)
        nr = f'{an + 1:03d}' if k in kreatur_kapitel else f'{an + 1:02d}'
        for j, st in enumerate(stuecke):
            name = f'{nr}-{slug(t.split(",")[0])}' + (f'-teil-{j + 1:02d}' if len(stuecke) > 1 else '') + '.md'
            kopf = f'# {k}: {t}' + (f' (Teil {j + 1} von {len(stuecke)})' if len(stuecke) > 1 else '')
            seite = f'Seite {v}' if v == b else f'Seite {v}–{b}'
            kopf += f'\n\n_SRD 5.2.1, {seite}. Lizenz und Quelle: [README](../README.md)._\n\n'
            open(os.path.join(ziel, ordner, name), 'w', encoding='utf-8').write(kopf + st.strip() + '\n')
            index.append((k, t, f'{ordner}/{name}', v, b, j + 1, len(stuecke)))

    for k, t, v, b in abschnitte:
        if b < v:
            continue
        if k in kreatur_kapitel:
            namen = [n for s, n in kreaturen if v <= s <= b]
            text = '\n'.join(f'<<<{s}>>>\n' + seiten[s] for s in range(v, b + 1))
            for name, stueck in nach_namen(text, namen):
                stueck_sauber = re.sub(r'<<<\d+>>>\n?', '', stueck)
                if not stueck_sauber.strip():
                    continue
                # Seite: letzte Seitenmarke vor dem Stück bzw. die erste darin
                schreiben(k, name or t, *(_seiten(text, stueck)), stueck_sauber)
            continue
        schreiben(k, t, v, b, '\n'.join(seiten[s] for s in range(v, b + 1)))
    readme(ziel, index)
    return index


README = '''# SRD 5.2.1 (deutsch) zum Nachschlagen

Dieses Werk enthält Material aus dem Systemreferenzdokument 5.2.1 („SRD 5.2.1“) von Wizards of the Coast LLC,
verfügbar unter https://www.dndbeyond.com/srd. Das SRD 5.2.1 ist lizenziert gemäß Creative Commons Namensnennung 4.0
International Public License (verfügbar unter https://creativecommons.org/licenses/by/4.0/legalcode.de).

Änderungen: Der Text des PDFs wurde mechanisch in Markdown-Dateien aufgeteilt (ein Ordner je Kapitel, eine Datei je
Abschnitt, Monster und Tiere je eine Datei, lange Abschnitte in Teilen). Kopf- und Seitenzeilen sind entfernt,
Silbentrennungen am Zeilenende zusammengefügt. Der Wortlaut ist sonst unverändert, die Zeilenumbrüche des PDFs bleiben.

Diese Dateien sind Nachschlagewerk: Der Agent liest sie, ändert sie aber nie. Die Almanach-Website zeigt sie nicht.

| Kapitel | Ordner | Dateien |
|---|---|---|
'''


def readme(ziel, index):
    kap = {}
    for k, t, pfad, v, b, j, n in index:
        o = pfad.split('/')[0]
        kap.setdefault((o, k), 0)
        kap[(o, k)] += 1
    zeilen = [f'| {k} | [{o}/]({o}/) | {n} |' for (o, k), n in sorted(kap.items())]
    open(os.path.join(ziel, 'README.md'), 'w', encoding='utf-8').write(README + '\n'.join(zeilen) + '\n')


def _seiten(text, stueck):
    """Von- und Bis-Seite eines Stücks aus den Seitenmarken im Gesamttext (rein mechanisch)."""
    a = text.index(stueck)
    vorher = re.findall(r'<<<(\d+)>>>', text[:a])
    darin = [int(x) for x in re.findall(r'<<<(\d+)>>>', stueck)]
    von = int(vorher[-1]) if vorher else (darin[0] if darin else 0)
    if stueck.lstrip().startswith('<<<') and darin:
        von = darin[0]
    return von, (darin[-1] if darin else von)


if __name__ == '__main__':
    idx = main(sys.argv[1], sys.argv[2])
    print(len(idx), 'Dateien')
