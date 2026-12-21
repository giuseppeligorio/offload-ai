"""Calcolo deterministico delle date (RS-5.6 - RS-5.12). Il modello non passa di qui."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from functools import lru_cache

import holidays
from dateutil.relativedelta import relativedelta
from dateutil.rrule import rrulestr

from .modelli import Direzione, Durata, Offset, Scadenza, TipoGiorni, TipoScadenza, Unita


@lru_cache(maxsize=64)
def _festivita(anno: int) -> frozenset[date]:
    return frozenset(holidays.country_holidays("IT", years=anno))


def e_lavorativo(giorno: date) -> bool:
    return giorno.weekday() < 5 and giorno not in _festivita(giorno.year)


def _it(giorno: date) -> str:
    return giorno.strftime("%d/%m/%Y")


def _quantita(valore: int, unita: Unita) -> str:
    singolari = {Unita.GIORNI: "giorno", Unita.MESI: "mese", Unita.ANNI: "anno"}
    return f"{valore} {singolari[unita] if valore == 1 else unita.value}"


class CalcolatoreDate:
    def aggiungi_giorni_lavorativi(self, giorno: date, n: int) -> date:
        passo = 1 if n >= 0 else -1
        restanti = abs(n)
        while restanti:
            giorno += timedelta(days=passo)
            if e_lavorativo(giorno):
                restanti -= 1
        return giorno

    def lavorativo_precedente(self, giorno: date) -> date:
        return self.aggiungi_giorni_lavorativi(giorno, -1)

    def applica(self, giorno: date, offset: Offset) -> date:
        segno = 1 if offset.direzione == Direzione.DOPO else -1
        n = segno * offset.valore
        if offset.unita == Unita.GIORNI:
            if offset.tipo_giorni == TipoGiorni.LAVORATIVI:
                return self.aggiungi_giorni_lavorativi(giorno, n)
            return giorno + timedelta(days=n)
        # relativedelta usa l'ultimo giorno del mese se quello risultante non esiste (RS-5.7)
        return giorno + relativedelta(**{"months" if offset.unita == Unita.MESI else "years": n})

    def calcola(self, s: Scadenza, oggi: date | None = None) -> date | None:
        """Data della scadenza, o None se manca un'informazione che solo l'utente può dare."""
        if s.tipo == TipoScadenza.ASSOLUTA:
            return s.data
        if s.tipo == TipoScadenza.RICORRENTE:
            prossime = self.occorrenze(s, oggi or date.today(), quante=1)
            return prossime[0] if prossime else None
        if s.ancora is None or s.ancora.data is None:
            return None
        if s.offset is None:
            return s.ancora.data
        return self.applica(s.ancora.data, s.offset)

    def occorrenze(self, s: Scadenza, da: date, mesi: int | None = None, quante: int | None = None) -> list[date]:
        """Date di una serie a partire da `da`. La prima data nota della serie fa da origine."""
        if not s.regola_ricorrenza:
            return []
        origine = s.data or (s.ancora.data if s.ancora else None) or da
        regola = rrulestr(s.regola_ricorrenza, dtstart=datetime.combine(origine, time()))
        fine = da + relativedelta(months=mesi) if mesi else da + relativedelta(years=5)
        date_serie: list[date] = []
        for istante in regola:
            if istante.date() > fine or (quante and len(date_serie) >= quante):
                break
            if istante.date() >= da:
                date_serie.append(istante.date())
        return date_serie

    def fine_rinnovo(self, s: Scadenza) -> date | None:
        """Fino a quando si rinnova il contratto se l'utente non disdice (RS-7.5)."""
        if s.tipo != TipoScadenza.RINNOVO_TACITO or not s.ancora or not s.ancora.data or not s.durata_rinnovo:
            return None
        d: Durata = s.durata_rinnovo
        return self.applica(s.ancora.data, Offset(valore=d.valore, unita=d.unita, direzione=Direzione.DOPO))

    def scadenza_da_durata(self, inizio: date, durata: Durata) -> date:
        """Un contratto di 4 anni dal 01/01/2024 scade il 31/12/2027."""
        fine = self.applica(inizio, Offset(valore=durata.valore, unita=durata.unita, direzione=Direzione.DOPO))
        return fine - timedelta(days=1)

    def spiega(self, s: Scadenza) -> str:
        """Il calcolo in forma leggibile, per esempio '31/12/2027 - 6 mesi = 30/06/2027'."""
        if s.tipo == TipoScadenza.ASSOLUTA:
            return "Data scritta nel documento"
        if s.tipo == TipoScadenza.RICORRENTE:
            return f"Regola {s.regola_ricorrenza}" if s.regola_ricorrenza else "Regola non riconosciuta"
        if not s.ancora:
            return "Manca la data di partenza"
        if not s.offset:
            return f"Data di: {s.ancora.nome}"
        segno = "+" if s.offset.direzione == Direzione.DOPO else "−"
        durata = _quantita(s.offset.valore, s.offset.unita)
        if s.offset.unita == Unita.GIORNI:
            tipo = s.offset.tipo_giorni.value
            durata += f" {tipo[:-1] + 'e' if s.offset.valore == 1 and tipo == 'solari' else tipo}"
        if s.ancora.data is None:
            return f"Data di {s.ancora.nome} {segno} {durata}"
        return f"{_it(s.ancora.data)} {segno} {durata} = {_it(self.applica(s.ancora.data, s.offset))}"
