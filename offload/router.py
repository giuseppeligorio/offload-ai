"""Router leggero: regole a parole chiave, poi classificatore. Nessuna memoria, nessuno strumento (RS-3.6, RS-3.7)."""

from __future__ import annotations

import re
from datetime import date
from enum import Enum
from typing import Protocol, TypedDict

from dateutil.relativedelta import relativedelta
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel

from .domande import Scambio, SottoGrafoDomande, si_riferisce_a_prima
from .llm import ModelloLocale, RispostaNonValida
from .modelli import Categoria, Interpretazione, Paragrafo, Risposta, Scadenza, Spesa, StatoScadenza, TipoScadenza
from .scadenze import SottoGrafoScadenze
from .testo import MESI, date_impossibili, importo_della_scadenza, in_euro, regola_da_testo, trova_date


class Intento(str, Enum):
    DOMANDA = "domanda"
    SCADENZA = "scadenza"
    ALTRO = "altro"


class Classificazione(BaseModel):
    intento: Intento


_SCADENZA = re.compile(r"\bricordam[ie]|\bricordar\w*\s+(?:di|che)|aggiungi(?:lo|la)?\s+(?:al|nel)\s+calendario"
                       r"|\b(?:crea|imposta|metti|aggiungi)\w*\s+(?:un\s+)?(?:promemoria|avviso|scadenza)|\bavvisami", re.I)
_ELENCO = re.compile(r"\b(?:quali|che|prossime|mostra\w*|elenca\w*|le mie)\b[^?]{0,30}\bscadenz[ae]\b"
                     r"|\bcosa (?:scade|ho in scadenza)|\bscadenze (?:del|di questo|della)\s+(?:mese|settimana)", re.I)
_NOME_MESE = rf"\b(?:a|ad|di|per|in)\s+(?P<mese>{'|'.join(MESI)})\b"
_QUESTO_MESE = r"(?:(?:del|di questo|questo|nel) mese|mese corrente|mese prossimo|prossimo mese)\b"
_PAGARE = r"(?:\bspes[ae]\b|\bpagamenti\b|\b(?:devo|dovr[oò]|da)\s+(?:ancora\s+)?pagare\b)"
_RIEMPITIVI = r"(?:\s+(?:ho|avr[oò]|ci sono|sono|previst[ei]|ancora|mi rest\w+|mi riman\w+|in tutto|in totale|da fare))*\s*"
_SPESE = re.compile(rf"{_PAGARE}[^?]{{0,30}}\b{_QUESTO_MESE}|{_PAGARE}{_RIEMPITIVI}{_NOME_MESE}"
                    rf"|(?:{_QUESTO_MESE}|{_NOME_MESE.replace('?P<mese>', '?:')})[^?]{{0,40}}{_PAGARE}\s*\??\s*$", re.I)
_MESE = re.compile(rf"{_NOME_MESE}(?:\s+(?P<anno>20\d\d))?", re.I)
_ELENCO_MESE = re.compile(rf"\bscadenze\s+{_NOME_MESE}", re.I)
_RIMANE = re.compile(r"\b(?:rest\w+|riman\w+|manc\w+|ancora|senza contare|esclus\w+|tranne|non conta\w+)\b", re.I)
_SEGUITO_MESE = re.compile(rf"^\s*(?:e|ed|invece|e invece)\b[^?]{{0,12}}(?:{_QUESTO_MESE}|{_NOME_MESE.replace('?P<mese>', '?:')})[^?]{{0,8}}\??\s*$", re.I)
_DOMANDA = re.compile(r"\?\s*$|^\s*(?:quant|qual|quand|chi|dove|come|cosa|che cosa|perch|entro quando|a quanto)", re.I)
_SALUTO = re.compile(r"^\s*(?:ciao|salve|buon\w*|grazie\w*|ok|va bene|perfetto|aiuto)\b[\s\w!.]{0,20}(?:,?\s*come (?:va|stai)\s*\??)?$", re.I)

FRASI = {Intento.DOMANDA: "Ho capito che vuoi un'informazione dai tuoi documenti.",
         Intento.SCADENZA: "Ho capito che vuoi creare un promemoria.",
         Intento.ALTRO: ""}


class Router:
    def __init__(self, modello: ModelloLocale):
        self.modello = modello

    @staticmethod
    def applica_regole(messaggio: str) -> Intento | None:
        if _SCADENZA.search(messaggio) or _ELENCO.search(messaggio) or _ELENCO_MESE.search(messaggio) or _SPESE.search(messaggio):
            return Intento.SCADENZA
        if _SALUTO.search(messaggio):
            return Intento.ALTRO
        return Intento.DOMANDA if _DOMANDA.search(messaggio) else None

    def classifica(self, messaggio: str) -> Intento:
        if intento := self.applica_regole(messaggio):
            return intento
        try:
            return self.modello.strutturato(Classificazione, [
                {"role": "system", "content": "Classifica il messaggio di un utente a un assistente per documenti personali. "
                 "domanda: cerca un'informazione nei documenti. scadenza: vuole creare o vedere un promemoria o una scadenza. "
                 "altro: saluti o richieste non pertinenti."},
                {"role": "user", "content": messaggio}]).intento
        except RispostaNonValida:
            return Intento.DOMANDA


class LetturaCalendario(Protocol):
    def scadenze(self, documento_id: str | None = None) -> list[Scadenza]: ...


class Stato(TypedDict, total=False):
    messaggio: str
    intento: Intento
    precedente: Scambio | None
    risposta: Risposta


class Assistente:
    """Grafo della chat: router e due percorsi. Le bozze restano nella risposta, non vengono salvate qui."""

    def __init__(self, router: Router, domande: SottoGrafoDomande, scadenze: SottoGrafoScadenze,
                 calendario: LetturaCalendario):
        self.router, self.domande, self.scadenze, self.calendario = router, domande, scadenze, calendario
        g = StateGraph(Stato)
        g.add_node("router", lambda s: {"intento": router.classifica(s["messaggio"])})
        g.add_node("domanda", lambda s: {"risposta": self._domanda(s["messaggio"], s.get("precedente"))})
        g.add_node("scadenza", lambda s: {"risposta": self._scadenza(s["messaggio"])})
        g.add_node("altro", lambda s: {"risposta": Risposta(trovata=True, testo=(
            "Posso rispondere a domande sui tuoi documenti e preparare promemoria. "
            "Per esempio: «Entro quando posso disdire la polizza?» oppure «Ricordami di pagare la rata il 5 marzo 2027»."))})
        g.add_edge(START, "router")
        g.add_conditional_edges("router", lambda s: s["intento"].value, ["domanda", "scadenza", "altro"])
        for nodo in ("domanda", "scadenza", "altro"):
            g.add_edge(nodo, END)
        self._grafo = g.compile()

    def rispondi(self, messaggio: str, precedente: Scambio | None = None) -> Risposta:
        """`precedente` serve solo alle domande che si riferiscono alla risposta di prima: il router non lo vede."""
        if precedente and precedente.risposta.spese and _SEGUITO_MESE.search(messaggio):
            r = self._spese(messaggio, date.today())
            r.intento = Intento.SCADENZA.value
            return r
        stato = self._grafo.invoke({"messaggio": messaggio, "precedente": precedente})
        r: Risposta = stato["risposta"]
        r.intento = stato["intento"].value
        r.interpretazione = r.interpretazione or FRASI[stato["intento"]]
        return r

    def _domanda(self, messaggio: str, precedente: Scambio | None) -> Risposta:
        if precedente is None or not si_riferisce_a_prima(messaggio):
            return self.domande.rispondi(messaggio)
        r = precedente.risposta
        citate = {s.id for s in r.scadenze} | {v.scadenza_id for v in r.spese}
        prove = [c.evidenza for c in r.citazioni] + [s.evidenza for s in self.calendario.scadenze() if s.id in citate]
        return self.domande.rispondi(messaggio, precedente, [e.paragrafo_id for e in prove if e.paragrafo_id])

    def _scadenza(self, messaggio: str) -> Risposta:
        if _SPESE.search(messaggio) and not _SCADENZA.search(messaggio):
            return self._spese(messaggio, date.today())
        if (_ELENCO.search(messaggio) or _ELENCO_MESE.search(messaggio)) and not _SCADENZA.search(messaggio):
            return self._elenco(messaggio)
        self.domande.segnala("Preparo il promemoria")
        p = Paragrafo(documento_id="", ordine=0, testo=messaggio, numero_pagina=0)
        trovate = [i for i in (self.scadenze.normalizza(x, messaggio) for x in self.scadenze.interpreta(messaggio)) if i]
        trovate = trovate or self._da_testo(messaggio)
        if trovate:
            bozze = [self.scadenze.costruisci(i, p, None, True) for i in trovate]
            return Risposta(trovata=True, scadenze=bozze, testo=(
                "Ho preparato una bozza. La trovi in «Da rivedere»: diventa un promemoria solo quando la confermi."))
        if sbagliate := date_impossibili(messaggio):
            return Risposta(trovata=False, testo=f"La data {sbagliate[0]} non esiste. Controllala e riscrivi il promemoria.")
        simili = self._cerca_esistenti(messaggio)
        if simili:
            return Risposta(trovata=True, scadenze=simili, testo="Ho trovato queste scadenze che potrebbero interessarti.")
        return Risposta(trovata=False, testo="Non ho capito la data del promemoria. Scrivila per intero, "
                                             "per esempio: «Ricordami di pagare la rata il 5 marzo 2027».")

    @staticmethod
    def _da_testo(messaggio: str) -> list[Interpretazione]:
        """Se il modello non ricava nulla ma la data è scritta, la legge il codice."""
        regola, date_scritte = regola_da_testo(messaggio), trova_date(messaggio)
        if not regola and len(set(date_scritte)) != 1:
            return []
        titolo = re.sub(r"\s+", " ", _SCADENZA.sub("", messaggio)).strip(" :,.")[:80]
        categoria = "pagamento" if re.search(r"pag|affitto|rata|bollett|canone", messaggio, re.I) else "altro"
        return [Interpretazione(tipo="RICORRENTE" if regola else "ASSOLUTA", categoria=categoria,
                                descrizione=(titolo[:1].upper() + titolo[1:]) or "Promemoria",
                                regola_ricorrenza=regola, data=None if regola else date_scritte[0])]

    def _attive(self) -> list[Scadenza]:
        stati = (StatoScadenza.PROPOSTA, StatoScadenza.CONFERMATA, StatoScadenza.IN_ATTESA_ANCORA)
        return [s for s in self.calendario.scadenze() if s.stato in stati]

    def _cerca_esistenti(self, messaggio: str) -> list[Scadenza]:
        parole = {w[:6] for w in re.findall(r"[a-zàèéìòù]{4,}", messaggio.lower())} - {"ricord", "promem", "calend", "aggiun"}
        return [s for s in self._attive() if parole & {w[:6] for w in re.findall(r"[a-zàèéìòù]{4,}", s.descrizione.lower())}][:5]

    def _elenco(self, messaggio: str) -> Risposta:
        oggi, m = date.today(), messaggio.lower()
        if (nome := _MESE.search(messaggio)) or re.search(r"mese prossimo|prossimo mese", m):
            primo = self._primo_del_mese(messaggio, oggi)
            if nome and not nome["anno"] and primo < oggi.replace(day=1):
                primo += relativedelta(years=1)  # si chiedono le scadenze che devono arrivare
            trovate = sorted((s.model_copy(update={"data_calcolata": g}) for s in self._attive() if s.data_calcolata
                              for g in self._nel_mese(s, primo, primo + relativedelta(day=31))), key=lambda s: s.data_calcolata)
            mese = f"{MESI[primo.month - 1]} {primo.year}"
            return Risposta(trovata=bool(trovate), scadenze=trovate, interpretazione="Ho capito che vuoi vedere le tue scadenze.", testo=(
                f"Per {mese} trovo {len(trovate)} scadenz{'a' if len(trovate) == 1 else 'e'}." if trovate else f"Non trovo scadenze per {mese}."))
        fine = (oggi + relativedelta(days=7) if "settimana" in m else
                oggi + relativedelta(day=31) if "mese" in m else oggi + relativedelta(months=6))
        trovate = [s for s in self._attive() if s.data_calcolata and oggi <= s.data_calcolata <= fine]
        testo = (f"Fino al {fine:%d/%m/%Y} trovo {len(trovate)} scadenz{'a' if len(trovate) == 1 else 'e'}."
                 if trovate else f"Non trovo scadenze fino al {fine:%d/%m/%Y}.")
        return Risposta(trovata=bool(trovate), testo=testo, scadenze=trovate,
                        interpretazione="Ho capito che vuoi vedere le tue scadenze.")

    def _nel_mese(self, s: Scadenza, primo: date, ultimo: date) -> list[date]:
        giorni = {s.data_calcolata}
        if s.tipo == TipoScadenza.RICORRENTE and s.stato == StatoScadenza.CONFERMATA:
            regola = s.regola_ricorrenza or ""
            nota = s.data or ("BYMONTHDAY" in regola and "INTERVAL" not in regola)
            serie = s if nota else s.model_copy(update={"data": s.data_calcolata})
            giorni |= set(self.scadenze.calcolatore.occorrenze(serie, primo, mesi=1))
        return sorted(g for g in giorni if primo <= g <= ultimo)

    @staticmethod
    def _primo_del_mese(messaggio: str, oggi: date) -> date:
        m = _MESE.search(messaggio)
        if not m:
            return oggi.replace(day=1) + relativedelta(months=int("prossimo" in messaggio.lower()))
        mese = MESI.index(m["mese"].lower()) + 1
        if m["anno"]:
            return date(int(m["anno"]), mese, 1)
        vicini = (date(oggi.year + passo, mese, 1) for passo in (-1, 0, 1))  # senza anno vale il mese più vicino a oggi
        return min(vicini, key=lambda d: abs((d.year - oggi.year) * 12 + d.month - oggi.month - 0.5))

    def _spese(self, messaggio: str, oggi: date) -> Risposta:
        """Tutti i pagamenti del mese, anche passati. Date e somme le calcola il codice, non il modello."""
        primo, rimane = self._primo_del_mese(messaggio, oggi), bool(_RIMANE.search(messaggio))
        ultimo, voci, passate = primo + relativedelta(day=31), [], []
        stati = (StatoScadenza.PROPOSTA, StatoScadenza.CONFERMATA, StatoScadenza.COMPLETATA)
        for s in self.calendario.scadenze():
            if s.categoria != Categoria.PAGAMENTO or s.stato not in stati or not s.data_calcolata:
                continue
            centesimi = importo_della_scadenza(s.evidenza.testo_blocco, s.data)
            for g in self._nel_mese(s, primo, ultimo):
                pagata = s.stato == StatoScadenza.COMPLETATA or oggi <= g < s.data_calcolata
                ignota = not pagata and g < oggi and g < s.data_calcolata  # rata precedente: l'app non sa se è stata pagata
                nota = ("già pagata" if pagata else "da rivedere" if s.stato == StatoScadenza.PROPOSTA else
                        "data già passata" if ignota else "scaduta, non segnata come fatta" if g < oggi else "")
                voce = Spesa(scadenza_id=s.id, descrizione=s.titolo_breve or s.descrizione, data=g, nota=nota,
                             importo=in_euro(centesimi) if centesimi is not None else None)
                if rimane and pagata:
                    continue
                (passate if rimane and ignota else voci).append((voce, centesimi))
        voci.sort(key=lambda v: v[0].data)
        testo = self._frase_spese(voci, f"{MESI[primo.month - 1]} {primo.year}", rimane)
        if passate:
            nomi = " e ".join(f"«{v.descrizione}» del {v.data:%d/%m/%Y}" + (f" ({v.importo} euro)" if v.importo else "") for v, _ in passate)
            testo += f" Non conto {nomi}: la data è già passata. Se non l'hai pagat{'a' if len(passate) == 1 else 'e'}, aggiungi anche {'quella' if len(passate) == 1 else 'quelle'}."
        return Risposta(trovata=bool(voci or passate), testo=testo, spese=[v for v, _ in voci],
                        interpretazione="Ho capito che vuoi vedere " + ("cosa ti resta da pagare." if rimane else "le spese del mese."))

    @staticmethod
    def _frase_spese(voci: list[tuple[Spesa, int | None]], mese: str, rimane: bool) -> str:
        n, senza, somma = len(voci), sum(c is None for _, c in voci), in_euro(sum(c or 0 for _, c in voci))
        if not n:
            return f"Per {mese} non ti resta niente da pagare." if rimane else f"Non trovo spese per {mese}."
        testo = f"Per {mese} " + (f"ti resta{'no' if n > 1 else ''} da pagare " if rimane else "trovo ") + f"{n} spes{'a' if n == 1 else 'e'}"
        if not senza:
            return testo + (f": {somma} euro." if n == 1 else f", in tutto {somma} euro.")
        if n == 1:
            return testo + ". Non leggo l'importo: aprila per vedere il testo."
        return testo + f". Di {'una' if senza == 1 else senza} non leggo l'importo" + (f": le altre fanno {somma} euro." if senza < n else ".")
