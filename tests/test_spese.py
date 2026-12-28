"""«Spese del mese»: importi e date vengono dal codice, senza chiamate al modello."""

from datetime import date
from types import SimpleNamespace

import pytest
from dateutil.relativedelta import relativedelta

from offload.calcolatore_date import CalcolatoreDate
from offload.modelli import Evidenza
from offload.router import Assistente, Intento, Router
from offload.testo import MESI, date_impossibili, importo_della_scadenza, in_euro

OGGI = date(2026, 12, 21)


@pytest.mark.parametrize("testo, giorno, atteso", [
    ("Il premio annuo è di euro 296,00, diviso in due rate uguali. La seconda rata di euro 148,00 deve essere pagata\nentro il 31/12/2026.", date(2026, 12, 31), 14800),
    ("Totale da pagare: euro 96,40. Il pagamento va effettuato entro il 12/01/2027.", date(2027, 1, 12), 9640),
    ("Il canone è di euro 720,00 al mese, da pagare con bonifico entro il giorno 5 di ogni mese.", None, 72000),
    ("Il canone annuo è fissato in euro 6.600,00, da versare in dodici rate uguali di euro 550,00\nciascuna, entro il giorno 10 di ogni mese.", None, 55000),
    ("Il corso costa 1.200 euro. Il saldo di 240 € va versato entro il 18/01/2027.", date(2027, 1, 18), 24000),
    ("Pagare euro 50,00 o euro 80,00 entro il 18/01/2027.", date(2027, 1, 18), None),
    ("Il pagamento scade il 18/01/2027. In caso di ritardo si applica una penale di euro 30,00.", date(2027, 1, 18), None),
    ("Il pagamento scade il 18/01/2027.", date(2027, 1, 18), None)])
def test_importo(testo, giorno, atteso):
    assert importo_della_scadenza(testo, giorno) == atteso


def test_in_euro():
    assert [in_euro(c) for c in (5, 14800, 123456789)] == ["0,05", "148,00", "1.234.567,89"]


@pytest.mark.parametrize("testo, atteso", [
    ("Quali spese ho questo mese?", Intento.SCADENZA), ("spese del mese", Intento.SCADENZA),
    ("Quanto devo pagare questo mese?", Intento.SCADENZA),
    ("senza contare i pagamenti già fatti, cosa mi rimane da pagare a dicembre?", Intento.SCADENZA),
    ("A gennaio cosa devo pagare?", Intento.SCADENZA), ("che pagamenti ho a gennaio 2027?", Intento.SCADENZA),
    ("ma questo pagamento non deve essere fatto a gennaio?", Intento.DOMANDA),
    ("Quanto devo pagare a Lume Energia?", Intento.DOMANDA), ("Quanto devo pagare per il tetto?", Intento.DOMANDA), ("Quanto devo pagare?", Intento.DOMANDA),
    ("Quanto sono le spese condominiali al mese?", Intento.DOMANDA), ("Chi paga le spese di riparazione?", Intento.DOMANDA)])
def test_percorso(testo, atteso):
    assert Router.applica_regole(testo) == atteso


def _assistente(*scadenze):
    a = Assistente.__new__(Assistente)
    a.scadenze = SimpleNamespace(calcolatore=CalcolatoreDate())
    a.calendario = SimpleNamespace(scadenze=lambda: list(scadenze))
    return a


def _testo(t):
    return Evidenza(pagina=1, testo_blocco=t)


def test_spese_del_mese(crea_scadenza):
    canone = crea_scadenza(tipo="RICORRENTE", categoria="pagamento", descrizione="Canone", stato="confermata", data_calcolata="2027-01-05",
                           regola_ricorrenza="FREQ=MONTHLY;BYMONTHDAY=5", evidenza=_testo("Il canone è di euro 720,00, il giorno 5 di ogni mese."))
    rata = crea_scadenza(categoria="pagamento", descrizione="Rata", data="2026-12-31", data_calcolata="2026-12-31",
                         evidenza=_testo("La rata di euro 148,50 va pagata entro il 31/12/2026."))
    disdetta = crea_scadenza(categoria="disdetta", data="2026-12-30", data_calcolata="2026-12-30", stato="confermata")
    fuori = crea_scadenza(categoria="pagamento", data="2027-01-12", data_calcolata="2027-01-12", stato="confermata")
    scartata = crea_scadenza(categoria="pagamento", data="2026-12-29", data_calcolata="2026-12-29", stato="scartata")
    r = _assistente(rata, canone, disdetta, fuori, scartata)._spese("Quali spese ho questo mese?", OGGI)
    assert [(v.descrizione, v.data, v.importo, v.nota) for v in r.spese] == [
        ("Canone", date(2026, 12, 5), "720,00", "data già passata"), ("Rata", date(2026, 12, 31), "148,50", "da rivedere")]
    assert r.testo == "Per dicembre 2026 trovo 2 spese, in tutto 868,50 euro."


def test_spesa_segnata_come_fatta_e_senza_importo(crea_scadenza):
    fatta = crea_scadenza(tipo="RICORRENTE", categoria="pagamento", stato="confermata", data_calcolata="2027-01-28",
                          regola_ricorrenza="FREQ=MONTHLY;BYMONTHDAY=28", evidenza=_testo("Euro 10,00 il giorno 28 di ogni mese."))
    muta = crea_scadenza(categoria="pagamento", data="2026-12-30", data_calcolata="2026-12-30", stato="completata")
    r = _assistente(fatta, muta)._spese("Quali spese ho questo mese?", OGGI)
    assert [v.nota for v in r.spese] == ["già pagata", "già pagata"]
    assert r.testo == "Per dicembre 2026 trovo 2 spese. Di una non leggo l'importo: le altre fanno 10,00 euro."


def test_nessuna_spesa():
    r = _assistente()._spese("spese del mese prossimo", OGGI)
    assert not r.trovata and r.testo == "Non trovo spese per gennaio 2027."


def test_cosa_resta_da_pagare(crea_scadenza):
    canone = crea_scadenza(tipo="RICORRENTE", categoria="pagamento", descrizione="Canone", stato="confermata", data_calcolata="2027-01-05",
                           regola_ricorrenza="FREQ=MONTHLY;BYMONTHDAY=5", evidenza=_testo("Il canone è di euro 720,00, il giorno 5 di ogni mese."))
    rata = crea_scadenza(categoria="pagamento", descrizione="Rata", data="2026-12-31", data_calcolata="2026-12-31", stato="confermata",
                         evidenza=_testo("La rata di euro 148,00 va pagata entro il 31/12/2026."))
    scaduta = crea_scadenza(categoria="pagamento", descrizione="Tassa", data="2026-12-10", data_calcolata="2026-12-10", stato="confermata")
    pagata = crea_scadenza(categoria="pagamento", data="2026-12-15", data_calcolata="2026-12-15", stato="completata")
    domanda = "senza contare i pagamenti già fatti, cosa mi rimane da pagare a dicembre?"
    r = _assistente(canone, rata, pagata)._spese(domanda, OGGI)
    assert [v.descrizione for v in r.spese] == ["Rata"]
    assert r.testo == ("Per dicembre 2026 ti resta da pagare 1 spesa: 148,00 euro. Non conto «Canone» del 05/12/2026 (720,00 euro): "
                       "la data è già passata. Se non l'hai pagata, aggiungi anche quella.")
    assert [v.nota for v in _assistente(scaduta)._spese(domanda, OGGI).spese] == ["scaduta, non segnata come fatta"]
    assert "niente da pagare" in _assistente(pagata)._spese(domanda, OGGI).testo


@pytest.mark.parametrize("testo, mese", [("spese di gennaio", "2027-01-01"), ("spese di novembre", "2026-11-01"), ("spese di giugno", "2027-06-01"),
                                         ("pagamenti di marzo 2028", "2028-03-01"), ("spese del mese", "2026-12-01"), ("spese del mese prossimo", "2027-01-01")])
def test_mese_richiesto(testo, mese):
    assert Assistente._primo_del_mese(testo, OGGI) == date.fromisoformat(mese)


@pytest.mark.parametrize("testo, atteso", [
    ("ma questo pagamento non deve essere fatto a gennaio?", True), ("E chi paga la caldaia?", True), ("Sei sicuro?", True),
    ("Quanto è il deposito?", False), ("Cosa scade questa settimana?", False), ("Entro quando posso disdire la polizza?", False),
    ("entro quando devo pagarla", True), ("Come posso disdirlo?", True), ("dove la pago?", True), ("Quando la devo pagare?", True),
    ("come faccio a farlo?", True), ("Qual è il termine per pagarla?", True), ("L'ho già pagata?", True), ("Posso pagarla con la carta?", True),
    ("La polizza casa posso disdirla prima?", False), ("Se perdo il telecomando devo pagarlo?", False), ("Quando scade la garanzia?", False),
    ("A quanto ammonta la paga?", False), ("Con chi devo parlare per la caldaia?", False), ("Nell'appartamento posso affittarlo?", False)])
def test_riferimento_alla_risposta_di_prima(testo, atteso):
    from offload.domande import si_riferisce_a_prima
    assert si_riferisce_a_prima(testo) is atteso


def test_le_scadenze_di_un_mese_sono_solo_di_quel_mese(crea_scadenza):
    oggi = date.today()
    prossimo = oggi.replace(day=1) + relativedelta(months=1)
    dentro, fuori = (crea_scadenza(data=g, data_calcolata=g) for g in (prossimo.replace(day=10), prossimo + relativedelta(months=1)))
    mensile = crea_scadenza(tipo="RICORRENTE", regola_ricorrenza="FREQ=MONTHLY;BYMONTHDAY=31", data_calcolata=oggi + relativedelta(day=31), stato="confermata")
    a = _assistente(dentro, fuori, mensile)
    for domanda in (f"che scadenze ho a {MESI[prossimo.month - 1]}?", f"scadenze di {MESI[prossimo.month - 1]}", "quali scadenze ho il mese prossimo?"):
        assert Router.applica_regole(domanda) == Intento.SCADENZA
        r = a._elenco(domanda)
        assert [s.data_calcolata for s in r.scadenze] == [prossimo.replace(day=10), prossimo + relativedelta(day=31)], domanda
        assert f"{MESI[prossimo.month - 1]} {prossimo.year}" in r.testo


def test_date_che_non_esistono():
    assert date_impossibili("Entro il 30/02/2027, il 31 aprile 2027 e il 29/02/2028.") == ["30/02/2027", "31 aprile 2027"]
    assert date_impossibili("Articolo 1.50.20, telefono 31-04-55, 45/12/2027") == []
