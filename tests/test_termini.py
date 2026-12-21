"""Regole sui termini difficili: giorno mancante, ricorrenze inventate, appuntamenti, intervalli letti male."""

from datetime import date

import pytest

from offload.modelli import Ancora, Documento, Interpretazione, Offset, Paragrafo
from offload.scadenze import Contesto, SottoGrafoScadenze, domanda_ancora
from offload.testo import regola_da_testo

G = SottoGrafoScadenze(None)
OGGI = date(2026, 12, 21)


def par(testo):
    return Paragrafo(documento_id="d", ordine=0, testo=testo, numero_pagina=1)


def ricorrente(testo, regola="FREQ=MONTHLY;BYMONTHDAY=1"):
    return G.normalizza(Interpretazione(tipo="RICORRENTE", categoria="pagamento", descrizione="Rata", regola_ricorrenza=regola), testo)


@pytest.mark.parametrize("testo", ["Si paga l'ultimo giorno di ogni mese.", "Addebito mensile, l'ultimo giorno del mese.",
                                   "Il canone mensile si versa a fine mese.", "Da pagare ogni mese entro la fine del mese."])
def test_ultimo_giorno_del_mese(testo):
    assert regola_da_testo(testo) == "FREQ=MONTHLY;BYMONTHDAY=-1"
    s = G.costruisci(ricorrente(testo), par(testo), "d", True, oggi=OGGI)
    assert s.data_calcolata == date(2026, 12, 31)


def test_ricorrenza_senza_giorno_chiede_la_data():
    testo = "Il servizio costa euro 13,99 al mese."
    s = G.costruisci(ricorrente(testo), par(testo), "d", True, oggi=OGGI)
    assert s.data_calcolata is None and s.stato == "in_attesa_ancora" and "in che giorno" in domanda_ancora(s)
    s.ancora.data = date(2027, 1, 18)
    G.ricalcola(s, OGGI)
    assert s.data_calcolata == date(2027, 1, 18) and s.stato == "proposta"


@pytest.mark.parametrize("testo", ["Si può versare tutto con la prima rata.", "La domanda di revisione non sospende i termini.",
                                   "Dal 01/05/2027 la quota passa da euro 5,00 a euro 6,00 al mese."])
def test_ricorrenze_inventate(testo):
    assert ricorrente(testo) is None


@pytest.mark.parametrize("testo, giorno, inizio", [
    ("Esame del sangue presso il laboratorio il 12/01/2027 alle ore 8:30.", date(2027, 1, 12), "Esame del sangue"),
    ("Gentile cliente. Il tecnico passerà a casa sua il 3 febbraio 2027.", date(2027, 2, 3), "Il tecnico passerà"),
    ("La riunione è fissata per il 20/01/2027 alle 18:00.", date(2027, 1, 20), "La riunione è fissata")])
def test_appuntamenti_ed_eventi(testo, giorno, inizio):
    (e,) = G.eventi(testo, OGGI)
    assert e.data == giorno and e.descrizione.startswith(inizio) and not e.descrizione.endswith((" il", " per"))


@pytest.mark.parametrize("testo", [
    "Il contratto avrà decorrenza dal 01/02/2027.", "Copertura dalle ore 24 del 09/02/2027 alle ore 24 del 09/02/2028.",
    "La visita si è svolta il 10/03/2026 alle ore 9:00.", "Data di emissione: 02/01/2027. Consumo: 17 metri cubi.",
    "Verona, 14/01/2027. Gentile signora,"])
def test_date_che_non_sono_eventi(testo):
    assert G.eventi(testo, OGGI) == []


def test_disdetta_di_un_appuntamento_con_data_nota():
    primo, secondo = par("Visita oculistica il 09/03/2027 alle ore 11:00."), par("In caso di impedimento disdire tre giorni prima dell'appuntamento.")
    i = Interpretazione(tipo="CONDIZIONATA", categoria="disdetta", descrizione="Disdire", condizione="impedimento",
                        ancora=Ancora(nome="appuntamento"), offset=Offset(valore=3, unita="giorni", direzione="prima"))
    s = G.costruisci(i, secondo, "d", True, Contesto([primo, secondo], G.calcolatore), OGGI)
    assert s.data_calcolata == date(2027, 3, 6)


def test_intervallo_scambiato_per_data_fissa():
    primo, secondo = par("Data del preventivo: 05/12/2026."), par("L'offerta resta valida per trenta giorni dalla data del preventivo.")
    i = G.normalizza(Interpretazione(tipo="ASSOLUTA", categoria="altro", descrizione="Offerta", data="2026-02-28"), secondo.testo)
    assert i.tipo == "RELATIVA"
    assert G.costruisci(i, secondo, "d", True, Contesto([primo, secondo], G.calcolatore), OGGI).data_calcolata == date(2027, 1, 4)
    # senza alcun intervallo scritto la data resta inventata e si scarta
    assert G.normalizza(Interpretazione(tipo="ASSOLUTA", categoria="altro", descrizione="x", data="2027-01-01"), "Il cliente firma il modulo.") is None


def test_rinnovo_scambiato_per_data_fissa():
    testo = "La tessera scade il 30/06/2027. Il rinnovo è automatico, salvo disdetta inviata almeno un mese prima."
    i = G.normalizza(Interpretazione(tipo="ASSOLUTA", categoria="disdetta", descrizione="Disdetta", ancora=Ancora(nome="scadenza"),
                                     offset=Offset(valore=1, unita="mesi", direzione="prima")), testo)
    s = G.costruisci(i, par(testo), "d", True, Contesto([par(testo)], G.calcolatore), OGGI)
    assert s.tipo == "RINNOVO_TACITO" and s.data_calcolata == date(2027, 5, 30)


class ModelloFinto:
    """Restituisce sempre le stesse interpretazioni."""

    def __init__(self, *voci):
        self.voci = list(voci)

    def strutturato(self, schema, messaggi, temperatura=0.0):
        return schema(scadenze=self.voci)


def test_un_evento_gia_trovato_dal_modello_non_si_ripete():
    giorno = date(date.today().year + 1, 3, 9)
    testo = f"L'assemblea si terrà il {giorno:%d/%m/%Y} alle ore 18:30."
    voce = Interpretazione(tipo="ASSOLUTA", categoria="adempimento", descrizione="Assemblea", data=giorno)
    doc = Documento(id="d", nome="a.pdf")
    assert len(SottoGrafoScadenze(ModelloFinto(voce)).estrai(doc, [par(testo)])) == 1
    (sola,) = SottoGrafoScadenze(ModelloFinto()).estrai(doc, [par(testo)])
    assert sola.data_calcolata == giorno and sola.confidenza == "media"


@pytest.mark.parametrize("domanda, trovata", [("A che ora chiude il nido Stella?", True), ("A che ora apre il nido Stella?", True),
                                              ("A che ora chiude la farmacia?", False), ("Chi dirige il nido Stella?", False)])
def test_orario_citato_solo_se_il_documento_ne_parla(domanda, trovata):
    import numpy as np

    from offload.domande import SottoGrafoDomande

    class Archivio:
        voci = [par("Le iscrizioni sono aperte."), par("L'orario va dalle 7:45 alle 17:15.")]

        def documenti(self):
            return [Documento(id="d", nome="Nido Stella.pdf")]

        def tutti_i_paragrafi(self):
            return self.voci

        def somiglianze(self, v):
            return {p.id: 0.6 for p in self.voci}

    class Modello:
        def vettori(self, testi):
            return [np.ones(3)] * len(testi)

        def strutturato(self, schema, messaggi, temperatura=0.0):
            return schema(risposta="", fonti=[], trovata=False)

    r = SottoGrafoDomande(Archivio(), Modello()).rispondi(domanda)
    assert r.trovata == trovata and ("17:15" in r.testo) == trovata and len(r.citazioni) == trovata


@pytest.mark.parametrize("testo, valore, informazione", [
    ("In caso di licenziamento la datrice deve dare un preavviso di 8 giorni.", 8, True),
    ("In caso di dimissioni il lavoratore deve dare quindici giorni di preavviso.", 15, True),
    ("La conduttrice può recedere per gravi motivi, dandone avviso al locatore con almeno 30 giorni di anticipo.", 30, True),
    ("Il cliente può recedere in qualsiasi momento con un preavviso di almeno 2 mesi.", 2, True),
    # qui il giorno da rispettare esiste, o è un termine che corre dopo un fatto
    ("Il contratto si rinnova tacitamente, salvo recesso con preavviso di 30 giorni.", 30, False),
    ("Il recesso va comunicato con un preavviso di 3 mesi rispetto alla scadenza del contratto.", 3, False),
    ("La disdetta va inviata con un preavviso di 30 giorni.", 30, False),
    ("Il cliente può recedere dal contratto entro 14 giorni dalla firma.", 14, False),
    ("In caso di sinistro l'assicurato deve avvisare la compagnia entro 3 giorni.", 3, False),
    ("In caso di licenziamento il preavviso è di 8 giorni. La liquidazione va chiesta entro 60 giorni dalla cessazione.", 60, False),
])
def test_preavviso_per_andarsene_non_e_una_scadenza(testo, valore, informazione):
    from offload.modelli import Ancora, Categoria, Direzione, Interpretazione, Offset, Unita
    from offload.scadenze import SottoGrafoScadenze
    i = Interpretazione(tipo="CONDIZIONATA", categoria=Categoria.DISDETTA, descrizione="Preavviso", ancora=Ancora(nome="evento"),
                        offset=Offset(valore=valore, unita=Unita.MESI if "mesi" in testo else Unita.GIORNI, direzione=Direzione.PRIMA))
    assert (SottoGrafoScadenze.normalizza(i, testo) is None) == informazione
