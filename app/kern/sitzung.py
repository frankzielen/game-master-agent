"""Eine Arbeitssitzung der App: Modell laden, Grundstand halten, Eingaben einordnen.

Einstellungen wie im Modelltest (Stufe neu), der auf dem Mac mit 32 GB 81 bis 86 % erreichte:
ganze AGENTS.md und README als Regeln, Almanach-Karte, Denkmodus vor der Einordnung, Hilfen, Temperatur 0.6.
"""
import os, json, time, threading
from . import agent as G, karte as K, grundstand as GS, namen as N

APP_HINWEIS = ('\n\nIn dieser App schreibst du keine Dateien und führst keine Skripte aus: Speichern, Links prüfen und '
               'Websites bauen übernimmt die App. Antworte auf Deutsch.')


def regeln(almanach):
    """Systemtext: Arbeitsanweisung (AGENTS.md), README und Systemprofil des Almanachs, unverändert."""
    def lies(n):
        p = os.path.join(almanach, n)
        return open(p, encoding='utf-8').read() if os.path.isfile(p) else ''
    try:
        system = json.load(open(os.path.join(almanach, 'einstellungen.json'), encoding='utf-8')).get('system') or ''
    except (OSError, ValueError):
        system = ''
    profil = lies(f'systeme/{system}/profil.md') if system and '/' not in system and '..' not in system else ''
    return ('Du bist der Assistent der Spielleitung für einen Rollenspiel-Almanach. Halte dich genau an diese '
            'Arbeitsanweisung (AGENTS.md):\n\n' + lies('AGENTS.md') + '\n\n===== README.md des Almanachs =====\n'
            + lies('README.md')
            + (f'\n\n===== Systemprofil (systeme/{system}/profil.md) =====\n' + profil if profil else '')
            + APP_HINWEIS)


def wiederholung(eingabe, vorschlag, kommentar):
    """Eingabe für einen neuen Versuch nach „Verwerfen“ oder für die Antwort auf eine Rückfrage."""
    return (f'{eingabe}\n\nDein vorheriger Vorschlag dazu (von der Spielleitung nicht übernommen):\n'
            + json.dumps(vorschlag, ensure_ascii=False, indent=1)
            + f'\n\nAnmerkung der Spielleitung dazu: {kommentar}\nBerücksichtige die Anmerkung und ordne neu ein.')


class Sitzung:
    def __init__(self, almanach, modellpfad, cache_ordner, n_ctx=49152, gpu_schichten=-1, temperatur=0.6,
                 protokoll=None):
        self.almanach = os.path.abspath(almanach)
        self.modellpfad, self.cache_ordner = modellpfad, cache_ordner
        self.n_ctx, self.gpu_schichten, self.temperatur = n_ctx, gpu_schichten, temperatur
        self.protokoll = protokoll or (lambda x: None)
        self.llm = self.gs = None
        self.sperre = threading.Lock()

    def laden(self):
        from llama_cpp import Llama
        t0 = time.time()
        self.llm = Llama(model_path=self.modellpfad, n_ctx=self.n_ctx, n_gpu_layers=self.gpu_schichten, verbose=False)
        self.protokoll(f'Modell geladen in {time.time() - t0:.0f} s')
        self.gs = GS.Grundstand(self.llm, regeln(self.almanach) + '\n\n' + G.ANLEITUNG, K, self.almanach,
                                ordner=self.cache_ordner, protokoll=lambda x: self.protokoll(x.strip()))
        with self.sperre:
            self.gs.vorbereiten()

    def _neu_regeln(self):
        """Regeln aus dem Almanach frisch lesen; geänderte Regeln machen den Grundstand ungültig (Etikett)."""
        self.gs.system = regeln(self.almanach) + '\n\n' + G.ANLEITUNG

    def einordnen(self, eingabe, schritt=None, halt=None, fortschritt=None):
        with self.sperre:
            self._neu_regeln()
            r = G.einordnen(self.llm, self.almanach, None, eingabe, self.n_ctx, temperatur=self.temperatur,
                            protokoll=schritt, denken=True, hilfen=True, grundstand=self.gs,
                            halt=halt, fortschritt=fortschritt)
            if r.get('ergebnis'):
                r['ergebnis'], r['nacharbeit'] = G.nacharbeiten(r['ergebnis'], self.almanach, N.index(self.almanach))
            return r

    def nachtrag_offen(self):
        if not self.gs or not self.gs.karte_stand:
            return False
        _, zeilen = K.eintraege(self.almanach)
        return bool(K.nachtrag(self.gs.karte_stand, zeilen))

    def neu_einlesen(self, grund='auf Wunsch'):
        with self.sperre:
            self._neu_regeln()
            self.gs.auffrischen(grund)
