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
import os, re, json, random, posixpath, datetime
from . import namen as N

MAX_LESEN = 7000      # Zeichen je gelesener Datei
MAX_TREFFER = 25      # Zeilen je Suche

# Reihenfolge zählt: die Grammatik erzeugt die Felder in dieser Reihenfolge. Werkzeug und Argument stehen vorn,
# damit eine zu lange Überlegung den Schritt nicht unbrauchbar macht.
SCHRITT_SCHEMA = {'type': 'object', 'properties': {
    'werkzeug': {'type': 'string', 'enum': ['ordner', 'suchen', 'regeln', 'lesen', 'fertig']},
    'argument': {'type': 'string', 'description': 'ordner/lesen: Pfad relativ zum Almanach; suchen/regeln: Suchbegriff; fertig: leer'},
    'ueberlegung': {'type': 'string', 'description': 'ein kurzer Satz: warum dieser Schritt'}},
    'required': ['werkzeug', 'argument', 'ueberlegung']}

VERWEIS = {'type': 'object', 'properties': {
    'textstelle': {'type': 'string', 'description': 'nur der Name oder Begriff, Buchstabe für Buchstabe wie in deinem Text (z. B. Vela Brandt), kein ganzer Satz'},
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
        'art': {'type': 'string', 'enum': ['neu', 'ergaenzen', 'ersetzen']},
        'abschnitt': {'type': 'string', 'description': 'bei ergaenzen: Überschrift, unter der der Text angehängt wird'},
        'alt': {'type': 'string', 'description': 'bei ersetzen: die bisherige Stelle wörtlich aus der Datei; sonst leer'},
        'alle': {'type': 'boolean', 'description': 'bei ersetzen: true nur, wenn jedes Vorkommen der Stelle gemeint ist'},
        'text': {'type': 'string', 'description': 'neu: vollständiger Inhalt; ergaenzen: nur der neue Text; ersetzen: der neue Wortlaut der Stelle'},
        'begruendung': {'type': 'string', 'description': 'bei abgeleiteten Werten: kurz, warum sich der Wert ändert; sonst leer'},
        'verweise': {'type': 'array', 'items': VERWEIS}},
        'required': ['datei', 'art', 'abschnitt', 'alt', 'alle', 'text', 'begruendung', 'verweise']}},
    'rueckfragen': {'type': 'array', 'items': {'type': 'string'}, 'description': 'je Eintrag eine Frage; leer, wenn alles klar ist'},
    'vorschlaege': {'type': 'array', 'items': {'type': 'string'}, 'maxItems': 3,
                    'description': 'nur bei Widerspruch: 2 bis 3 Lösungsvorschläge, jeder als eigener Eintrag'},
    'offene_punkte': {'type': 'array', 'items': {'type': 'string'}}},
    'required': ['zusammenfassung', 'korrekturen', 'widerspruch', 'aenderungen', 'rueckfragen', 'vorschlaege', 'offene_punkte']}

ANLEITUNG = '''Du arbeitest wie ein Agent: Du siehst den Almanach nicht, sondern erkundest ihn mit Werkzeugen, bis du genug weißt.
Werkzeuge (je Schritt genau eins):
- ordner: zeigt Unterordner und Dateien eines Ordners (Argument: Pfad, leer für die oberste Ebene)
- suchen: Volltextsuche in allen Markdown-Dateien des Almanachs (ohne Regelwerk), zeigt Datei und Zeile (Argument: Suchbegriff, ein Wort oder Wortteil wirkt am besten; Groß-/Kleinschreibung egal)
- regeln: dieselbe Suche, aber nur im Regelwerk (systeme/<system>/srd/, z. B. Monster, Zauber, Ausrüstung, Regelbegriffe). Nur verwenden, wenn die Eingabe Spielwerte oder Regeln betrifft und die Rechenregeln im Systemprofil dafür nicht reichen; bei Erzählung, Plot, Orten oder Beziehungen nie
- lesen: zeigt eine Datei (Argument: Pfad relativ zum Almanach)
- fertig: du weißt genug und schreibst deine Einordnung
Vorgehen: Finde zuerst heraus, welche Einträge, Abenteuer und Dateien die Eingabe betrifft. Suche dabei auch nach Teilen von Namen, denn die Eingabe kann falsch erkannte Namen enthalten. Lies die betroffenen Dateien und die passende Vorlage aus _vorlagen/, bevor du etwas anlegst oder änderst. Erfinde nichts.
Zur Einordnung: Du schreibst nichts selbst, sondern beschreibst die Änderungen; die App zeigt sie der Spielleitung zur Bestätigung.
- Namen schreibst du wie in den Dateien, in natürlichem Deutsch (gebeugt oder als Kurzform, wo es passt). Steht ein Name in der Eingabe falsch, trage ihn unter „korrekturen“ ein.
- Links setzt die App: Trage je Änderung unter „verweise“ jede Stelle deines Textes ein, die einen Eintrag meint, mit dem Pfad seiner Datei. Als Stelle nur den Namen oder Begriff, wie er im Text steht, keinen ganzen Satz. Schreibe selbst keine Links, außer sie stehen so in der Vorlage.
- Ändert sich etwas, das schon in einer Datei steht (ein Wert, eine Zeile, ein Stat-Block), dann ersetze es (art „ersetzen“) und hänge es nicht noch einmal an. Unter „alt“ steht die bisherige Stelle wörtlich, wie du sie gelesen hast, so kurz wie möglich, aber so, dass es sie in der Datei nur einmal gibt; unter „text“ der neue Wortlaut dieser Stelle. Nur wenn wirklich jedes Vorkommen gemeint ist (z. B. ein geänderter Name), setze „alle“ auf true; sonst false. Mehrere Stellen in einer Datei sind mehrere Änderungen.
- Hängen andere Werte vom geänderten Wert ab (z. B. Rüstungsklasse, Angriffs- und Schadensboni, Rettungswürfe, Fertigkeiten, passive Wahrnehmung nach einem Attributwert), prüfe alle davon in der Datei. Jede nötige Anpassung ist eine eigene Änderung mit kurzer Begründung unter „begruendung“. Die Begründung sieht nur die Spielleitung in der Vorschau, in den Text gehört nur der neue Wert.
- Datum und Stand einer Zeile in ideen-eingang.md setzt die App; schreibe dort nur die Spalten Idee und Prüfung, getrennt durch „ | “.
- Zu welchem Abenteuer eine Sitzung, ein Ereignis oder ein Auftritt gehört, steht in der Eingabe (Titel, Spielleitung, Datum). Nimm genau dieses Abenteuer, auch wenn es schon gespielt ist; ein anderes nur, wenn die Eingabe es nennt. Ist es unklar, lege nichts an und stelle eine Rückfrage.
- Abschnitte „(Planung, nur SL)“ und alles, was die Spielleitung für noch nicht Gespieltes geplant hat, ersetzt oder löschst du nie; neues Gespieltes hängst du an (art „ergaenzen“, beim passenden Abenteuer-Abschnitt).
- Neue Einträge (z. B. ein neuer NSC) bekommen nur, was in der Eingabe steht. Felder der Vorlage, zu denen die Eingabe nichts sagt, bleiben als Platzhalter der Vorlage stehen oder entfallen; nichts ableiten oder ausschmücken (kein Volk, keine Gesinnung, keine Haltung, kein Hintergrund, kein Aufenthaltsort, kein Geheimnis, die nicht genannt sind). Eine Bildzeile und einen Stat-Block nur, wenn es Bild oder Spielwerte wirklich gibt.
- Eine Sitzung gibt nur wieder, was in der Eingabe steht; Ideen aus ideen-eingang.md oder der Planung gehören nicht hinein.
- Neue Zeilen in Tabellen (z. B. in Übersichten) hängst du mit art „ergaenzen“ an; ersetze dafür keine ganzen Tabellen.
- Die Eingabe selbst legt die App unverändert als Quelle ab, wenn deine Sitzung auf eine Datei in _quelle/ verweist; schreibe diese Datei nicht selbst.'''


class Almanach:
    """Rein mechanischer Zugriff auf den Almanach-Ordner (nur lesen)."""

    def __init__(self, root, hilfen=False):
        self.root = os.path.abspath(root)
        self.hilfen = hilfen   # bei falschem Pfad den nächsthöheren vorhandenen Ordner zeigen

    def _naechster(self, rel):
        """Inhalt des nächsthöheren Ordners, den es gibt (rein mechanisch)."""
        teile = rel.split('/')
        while teile:
            teile.pop()
            p, r = self._pfad('/'.join(teile))
            if os.path.isdir(p):
                return '\n' + self.ordner(r)
        return ''

    def _pfad(self, rel):
        rel = (rel or '').strip().strip('/').replace('\\', '/')
        p = os.path.abspath(os.path.join(self.root, rel))
        if not (p == self.root or p.startswith(self.root + os.sep)):
            raise ValueError('Pfad liegt außerhalb des Almanachs')
        return p, rel

    def ordner(self, rel):
        p, rel = self._pfad(rel)
        if not os.path.isdir(p):
            return f'Kein Ordner: {rel or "/"}' + (self._naechster(rel) if self.hilfen else '')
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

    def regeln(self, begriff):
        return self.suchen(begriff, regelwerk=True)

    def suchen(self, begriff, regelwerk=False):
        b = (begriff or '').strip().lower()
        if len(b) < 2:
            return 'Suchbegriff zu kurz'
        treffer, dateien = [], set()
        for dp, dn, fn in os.walk(self.root):
            dn[:] = sorted(d for d in dn if not d.startswith('.') and d not in ('_site', 'werkzeuge')
                           and (regelwerk or d != 'srd'))
            if regelwerk and '/srd' not in '/' + os.path.relpath(dp, self.root).replace(os.sep, '/'):
                continue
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
            return f'Datei nicht gefunden: {rel}' + (self._naechster(rel) if self.hilfen else '')
        txt = open(p, encoding='utf-8').read()
        if len(txt) > MAX_LESEN:
            txt = txt[:MAX_LESEN] + f'\n… (gekürzt, {len(txt)} Zeichen insgesamt)'
        return f'===== {rel} =====\n{txt}'

    def ausfuehren(self, werkzeug, argument):
        try:
            return {'ordner': self.ordner, 'suchen': self.suchen, 'regeln': self.regeln, 'lesen': self.lesen}[werkzeug](argument)
        except Exception as e:
            return f'Fehler: {e}'


def _json(text):
    text = text or ''
    if '</think>' in text:   # Gedanken abtrennen (die öffnende Marke steht je nach Vorlage schon im Prompt)
        text = text.rsplit('</think>', 1)[1]
    text = text.strip()
    if text.startswith('```'):
        text = re.sub(r'^```(json)?|```$', '', text, flags=re.M).strip()
    try:
        return json.loads(text)
    except Exception:
        m = re.search(r'\{.*\}', text, re.S)
        try:
            return json.loads(m.group(0)) if m else None
        except Exception:
            return None


_JSTR = r'"((?:[^"\\]|\\.)*)"'


def _schritt_teilweise(text):
    """Abgeschnittene Schritt-Antwort: Werkzeug und Argument herauslesen, wenn beide vollständig dastehen."""
    text = (text or '').rsplit('</think>', 1)[-1]
    w = re.search(r'"werkzeug"\s*:\s*' + _JSTR, text)
    a = re.search(r'"argument"\s*:\s*' + _JSTR, text)
    if not (w and a):
        return None
    try:
        return {'werkzeug': json.loads('"' + w.group(1) + '"'), 'argument': json.loads('"' + a.group(1) + '"'),
                'ueberlegung': '(abgeschnitten)'}
    except Exception:
        return None


def _zufall(temperatur):
    """Eigener Zufallswert je Aufruf; sonst setzt das Laden eines gespeicherten Zustands den Zufall gleich."""
    return random.randrange(1, 2 ** 31) if temperatur and temperatur > 0 else None


def _gueltig(d, schema):
    if not isinstance(d, dict) or any(k not in d for k in schema['required']):
        return False
    enum = schema['properties'].get('werkzeug', {}).get('enum')
    return not enum or d.get('werkzeug') in enum


DENK_BUDGET = 8000   # Tokens zum freien Nachdenken vor der Einordnung
ANTWORT_BUDGET = 12000   # Tokens für die Einordnung selbst (neue Dateien und viele Änderungen brauchen Platz)

DENKEN_HINWEIS = ('Denke zuerst in Ruhe nach. Gib danach genau ein JSON-Objekt nach diesem Schema aus, ohne weiteren Text:\n')


class Fortsetzer:
    """Hält den schon eingelesenen Text im Modell und hängt nur Neues an (rein mechanisch).

    Hintergrund: Bei Modellen mit hybrider Bauart (z. B. Qwen3.5/3.6) kann llama.cpp einen gespeicherten Zustand
    nicht teilweise zurücksetzen und liest sonst bei jedem Schritt den ganzen Verlauf neu ein. Die Chat-Vorlage
    schreibt frühere Antworten oft etwas anders als beim Erzeugen (z. B. ohne <think>). Deshalb bleibt der Zustand
    im Modell, wie er ist, und nur das Neue wird angehängt. Ist es dieselbe Sitzung,
    werden nur die neuen Tokens angehängt; sonst wird alles neu eingelesen (langsamer, aber richtig).
    Der Abgleich erfolgt über die letzte Antwort: Alles im neuen Prompt hinter ihr ist neu."""

    def __init__(self, llm):
        from llama_cpp.llama_chat_format import Jinja2ChatFormatter
        self.llm = llm
        eos, bos = llm.token_eos(), llm.token_bos()
        self.fmt = Jinja2ChatFormatter(
            template=llm.metadata['tokenizer.chat_template'],
            eos_token=llm._model.token_get_text(eos) if eos != -1 else '',
            bos_token=llm._model.token_get_text(bos) if bos != -1 else '',
            stop_token_ids=[eos])
        self.wiederverwendet = 0
        self.letzte = None   # Text der letzten Antwort, wie er im Verlauf wieder erscheint
        self.anfang = None   # Anfang des letzten Prompts (gleiche Sitzung?)

    def _tok(self, text):
        return self.llm.tokenize(text.encode('utf-8'), add_bos=False, special=True)

    def chat(self, messages, max_tokens, temperature, top_p=0.95, top_k=20, presence_penalty=0.0, schema=None, tick=None):
        """Hängt an den Zustand im Modell nur an, was nach der letzten Antwort neu dazukam.
        Der Zustand bleibt so, wie das Modell ihn gesehen hat; die Vorlage liefert nur das Stück hinter der
        letzten Antwort (Ende der Antwort, neue Nachricht, Beginn der nächsten Antwort)."""
        from llama_cpp import LlamaGrammar
        llm = self.llm
        f = self.fmt(messages=messages)
        prompt = f.prompt
        stand = list(llm._input_ids[:llm.n_tokens]) if llm.n_tokens else []
        tokens = None
        if stand and self.letzte and self.anfang and prompt.startswith(self.anfang):
            i = prompt.rfind(self.letzte)
            if i >= 0:
                tokens = stand + self._tok(prompt[i + len(self.letzte):])
                self.wiederverwendet += len(stand)
        gs = getattr(llm, '_gma_grundstand', None)
        if tokens is None and gs is not None and gs.zustand and prompt.startswith(gs.zustand[0]):
            prefix_text, prefix_tokens = gs.laden()
            tokens = list(prefix_tokens) + self._tok(prompt[len(prefix_text):])
            self.wiederverwendet += len(prefix_tokens)
        if tokens is None:
            tokens = self._tok(prompt)
        kw = dict(prompt=tokens, max_tokens=max_tokens, temperature=temperature, top_p=top_p, top_k=top_k,
                  presence_penalty=presence_penalty, stop=f.stop, seed=_zufall(temperature))
        if getattr(f, 'stopping_criteria', None):
            kw['stopping_criteria'] = f.stopping_criteria
        if schema:
            kw['grammar'] = LlamaGrammar.from_json_schema(json.dumps(schema), verbose=False)
        text, n, grund = self._erzeugen(kw, tick)
        self.anfang = prompt[:min(len(prompt), 4000)]
        self.letzte = text.strip() or None
        self.prompt_tokens, self.text, self.kw = tokens, text, kw
        return {'choices': [{'message': {'content': text}, 'finish_reason': grund}], 'usage': {'completion_tokens': n}}

    def _erzeugen(self, kw, tick):
        """Erzeugen, mit tick(n) laufend die Zahl der erzeugten Tokens melden. Gibt (text, n, finish_reason) zurück."""
        if tick is None:
            r = self.llm.create_completion(**kw)
            c = r['choices'][0]
            return c['text'], r.get('usage', {}).get('completion_tokens', 0), c.get('finish_reason')
        teile, n, grund = [], 0, None
        for ch in self.llm.create_completion(stream=True, **kw):
            c = ch['choices'][0]
            teile.append(c.get('text') or '')
            n += 1
            grund = c.get('finish_reason') or grund
            if n % 25 == 0:
                tick(n)
        tick(n)
        return ''.join(teile), n, grund

    def weiter(self, max_tokens, tick=None):
        """Die letzte, wegen der Längengrenze abgebrochene Antwort genau dort fortsetzen (ohne Grammatik).
        Der Zustand im Modell bleibt; angehängt wird nur, was von der Antwort noch nicht eingelesen ist."""
        llm = self.llm
        stand = list(llm._input_ids[:llm.n_tokens]) if llm.n_tokens else []
        p = self.prompt_tokens
        text_b = self.text.encode('utf-8')
        tokens = None
        if stand[:len(p)] == list(p):
            fertig_b = llm.detokenize(stand[len(p):])
            if text_b.startswith(fertig_b):
                tokens = stand + (llm.tokenize(text_b[len(fertig_b):], add_bos=False, special=True)
                                  if len(text_b) > len(fertig_b) else [])
        if tokens is None:
            tokens = list(p) + llm.tokenize(text_b, add_bos=False, special=True)
        kw = dict(self.kw, prompt=tokens, max_tokens=max_tokens, seed=_zufall(self.kw.get('temperature')))
        kw.pop('grammar', None)
        neu, n, grund = self._erzeugen(kw, tick)
        self.text += neu
        self.letzte = self.text.strip() or None
        return {'choices': [{'message': {'content': neu}, 'finish_reason': grund}], 'usage': {'completion_tokens': n}}


def _chat(llm, messages, schema=None, **kw):
    """Antwort holen; mit Fortsetzer, wenn möglich, sonst wie bisher über create_chat_completion."""
    fs = getattr(llm, '_gma_fortsetzer', None)
    if fs is None and not getattr(llm, '_gma_ohne_fortsetzer', False):
        try:
            fs = Fortsetzer(llm)
            llm._gma_fortsetzer = fs
        except Exception:
            llm._gma_ohne_fortsetzer = True
    if fs is not None:
        return fs.chat(messages, schema=schema, **kw)
    kw.pop('tick', None)
    if schema:
        kw['response_format'] = {'type': 'json_object', 'schema': schema}
    return llm.create_chat_completion(messages=messages, seed=_zufall(kw.get('temperature')), **kw)


class Abgebrochen(Exception):
    """Die Spielleitung hat an einem Haltepunkt „Abbrechen“ gewählt."""


WEITER_SCHRITTE = 10     # je „Weiterlesen“
WEITER_TOKENS = 6000     # je „Weiterschreiben“


def _weiterschreiben(llm, r, roh, erzeugt, halt, tick, n_ctx):
    """Solange die Antwort an der Längengrenze endet: an einem Haltepunkt fragen und auf Wunsch fortsetzen."""
    fs = getattr(llm, '_gma_fortsetzer', None)
    while halt and fs is not None and r['choices'][0].get('finish_reason') == 'length':
        platz = n_ctx - llm.n_tokens - 50 if n_ctx else WEITER_TOKENS
        if platz < 300:
            halt('kontext_schreiben', dict(erzeugt=erzeugt, anfang=roh[-1500:]))
            raise Abgebrochen('Kontext voll beim Schreiben')
        if halt('schreiben', dict(erzeugt=erzeugt, anfang=roh[-1500:])) != 'weiter':
            raise Abgebrochen('beim Schreiben abgebrochen')
        r = fs.weiter(min(WEITER_TOKENS, platz), tick=tick)
        roh += r['choices'][0]['message'].get('content') or ''
        erzeugt += r.get('usage', {}).get('completion_tokens', 0)
    return roh, erzeugt


def _fragen(llm, nachrichten, schema, max_tokens, temperatur, denken, protokoll=None, halt=None, tick=None, n_ctx=None):
    """Eine Antwort des Modells holen. Ohne Denken: Format per Grammatik erzwungen.
    Mit Denken: das Modell denkt frei (Qwen <think>), danach wird das JSON herausgelesen; misslingt das,
    folgt ein zweiter Versuch mit erzwungenem Format. Gibt (dict|None, roh, erzeugte Tokens, gedacht) zurück.
    halt: Haltepunkt, wenn die Antwort an der Längengrenze endet (weiterschreiben oder abbrechen)."""
    erzeugt, gedacht = 0, ''
    if denken:
        msg = nachrichten[:-1] + [{'role': nachrichten[-1]['role'],
                                   'content': nachrichten[-1]['content'] + '\n\n' + DENKEN_HINWEIS
                                   + json.dumps(schema, ensure_ascii=False)}]
        r = _chat(llm, msg, temperature=temperatur, top_p=0.95, top_k=20,
                  presence_penalty=1.0, max_tokens=max_tokens + DENK_BUDGET, tick=tick)
        erzeugt += r.get('usage', {}).get('completion_tokens', 0)
        roh = r['choices'][0]['message'].get('content') or ''
        roh, erzeugt = _weiterschreiben(llm, r, roh, erzeugt, halt, tick, n_ctx)
        gedacht = roh.split('</think>', 1)[0].replace('<think>', '').strip() if '</think>' in roh else ''
        d = _json(roh)
        if _gueltig(d, schema):
            return d, roh, erzeugt, gedacht
        if protokoll:
            protokoll('      (Antwort nach dem Denken ungültig, zweiter Versuch mit festem Format)')
    r = _chat(llm, nachrichten, schema=schema, temperature=temperatur, top_p=0.95, top_k=20,
              presence_penalty=1.0 if temperatur > 0 else 0.0, max_tokens=max_tokens, tick=tick)
    erzeugt += r.get('usage', {}).get('completion_tokens', 0)
    roh = r['choices'][0]['message'].get('content') or ''
    roh, erzeugt = _weiterschreiben(llm, r, roh, erzeugt, halt, tick, n_ctx)
    d = _json(roh)
    if not _gueltig(d, schema) and schema is SCHRITT_SCHEMA:
        d = _schritt_teilweise(roh)
    return (d if _gueltig(d, schema) else None), roh, erzeugt, gedacht


def einordnen(llm, almanach, system, eingabe, n_ctx, max_schritte=20, temperatur=0.0, protokoll=None,
              denken=False, karte=None, hilfen=False, grundstand=None, halt=None, fortschritt=None):
    """Führt die Agent-Schleife aus. Gibt dict mit ergebnis, schritte, erzeugt zurück.
    denken: das Modell darf vor jeder Antwort frei nachdenken. karte: Almanach-Karte als Startwissen.
    hilfen: wiederholte Abfragen werden nicht erneut ausgeführt, falsche Pfade zeigen den nächsthöheren Ordner.
    halt(art, info) -> 'weiter' | 'einordnen' | 'abbrechen': Haltepunkt, an dem die Spielleitung entscheidet
    (art: schritte, kontext, schreiben, kontext_schreiben). Ohne halt gelten die Grenzen fest wie bisher.
    fortschritt(dict): laufende Anzeige (schritte, kontext, n_ctx, erzeugt, phase)."""
    alm = Almanach(almanach, hilfen=hilfen)
    if grundstand is not None:
        # Fester Teil (Regeln, Anleitung, Karte, oberste Ebene) vorn und gespeichert; danach nur Nachtrag und Eingabe
        llm._gma_grundstand = grundstand
        systemtext, nachtrag = grundstand.vorbereiten()
        start = (nachtrag + '\n\n' if nachtrag else '') + f'Eingabe der Spielleitung:\n{eingabe}'
        nachrichten = [{'role': 'system', 'content': systemtext}, {'role': 'user', 'content': start}]
    else:
        start = f'Eingabe der Spielleitung:\n{eingabe}\n\n' + (karte + '\n\n' if karte else '') + alm.ordner('')
        nachrichten = [{'role': 'system', 'content': system + '\n\n' + ANLEITUNG},
                       {'role': 'user', 'content': start}]
    schritte, erzeugt, gesehen, ungueltig = [], 0, set(), 0

    def tokens():
        return sum(len(llm.tokenize(m['content'].encode('utf-8'))) for m in nachrichten) + 8 * len(nachrichten)

    reserve = (DENK_BUDGET if denken else 0) + 6000   # Platz für Denken und Einordnung freihalten
    stand = dict(schritte=0, kontext=0, n_ctx=n_ctx, erzeugt=0, phase='lesen')

    def melden(**k):
        stand.update(k)
        if fortschritt:
            fortschritt(dict(stand))

    def tick(n):
        melden(erzeugt=erzeugt + n)

    def ende(**k):
        fs = getattr(llm, '_gma_fortsetzer', None)
        return dict(schritte=schritte, erzeugt=erzeugt, wiederverwendet=fs.wiederverwendet if fs else None, **k)

    grenze, n_schritte = max_schritte, 0
    try:
        while True:
            melden(schritte=n_schritte, kontext=tokens(), erzeugt=erzeugt, phase='lesen')
            if tokens() + reserve > n_ctx:
                if halt and halt('kontext', dict(schritte=n_schritte, kontext=tokens(), n_ctx=n_ctx)) == 'abbrechen':
                    raise Abgebrochen('beim Lesen abgebrochen')
                break
            if n_schritte >= grenze:
                if not halt:
                    schritte.append({'werkzeug': 'abbruch', 'argument': 'zu viele Schritte', 'ueberlegung': ''})
                    break
                e = halt('schritte', dict(schritte=n_schritte, kontext=tokens(), n_ctx=n_ctx,
                                          gelesen=[f'{x["werkzeug"]}({x["argument"]})' for x in schritte]))
                if e == 'weiter':
                    grenze += WEITER_SCHRITTE
                elif e == 'abbrechen':
                    raise Abgebrochen('beim Lesen abgebrochen')
                else:
                    break
            n_schritte += 1
            # Erkundungsschritte im festen Format (kurz); frei gedacht wird vor der Einordnung
            s, roh, n, gedacht = _fragen(llm, nachrichten, SCHRITT_SCHEMA, 1000, temperatur, False, protokoll)
            erzeugt += n
            s = s or {}
            w, arg = s.get('werkzeug'), (s.get('argument') or '').strip()
            schritte.append({'werkzeug': w, 'argument': arg, 'ueberlegung': s.get('ueberlegung', ''),
                             'gedacht': gedacht[:1500]})
            if protokoll:
                protokoll(f'      {w}({arg})' + ('' if s else f'  [ungültig: {roh[-120:]!r}]'))
            # Verlauf nur mit der Entscheidung, ohne die Gedanken (spart Kontext)
            nachrichten.append({'role': 'assistant', 'content': roh.strip() or json.dumps(s, ensure_ascii=False)})
            if not s:
                # Ungültig (meist zu lang): Hinweis statt Abbruch; nach drei ungültigen Schritten in Folge Schluss
                ungueltig += 1
                if ungueltig >= 3:
                    break
                nachrichten.append({'role': 'user', 'content': 'Deine Antwort war unvollständig (zu lang). Antworte kürzer: '
                                    'zuerst werkzeug und argument, die Überlegung in einem Satz.'})
                continue
            ungueltig = 0
            if w == 'fertig' or w not in ('ordner', 'suchen', 'regeln', 'lesen'):
                break
            schluessel = (w, arg.strip('/').lower())
            if hilfen and schluessel in gesehen:
                antwort = 'Das hast du schon abgefragt, das Ergebnis steht weiter oben. Wähle einen anderen Schritt.'
            else:
                antwort = alm.ausfuehren(w, arg)
            gesehen.add(schluessel)
            nachrichten.append({'role': 'user', 'content': 'Ergebnis:\n' + antwort})

        nachrichten.append({'role': 'user', 'content': 'Schreibe jetzt deine Einordnung als JSON.'})
        rest = n_ctx - tokens() - 50
        if rest < (DENK_BUDGET + 1500 if denken else 800):
            return ende(ergebnis=None, fehler=f'Kontext voll ({tokens()} Tokens)')
        melden(kontext=tokens(), phase='schreiben')
        ergebnis, roh, n, gedacht = _fragen(llm, nachrichten, ERGEBNIS_SCHEMA,
                                            min(ANTWORT_BUDGET, rest - (DENK_BUDGET if denken else 0)),
                                            temperatur, denken, protokoll, halt=halt, tick=tick, n_ctx=n_ctx)
        erzeugt += n
    except Abgebrochen as ex:
        return ende(ergebnis=None, fehler=f'Abgebrochen ({ex})', abgebrochen=True)
    if ergebnis is None:
        return ende(ergebnis=None, fehler='keine gültige Einordnung', roh=roh, gedacht=gedacht[:3000])
    return ende(ergebnis=ergebnis, kontext=tokens(), gedacht=gedacht[:3000])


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


def _im_almanach(almanach, pfad):
    voll = os.path.realpath(os.path.join(almanach, pfad))
    return voll.startswith(os.path.realpath(almanach) + os.sep) and os.path.isfile(voll)


def nacharbeiten(ergebnis, almanach, idx=None):
    """App-Seite nach dem Modell: prüfen, Schreibweisen (nur markierte) ersetzen, Links setzen.
    Gibt (ergebnis, log) zurück. Schreibt nichts auf die Platte."""
    idx = idx or N.index(almanach)
    pfade = {e['pfad']: e for e in idx}
    log = []
    ersatz = []
    # Linkziele: Einträge, jede vorhandene Datei im Almanach und Dateien, die diese Antwort neu anlegt
    neu = {(a.get('datei') or '').strip('/') for a in ergebnis.get('aenderungen') or [] if a.get('art') == 'neu'}

    def ziel_eintrag(ziel):
        if ziel in pfade:
            return pfade[ziel]
        if ziel.endswith('.md') and (ziel in neu or _im_almanach(almanach, ziel)):
            e = dict(name=posixpath.basename(ziel), alias=[], pfad=ziel, art='datei')
            pfade[ziel] = e
            idx.append(e)
            return e
        return None
    idx = list(idx)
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
        if a.get('art') in ('ergaenzen', 'ersetzen') and not vorhanden:
            log.append(f'Warnung: {d} soll geändert werden, existiert aber nicht')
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
            if ziel_eintrag(ziel):
                gueltig.append({'textstelle': v.get('textstelle', ''), 'eintrag': ziel})
            else:
                log.append(f'Verweis verworfen (Eintrag unbekannt): {v.get("textstelle")} → {ziel}')
        t, l2 = N.verlinken(t, d, idx, gueltig, almanach)
        a['text'] = t
        log += [f'{d}: {x}' for x in l2]
    return ergebnis, log
