"""Classi del dominio.

Lo schema della scadenza è definito solo qui (RS-5.21): `Interpretazione` contiene
i campi che il modello linguistico può compilare, `Scadenza` la estende con quelli
gestiti dal codice. Da queste classi derivano sia la validazione sia lo schema JSON
usato per la decodifica vincolata.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from enum import Enum

from pydantic import BaseModel, Field


def nuovo_id() -> str:
    return uuid.uuid4().hex


class TipoScadenza(str, Enum):
    ASSOLUTA = "ASSOLUTA"
    RELATIVA = "RELATIVA"
    CONDIZIONATA = "CONDIZIONATA"
    RICORRENTE = "RICORRENTE"
    RINNOVO_TACITO = "RINNOVO_TACITO"


class StatoScadenza(str, Enum):
    PROPOSTA = "proposta"
    IN_ATTESA_ANCORA = "in_attesa_ancora"
    CONFERMATA = "confermata"
    SCARTATA = "scartata"
    COMPLETATA = "completata"


class Confidenza(str, Enum):
    ALTA = "alta"
    MEDIA = "media"
    BASSA = "bassa"


class StatoDocumento(str, Enum):
    IN_ELABORAZIONE = "in_elaborazione"
    PRONTO = "pronto"
    ERRORE = "errore"


class Categoria(str, Enum):
    DISDETTA = "disdetta"
    PAGAMENTO = "pagamento"
    ADEMPIMENTO = "adempimento"
    ALTRO = "altro"


class StatoPromemoria(str, Enum):
    DOVUTO = "dovuto"
    MOSTRATO = "mostrato"
    COMPLETATO = "completato"


class Unita(str, Enum):
    GIORNI = "giorni"
    MESI = "mesi"
    ANNI = "anni"


class Direzione(str, Enum):
    DOPO = "dopo"
    PRIMA = "prima"


class TipoGiorni(str, Enum):
    SOLARI = "solari"
    LAVORATIVI = "lavorativi"


class Ancora(BaseModel):
    nome: str = Field(description="Evento di partenza, per esempio 'ricezione' o 'scadenza contratto'")
    data: date | None = Field(default=None, description="Data dell'evento solo se scritta nel testo, altrimenti null")


class Offset(BaseModel):
    valore: int = Field(ge=0, le=3650)
    unita: Unita
    direzione: Direzione
    tipo_giorni: TipoGiorni = TipoGiorni.SOLARI


class Durata(BaseModel):
    valore: int = Field(ge=1, le=100)
    unita: Unita


class Interpretazione(BaseModel):
    """Quello che il modello linguistico può dire di una scadenza: mai calcoli."""

    tipo: TipoScadenza
    categoria: Categoria
    descrizione: str = Field(max_length=120, description="Testo breve, per esempio 'Disdetta polizza casa'")
    data: date | None = Field(default=None, description="Solo per ASSOLUTA: la data scritta nel testo")
    ancora: Ancora | None = None
    offset: Offset | None = None
    durata_rinnovo: Durata | None = Field(default=None, description="Solo per RINNOVO_TACITO: durata del rinnovo")
    regola_ricorrenza: str | None = Field(default=None, description="Solo per RICORRENTE: stringa RRULE")
    condizione: str | None = Field(default=None, description="Solo per CONDIZIONATA: testo della condizione")


class ListaInterpretazioni(BaseModel):
    scadenze: list[Interpretazione] = Field(max_length=4)


class Evidenza(BaseModel):
    paragrafo_id: str | None = None
    pagina: int
    testo_blocco: str
    ocr_confidenza: float | None = None


class Scadenza(Interpretazione):
    id: str = Field(default_factory=nuovo_id)
    documento_id: str | None = None
    data_calcolata: date | None = None
    evidenza: Evidenza
    stato: StatoScadenza = StatoScadenza.PROPOSTA
    confidenza: Confidenza = Confidenza.MEDIA
    avvisi: list[str] = Field(default_factory=list)
    note_calcolo: list[str] = Field(default_factory=list)
    titolo_breve: str | None = None


class Paragrafo(BaseModel):
    id: str = Field(default_factory=nuovo_id)
    documento_id: str
    ordine: int
    testo: str
    numero_pagina: int
    tipo: str = "testo"  # testo | titolo | tabella
    riquadro: list[float] | None = None  # x0, y0, x1, y1 come frazioni della pagina
    ocr_confidenza: float | None = None


class Documento(BaseModel):
    id: str = Field(default_factory=nuovo_id)
    nome: str
    tipo: str = "altro"  # contratto | bolletta | polizza | lettera | altro
    anno: int | None = None
    fornitore: str | None = None
    pagine: int = 0
    stato: StatoDocumento = StatoDocumento.IN_ELABORAZIONE
    errore: str | None = None
    avvisi: list[str] = Field(default_factory=list)
    caricato_il: datetime = Field(default_factory=datetime.now)


class Promemoria(BaseModel):
    id: str = Field(default_factory=nuovo_id)
    scadenza_id: str
    istante: datetime
    data_evento: date
    categoria: Categoria
    stato: StatoPromemoria = StatoPromemoria.DOVUTO


class Citazione(BaseModel):
    documento_id: str
    documento: str
    evidenza: Evidenza


class Spesa(BaseModel):
    """Una riga dell'elenco «Spese del mese»."""

    scadenza_id: str
    descrizione: str
    data: date
    importo: str | None = None  # come si legge: "148,00"
    nota: str = ""


class Risposta(BaseModel):
    testo: str
    trovata: bool
    citazioni: list[Citazione] = Field(default_factory=list)
    intento: str = "domanda"
    interpretazione: str = ""
    alternative: list[str] = Field(default_factory=list)
    scadenze: list[Scadenza] = Field(default_factory=list)
    spese: list[Spesa] = Field(default_factory=list)
