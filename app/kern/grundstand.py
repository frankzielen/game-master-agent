"""Grundstand: das Modell liest Regeln und Almanach-Karte einmal ein, die App speichert seinen Zustand.

Bei jeder Eingabe lädt die App diesen Zustand in Sekunden, statt alles neu einlesen zu lassen, und hängt nur an:
- einen Nachtrag zur Karte (Einträge, die seit dem Speichern neu sind oder sich geändert haben, rein mechanisch
  durch Vergleich der Karten) und
- die Eingabe der Spielleitung.

Neu eingelesen wird nur, wenn es jemand auslöst (nachts, am Ende einer Sitzung, auf Wunsch: auffrischen()),
oder automatisch, wenn Regeln, Modell oder Einstellungen sich geändert haben oder der Nachtrag zu groß wird.
Gespeichert wird im Arbeitsspeicher und auf Wunsch zusätzlich in einer Datei (ordner), mit einem Etikett
(Prüfwert über Modell, llama-cpp-Version, Kontextgröße, Chat-Vorlage, Regeln und Karte).
"""
import os, json, time, pickle, hashlib

MARKE = '\u0000GMA-EINGABE\u0000'
MAX_NACHTRAG = 2000   # Tokens; darüber wird automatisch neu eingelesen


class Grundstand:
    def __init__(self, llm, system, karte_mod, almanach, ordner=None, protokoll=None):
        self.llm, self.system, self.K, self.almanach = llm, system, karte_mod, almanach
        self.ordner, self.protokoll = ordner, protokoll or (lambda x: None)
        self.zustand = None      # (prefix_text, prefix_tokens, LlamaState)
        self.karte_text = None   # Karte, wie sie im gespeicherten Stand steht
        self.karte_stand = None  # {pfad: zeile} beim Speichern
        self.etikett = None
        self.dauer_einlesen = None

    # ---------- Etikett ----------
    def _etikett(self, karte_text):
        import llama_cpp
        llm = self.llm
        h = hashlib.sha256()
        for teil in (os.path.basename(getattr(llm, 'model_path', '') or ''), getattr(llama_cpp, '__version__', ''),
                     str(llm.n_ctx()), llm.metadata.get('tokenizer.chat_template', ''), self.system, karte_text):
            h.update(teil.encode('utf-8'))
            h.update(b'\x00')
        return h.hexdigest()[:24]

    def _datei(self, etikett):
        return os.path.join(self.ordner, f'grundstand-{etikett}.bin') if self.ordner else None

    # ---------- Aufbau ----------
    def systemtext(self, karte_text):
        """Inhalt der Systemnachricht: Regeln, Anleitung, Karte, oberste Ordnerebene. Fest, solange der Stand gilt."""
        from .agent import Almanach
        return self.system + '\n\n' + karte_text + '\n\n' + Almanach(self.almanach).ordner('')

    def auffrischen(self, grund='auf Wunsch'):
        """Liest Regeln und aktuelle Karte neu ein und speichert den Zustand."""
        from .agent import Fortsetzer
        vorl, zeilen = self.K.eintraege(self.almanach)
        karte_text = self.K.bauen(self.almanach)
        etikett = self._etikett(karte_text)
        llm = self.llm
        fs = getattr(llm, '_gma_fortsetzer', None) or Fortsetzer(llm)
        llm._gma_fortsetzer = fs
        prompt = fs.fmt(messages=[{'role': 'system', 'content': self.systemtext(karte_text)},
                                  {'role': 'user', 'content': MARKE}]).prompt
        prefix_text = prompt[:prompt.index(MARKE)]
        datei = self._datei(etikett)
        if datei and os.path.isfile(datei):
            t0 = time.time()
            with open(datei, 'rb') as f:
                gespeichert = pickle.load(f)
            self.zustand, self.karte_stand = gespeichert['zustand'], gespeichert['karte']
            self.karte_text = gespeichert['karte_text']
            self.etikett = etikett
            self.protokoll(f'      Grundstand aus Datei geladen ({os.path.getsize(datei) / 1e6:.0f} MB, {time.time() - t0:.1f} s)')
            return
        t0 = time.time()
        tokens = fs._tok(prefix_text)
        llm.reset()
        llm.eval(tokens)
        state = llm.save_state()
        self.dauer_einlesen = round(time.time() - t0, 1)
        self.zustand, self.karte_stand, self.etikett = (prefix_text, tokens, state), zeilen, etikett
        self.karte_text = karte_text
        fs.letzte = None
        groesse = getattr(state, 'llama_state_size', 0)
        self.protokoll(f'      Grundstand neu eingelesen ({grund}): {len(tokens)} Tokens in {self.dauer_einlesen} s, '
                       f'Zustand {groesse / 1e6:.0f} MB')
        if datei:
          try:
            os.makedirs(self.ordner, exist_ok=True)
            for alt in os.listdir(self.ordner):
                if alt.startswith('grundstand-') and alt.endswith('.bin'):
                    os.remove(os.path.join(self.ordner, alt))
            with open(datei, 'wb') as f:
                pickle.dump({'zustand': self.zustand, 'karte': zeilen, 'karte_text': karte_text, 'zeit': time.time()}, f)
            self.protokoll(f'      Grundstand gespeichert: {os.path.getsize(datei) / 1e6:.0f} MB')
          except Exception as ex:
            self.protokoll(f'      Grundstand nicht als Datei gespeichert ({type(ex).__name__}: {ex}), nur im Arbeitsspeicher')
            if os.path.isfile(datei):
                os.remove(datei)

    def vorbereiten(self):
        """Vor jeder Eingabe: Stand prüfen (sonst neu einlesen), Nachtrag bilden.
        Gibt (Systemtext des gespeicherten Stands, Nachtrag) zurück."""
        if self.zustand is None:
            self.auffrischen('erster Start')
        elif self.etikett and self._etikett(self.karte_text) != self.etikett:
            self.auffrischen('Regeln, Modell oder Einstellungen geändert')
        _, zeilen = self.K.eintraege(self.almanach)
        nachtrag = self.K.nachtrag(self.karte_stand, zeilen)
        if nachtrag and len(self.llm.tokenize(nachtrag.encode('utf-8'))) > MAX_NACHTRAG:
            self.auffrischen('Nachtrag zu groß')
            nachtrag = ''
        return self.systemtext(self.karte_text), nachtrag

    def laden(self):
        """Setzt das Modell auf den gespeicherten Stand zurück (Sekunden)."""
        prefix_text, tokens, state = self.zustand
        self.llm.load_state(state)
        return prefix_text, tokens
