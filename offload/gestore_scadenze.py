"""GestoreScadenze: unico componente che rende effettive le scadenze, dopo la conferma (RS-7.6, RS-7.7)."""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Callable
from datetime import date, datetime, time, timedelta, timezone

import icalendar
from dateutil.relativedelta import relativedelta

from .archivio import GestoreArchivio
from .calcolatore_date import CalcolatoreDate, e_lavorativo, regola_completa
from .modelli import (Categoria, Confidenza, Evidenza, Promemoria, Scadenza, StatoDocumento, StatoScadenza,
                      TipoScadenza)
from .scadenze import SottoGrafoScadenze

PREDEFINITI = {"disdetta": [60, 30, 14, 7, 1], "pagamento": [7, 1, 0], "adempimento": [14, 7, 2], "altro": [3]}
IMPOSTAZIONI = {"promemoria": PREDEFINITI, "ora_promemoria": 9, "silenzio_attivo": False, "silenzio_inizio": "22:00",
                "silenzio_fine": "08:00", "riepilogo_mattutino": False, "modalita_riservata": False,
                "minuti_blocco": 15}
MODIFICABILI = {"descrizione", "titolo_breve", "categoria", "data", "ancora", "offset", "durata_rinnovo",
                "regola_ricorrenza", "tipo", "condizione"}


class OperazioneNonValida(Exception):
    pass


def _controlla_giorno(giorno: date | None) -> None:
    if giorno and not 1900 <= giorno.year <= 2200:
        raise OperazioneNonValida("Controlla l'anno della data: non sembra giusto.")


def _controlla_impostazioni(valori: dict) -> None:
    """Un valore sbagliato bloccherebbe promemoria ed elenco: si rifiuta prima di salvarlo."""
    intero = lambda v, da, a: type(v) is int and da <= v <= a
    orario = lambda v: isinstance(v, str) and re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", v)
    si_no = lambda v: isinstance(v, bool)
    regole = {
        "ora_promemoria": (lambda v: intero(v, 0, 23), "L'ora dei promemoria va da 0 a 23."),
        "minuti_blocco": (lambda v: intero(v, 1, 240), "I minuti di inattività vanno da 1 a 240."),
        "silenzio_inizio": (orario, "Indica l'inizio delle ore di silenzio."),
        "silenzio_fine": (orario, "Indica la fine delle ore di silenzio."),
        "promemoria": (lambda v: isinstance(v, dict) and set(v) == set(PREDEFINITI) and all(
            isinstance(g, list) and all(intero(x, 0, 365) for x in g) for g in v.values()),
            "I giorni di anticipo sono numeri da 0 a 365, separati da una virgola."),
        "silenzio_attivo": (si_no, "Valore non valido."), "riepilogo_mattutino": (si_no, "Valore non valido."),
        "modalita_riservata": (si_no, "Valore non valido.")}
    for chiave, valore in valori.items():
        valido, messaggio = regole[chiave]
        if not valido(valore):
            raise OperazioneNonValida(messaggio)


class GestoreScadenze:
    def __init__(self, archivio: GestoreArchivio, sottografo: SottoGrafoScadenze,
                 orologio: Callable[[], datetime] = datetime.now):
        self.archivio, self.sottografo, self.orologio = archivio, sottografo, orologio
        self.calcolatore: CalcolatoreDate = sottografo.calcolatore

    def impostazioni(self) -> dict:
        return IMPOSTAZIONI | self.archivio.impostazioni()

    # --- revisione ---
    def fornisci_ancora(self, scadenza_id: str, giorno: date) -> Scadenza:
        s = self._modificabile(scadenza_id)
        if s.ancora is None:
            raise OperazioneNonValida("Questa scadenza non ha bisogno di una data di partenza.")
        _controlla_giorno(giorno)
        s.ancora.data = giorno
        self.sottografo.ricalcola(s, self.orologio().date())
        self.archivio.salva_scadenza(s)
        return s

    def modifica(self, scadenza_id: str, dati: dict) -> Scadenza:
        s = self.archivio.scadenza(scadenza_id)
        ignoti = set(dati) - MODIFICABILI
        if ignoti:
            raise OperazioneNonValida("Questi campi non si possono modificare: " + ", ".join(sorted(ignoti)))
        if "data" in dati and dati["data"] and s.tipo not in (TipoScadenza.ASSOLUTA, TipoScadenza.RICORRENTE):
            # L'utente indica direttamente il giorno: da qui in poi è una data assoluta.
            dati = {**dati, "tipo": "ASSOLUTA", "ancora": None, "offset": None}
        nuova = Scadenza.model_validate(s.model_dump() | dati)
        if not nuova.descrizione.strip():
            raise OperazioneNonValida("Scrivi una descrizione.")
        _controlla_giorno(nuova.data)
        _controlla_giorno(nuova.ancora and nuova.ancora.data)
        try:
            self.sottografo.ricalcola(nuova, self.orologio().date())
        except (OverflowError, ValueError) as errore:
            raise OperazioneNonValida("Con questi valori la data non si può calcolare.") from errore
        _controlla_giorno(nuova.data_calcolata)
        nuova.avvisi = [a for a in nuova.avvisi if a.startswith("Coerenza:")]
        if nuova.stato == StatoScadenza.CONFERMATA and not nuova.data_calcolata:
            raise OperazioneNonValida("Una scadenza confermata deve avere una data.")
        self.archivio.salva_scadenza(nuova)
        if nuova.stato == StatoScadenza.CONFERMATA:
            self._attiva(nuova)
        return nuova

    def _modificabile(self, scadenza_id: str) -> Scadenza:
        s = self.archivio.scadenza(scadenza_id)
        if s.stato not in (StatoScadenza.PROPOSTA, StatoScadenza.IN_ATTESA_ANCORA):
            raise OperazioneNonValida("La scadenza non è più da rivedere.")
        return s

    def conferma(self, scadenza_id: str) -> Scadenza:
        s = self._modificabile(scadenza_id)
        if s.data_calcolata is None:
            raise OperazioneNonValida("Prima di confermare indica la data mancante.")
        s.stato = StatoScadenza.CONFERMATA
        self.archivio.salva_scadenza(s)
        self._attiva(s)
        return s

    def scarta(self, scadenza_id: str) -> Scadenza:
        return self._disattiva(scadenza_id, StatoScadenza.SCARTATA)

    def annulla(self, scadenza_id: str) -> Scadenza:
        """Annulla l'ultima conferma, lo scarto o il completamento: la scheda torna da rivedere (RS-7.8)."""
        s = self._disattiva(scadenza_id, StatoScadenza.PROPOSTA)
        self.sottografo.ricalcola(s, self.orologio().date())
        self.archivio.salva_scadenza(s)
        return s

    def completa(self, scadenza_id: str, giorno: date | None = None) -> Scadenza:
        s = self.archivio.scadenza(scadenza_id)
        if s.stato != StatoScadenza.CONFERMATA:
            raise OperazioneNonValida("Si possono completare solo le scadenze confermate.")
        if s.tipo == TipoScadenza.RICORRENTE:
            fatta = giorno or s.data_calcolata
            prossima = self._successiva(s, fatta)
            if prossima:  # una serie prosegue con la data successiva
                s.data_calcolata = max(prossima, s.data_calcolata)
                self.archivio.salva_scadenza(s)
                self._attiva(s)
                return s
        return self._disattiva(scadenza_id, StatoScadenza.COMPLETATA)

    def _successiva(self, s: Scadenza, giorno: date) -> date | None:
        serie = s if s.data or (s.ancora and s.ancora.data) else s.model_copy(update={"data": giorno})
        prossime = self.calcolatore.occorrenze(serie, giorno + timedelta(days=1), quante=1)
        return prossime[0] if prossime else None

    def annulla_fatto(self, scadenza_id: str, giorno: date) -> Scadenza:
        """Una scadenza segnata come fatta per sbaglio torna tra le prossime, già confermata e con i suoi promemoria (RS-7.8).
        Se si ripete, torna alla data di prima."""
        s = self.archivio.scadenza(scadenza_id)
        if s.stato == StatoScadenza.COMPLETATA and s.data_calcolata == giorno:
            s.stato = StatoScadenza.CONFERMATA
        elif s.stato != StatoScadenza.CONFERMATA or s.tipo != TipoScadenza.RICORRENTE or self._successiva(s, giorno) != s.data_calcolata:
            raise OperazioneNonValida("Non si può più annullare: la scadenza è cambiata nel frattempo.")
        s.data_calcolata = giorno
        self.archivio.salva_scadenza(s)
        self._attiva(s)
        return s

    def _disattiva(self, scadenza_id: str, stato: StatoScadenza) -> Scadenza:
        s = self.archivio.scadenza(scadenza_id)
        s.stato = stato
        self.archivio.salva_scadenza(s)
        self.archivio.imposta_promemoria(s, [])
        self.archivio.registro.rimuovi(s.id)
        return s

    # --- promemoria (RS-9.3 - RS-9.5) ---
    def crea_promemoria(self, s: Scadenza) -> list[Promemoria]:
        imp, adesso = self.impostazioni(), self.orologio()
        giorni = imp["promemoria"].get(s.categoria.value, PREDEFINITI[s.categoria.value])
        ora = time(int(imp["ora_promemoria"]))
        eventi = [s.data_calcolata]
        if s.tipo == TipoScadenza.RICORRENTE:
            eventi = self.calcolatore.occorrenze(s, s.data_calcolata, mesi=12)
        promemoria = []
        for evento in eventi:
            istanti = {datetime.combine(evento - timedelta(days=g), ora) for g in giorni}
            if giorni and not e_lavorativo(evento):  # RS-5.11: anticipo al giorno lavorativo precedente
                istanti.add(datetime.combine(self.calcolatore.lavorativo_precedente(evento), ora))
            futuri = {i for i in istanti if i > adesso}
            if giorni and not futuri and evento >= adesso.date():
                futuri = {adesso + timedelta(minutes=1)}  # scadenza vicinissima: almeno un avviso
            promemoria += [Promemoria(scadenza_id=s.id, istante=i, data_evento=evento, categoria=s.categoria)
                           for i in sorted(futuri)]
        return promemoria

    def titolo_registro(self, s: Scadenza) -> str:
        if self.impostazioni()["modalita_riservata"]:
            return f"Scadenza #{int(s.id[:4], 16) % 1000}"
        return s.titolo_breve or s.descrizione

    def _attiva(self, s: Scadenza, sospesi: list[Promemoria] | None = None) -> None:
        nuovi = self.crea_promemoria(s)
        promemoria = sorted([*nuovi, *(p for p in sospesi or [] if p.istante not in {n.istante for n in nuovi})],
                            key=lambda p: (p.data_evento, p.istante))
        self.archivio.imposta_promemoria(s, nuovi)  # i sospesi stanno solo nel registro: così si riconoscono anche dopo
        self.archivio.registro.imposta(s.id, s.data_calcolata, self.titolo_registro(s), promemoria)

    def _rinnova(self, s: Scadenza) -> None:
        """Ricrea i promemoria senza perdere quelli rimandati con «Ricordamelo domani» o fermi per le ore di silenzio."""
        adesso, previsti = self.orologio(), {p.id: p.istante for p in self.archivio.promemoria(s.id)}
        sospesi = [Promemoria(scadenza_id=s.id, istante=i, data_evento=r["data_evento"], categoria=s.categoria)
                   for r in self.archivio.registro.in_attesa(s.id)
                   if (i := datetime.fromisoformat(r["istante"])) <= adesso or previsti.get(r["id"]) != i]
        self._attiva(s, sospesi)

    def aggiorna_impostazioni(self, valori: dict) -> dict:
        ignote = set(valori) - set(IMPOSTAZIONI)
        if ignote:
            raise OperazioneNonValida("Impostazione sconosciuta: " + ", ".join(sorted(ignote)))
        _controlla_impostazioni(valori)
        self.archivio.salva_impostazioni(valori)
        self.sincronizza_sentinella()
        if {"promemoria", "ora_promemoria", "modalita_riservata"} & set(valori):
            for s in self.archivio.scadenze():
                if s.stato == StatoScadenza.CONFERMATA:
                    self._rinnova(s)
        return self.impostazioni()

    def sincronizza_sentinella(self) -> None:
        imp = self.impostazioni()
        for chiave in ("silenzio_attivo", "silenzio_inizio", "silenzio_fine", "riepilogo_mattutino", "ora_promemoria"):
            self.archivio.registro.scrivi_stato(chiave, str(imp[chiave]))

    def allo_sblocco(self) -> None:
        """Applica i «Fatto» scelti dalle notifiche e prolunga le serie ricorrenti."""
        for azione in self.archivio.registro.preleva_azioni():
            try:
                self.completa(azione["scadenza_id"], date.fromisoformat(azione["data_evento"]))
            except (KeyError, OperazioneNonValida):
                continue
        limite = self.orologio().date() + relativedelta(months=3)
        for s in self.archivio.scadenze():
            if s.stato == StatoScadenza.CONFERMATA and s.tipo == TipoScadenza.RICORRENTE:
                promemoria = self.archivio.promemoria(s.id)
                if not promemoria or promemoria[-1].data_evento < limite:
                    self._rinnova(s)
        self.sincronizza_sentinella()

    # --- bollette periodiche (RS-8.2) ---
    def suggerisci_ricorrenza(self, documento_id: str) -> Scadenza | None:
        doc = self.archivio.documento(documento_id)
        if doc.tipo != "bolletta" or not doc.fornitore:
            return None
        gruppi: dict[str, list[tuple[date, Scadenza]]] = defaultdict(list)
        chiave = lambda f: re.sub(r"\W", "", f.lower())
        fornitori = {d.id: chiave(d.fornitore) for d in self.archivio.documenti()
                     if d.fornitore and d.stato == StatoDocumento.PRONTO}
        for s in self.archivio.scadenze():
            if s.tipo == TipoScadenza.RICORRENTE and fornitori.get(s.documento_id) == chiave(doc.fornitore):
                return None  # già proposta (o scartata): non si insiste
            if s.tipo == TipoScadenza.ASSOLUTA and s.categoria == Categoria.PAGAMENTO and s.data and s.documento_id in fornitori:
                gruppi[fornitori[s.documento_id]].append((s.data, s))
        per_documento = {s.documento_id: (d, s) for d, s in gruppi[chiave(doc.fornitore)]}
        serie = sorted(per_documento.values(), key=lambda x: x[0])
        if len(serie) < 3:
            return None
        distanze = [round((b[0] - a[0]).days / 30.44) for a, b in zip(serie, serie[1:])]
        mesi = distanze[-1]
        if mesi < 1 or any(d != mesi for d in distanze):
            return None
        ultima, origine = serie[-1]
        nome_periodo = {1: "mensili", 2: "bimestrali", 3: "trimestrali", 4: "quadrimestrali", 6: "semestrali",
                        12: "annuali"}.get(mesi, f"ogni {mesi} mesi")
        s = Scadenza(tipo=TipoScadenza.RICORRENTE, categoria=Categoria.PAGAMENTO, documento_id=documento_id,
                     descrizione=f"Bolletta {doc.fornitore}"[:120], data=ultima,
                     regola_ricorrenza="FREQ=MONTHLY" + (f";INTERVAL={mesi}" if mesi > 1 else ""),
                     confidenza=Confidenza.MEDIA, evidenza=Evidenza(**origine.evidenza.model_dump()),
                     note_calcolo=[f"Hai caricato {len(serie)} bollette {nome_periodo} di questo fornitore. "
                                   "Vuoi un promemoria ricorrente?"])
        prossime = self.calcolatore.occorrenze(s, max(ultima + timedelta(days=1), self.orologio().date()), quante=1)
        s.data_calcolata = prossime[0] if prossime else None
        self.archivio.salva_scadenza(s)
        return s

    def anteprima(self, s: Scadenza, mesi: int = 12) -> list[date]:
        if s.tipo != TipoScadenza.RICORRENTE or not s.data_calcolata:
            return [s.data_calcolata] if s.data_calcolata else []
        return self.calcolatore.occorrenze(s, s.data_calcolata, mesi=mesi)

    # --- esportazione (RS-11.2, RS-11.5) ---
    def esporta_ics(self, titoli_generici: bool = True) -> bytes:
        cal = icalendar.Calendar()
        cal.add("prodid", "-//Offload AI//Gruppo 57//IT")
        cal.add("version", "2.0")
        confermate = [s for s in self.archivio.scadenze() if s.stato == StatoScadenza.CONFERMATA]
        imp = self.impostazioni()
        for n, s in enumerate(confermate, start=1):
            titolo = f"Scadenza #{n}" if titoli_generici else (s.titolo_breve or s.descrizione)
            ev = icalendar.Event()
            ev.add("uid", f"{s.id}@offload.local")
            ev.add("dtstamp", datetime.now(timezone.utc))
            ev.add("summary", titolo)
            ev.add("dtstart", s.data_calcolata)
            ev.add("dtend", s.data_calcolata + timedelta(days=1))
            if s.tipo == TipoScadenza.RICORRENTE:
                ev.add("rrule", icalendar.vRecur.from_ical(regola_completa(
                    s.regola_ricorrenza, s.data or (s.ancora and s.ancora.data) or s.data_calcolata)))
            for g in imp["promemoria"][s.categoria.value]:
                allarme = icalendar.Alarm()
                allarme.add("action", "DISPLAY")
                allarme.add("description", titolo)
                allarme.add("trigger", timedelta(hours=int(imp["ora_promemoria"])) - timedelta(days=g))
                ev.add_component(allarme)
            cal.add_component(ev)
        return cal.to_ical()
