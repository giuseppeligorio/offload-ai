"""Router leggero: regole a parole chiave, poi classificatore. Nessuna memoria, nessuno strumento (RS-3.6, RS-3.7)."""

from __future__ import annotations

import re
from datetime import date
from enum import Enum
from typing import Protocol, TypedDict

from dateutil.relativedelta import relativedelta
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel

from .domande import SottoGrafoDomande
from .llm import ModelloLocale, RispostaNonValida
from .modelli import Interpretazione, Paragrafo, Risposta, Scadenza, StatoScadenza
from .scadenze import SottoGrafoScadenze
from .testo import regola_da_testo, trova_date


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
        if _SCADENZA.search(messaggio) or _ELENCO.search(messaggio):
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
    risposta: Risposta


class Assistente:
    """Grafo della chat: router e due percorsi. Le bozze restano nella risposta, non vengono salvate qui."""

    def __init__(self, router: Router, domande: SottoGrafoDomande, scadenze: SottoGrafoScadenze,
                 calendario: LetturaCalendario):
        self.router, self.domande, self.scadenze, self.calendario = router, domande, scadenze, calendario
        g = StateGraph(Stato)
        g.add_node("router", lambda s: {"intento": router.classifica(s["messaggio"])})
        g.add_node("domanda", lambda s: {"risposta": domande.rispondi(s["messaggio"])})
        g.add_node("scadenza", lambda s: {"risposta": self._scadenza(s["messaggio"])})
        g.add_node("altro", lambda s: {"risposta": Risposta(trovata=True, testo=(
            "Posso rispondere a domande sui tuoi documenti e preparare promemoria. "
            "Per esempio: «Entro quando posso disdire la polizza?» oppure «Ricordami di pagare la rata il 5 marzo 2027»."))})
        g.add_edge(START, "router")
        g.add_conditional_edges("router", lambda s: s["intento"].value, ["domanda", "scadenza", "altro"])
        for nodo in ("domanda", "scadenza", "altro"):
            g.add_edge(nodo, END)
        self._grafo = g.compile()

    def rispondi(self, messaggio: str) -> Risposta:
        stato = self._grafo.invoke({"messaggio": messaggio})
        r: Risposta = stato["risposta"]
        r.intento = stato["intento"].value
        r.interpretazione = r.interpretazione or FRASI[stato["intento"]]
        return r

    def _scadenza(self, messaggio: str) -> Risposta:
        if _ELENCO.search(messaggio) and not _SCADENZA.search(messaggio):
            return self._elenco(messaggio)
        p = Paragrafo(documento_id="", ordine=0, testo=messaggio, numero_pagina=0)
        trovate = [i for i in (self.scadenze.normalizza(x, messaggio) for x in self.scadenze.interpreta(messaggio)) if i]
        trovate = trovate or self._da_testo(messaggio)
        if trovate:
            bozze = [self.scadenze.costruisci(i, p, None, True) for i in trovate]
            return Risposta(trovata=True, scadenze=bozze, testo=(
                "Ho preparato una bozza. La trovi in «Da rivedere»: diventa un promemoria solo quando la confermi."))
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
        fine = (oggi + relativedelta(days=7) if "settimana" in m else
                oggi + relativedelta(day=31) if "mese" in m else oggi + relativedelta(months=6))
        trovate = [s for s in self._attive() if s.data_calcolata and oggi <= s.data_calcolata <= fine]
        testo = (f"Fino al {fine:%d/%m/%Y} trovo {len(trovate)} scadenz{'a' if len(trovate) == 1 else 'e'}."
                 if trovate else f"Non trovo scadenze fino al {fine:%d/%m/%Y}.")
        return Risposta(trovata=bool(trovate), testo=testo, scadenze=trovate,
                        interpretazione="Ho capito che vuoi vedere le tue scadenze.")
