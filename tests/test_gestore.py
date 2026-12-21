from datetime import date, datetime

import icalendar
import numpy as np
import pytest

from offload.calcolatore_date import CalcolatoreDate
from offload.gestore_scadenze import GestoreScadenze, OperazioneNonValida
from offload.modelli import Paragrafo
from offload.scadenze import SottoGrafoScadenze, domanda_ancora


@pytest.fixture
def gestore(archivio):
    return GestoreScadenze(archivio, SottoGrafoScadenze(None), orologio=lambda: datetime(2026, 12, 21, 12))


def salva(archivio, s):
    archivio.salva_scadenza(s)
    return s


@pytest.mark.parametrize("categoria,evento,attesi", [
    ("disdetta", "2027-06-30", ["2027-05-01", "2027-05-31", "2027-06-16", "2027-06-23", "2027-06-29"]),
    ("pagamento", "2027-03-18", ["2027-03-11", "2027-03-17", "2027-03-18"]),
    ("adempimento", "2027-03-18", ["2027-03-04", "2027-03-11", "2027-03-16"]),
    ("altro", "2027-03-18", ["2027-03-15"]),
])
def test_promemoria_predefiniti(gestore, archivio, crea_scadenza, categoria, evento, attesi):
    s = salva(archivio, crea_scadenza(categoria=categoria, data=evento, data_calcolata=evento))
    assert archivio.promemoria(s.id) == []
    gestore.conferma(s.id)
    assert [p.istante.date().isoformat() for p in archivio.promemoria(s.id)] == attesi


def test_weekend_non_sposta_ma_anticipa(gestore, archivio, crea_scadenza):
    s = salva(archivio, crea_scadenza(data="2027-04-25", data_calcolata="2027-04-25"))  # domenica e festa
    gestore.conferma(s.id)
    assert archivio.scadenza(s.id).data_calcolata == date(2027, 4, 25)
    assert date(2027, 4, 23) in [p.istante.date() for p in archivio.promemoria(s.id)]


def test_ancora_fornita_dall_utente(gestore, archivio, crea_scadenza):
    s = salva(archivio, crea_scadenza(tipo="RELATIVA", ancora={"nome": "ricezione"}, stato="in_attesa_ancora",
                                      offset={"valore": 30, "unita": "giorni", "direzione": "dopo"}))
    assert domanda_ancora(s) == "Quando hai ricevuto questa lettera?"
    with pytest.raises(OperazioneNonValida):
        gestore.conferma(s.id)
    r = gestore.fornisci_ancora(s.id, date(2026, 11, 12))
    assert r.data_calcolata == date(2026, 12, 12) and r.stato == "proposta"
    assert gestore.calcolatore.spiega(r) == "12/11/2026 + 30 giorni solari = 12/12/2026"


def test_annulla_scarta_e_completa(gestore, archivio, crea_scadenza):
    s = salva(archivio, crea_scadenza(data="2027-03-18", data_calcolata="2027-03-18"))
    dovuti = lambda: archivio.registro.dovuti(datetime(2030, 1, 1))
    gestore.conferma(s.id)
    assert dovuti()
    assert gestore.annulla(s.id).stato == "proposta" and not dovuti() and archivio.promemoria(s.id) == []
    assert gestore.scarta(s.id).stato == "scartata"
    gestore.annulla(s.id)
    gestore.conferma(s.id)
    assert gestore.completa(s.id).stato == "completata" and not dovuti()


def test_modifica_di_una_confermata_aggiorna_i_promemoria(gestore, archivio, crea_scadenza):
    s = salva(archivio, crea_scadenza(categoria="altro", data="2027-03-18", data_calcolata="2027-03-18"))
    gestore.conferma(s.id)
    gestore.modifica(s.id, {"data": "2027-05-20"})
    assert [p.istante.date() for p in archivio.promemoria(s.id)] == [date(2027, 5, 17)]
    with pytest.raises(OperazioneNonValida):
        gestore.modifica(s.id, {"stato": "completata"})


def test_fatto_dalla_notifica_ad_archivio_bloccato(gestore, archivio, crea_scadenza):
    from tests.conftest import PASSPHRASE
    s = salva(archivio, crea_scadenza(data="2027-03-18", data_calcolata="2027-03-18"))
    gestore.conferma(s.id)
    archivio.blocca()
    archivio.registro.completa(s.id, "2027-03-18", datetime(2027, 3, 15, 9))
    archivio.sblocca(PASSPHRASE)
    gestore.allo_sblocco()
    assert archivio.scadenza(s.id).stato == "completata"


def _bolletta(archivio, crea_scadenza, n, scade, fornitore="Energia Chiara S.p.A."):
    doc = archivio.salva_documento(f"%PDF {fornitore} {n}".encode(), f"Luce {n}.pdf")
    doc.tipo, doc.fornitore = "bolletta", fornitore
    p = Paragrafo(documento_id=doc.id, ordine=0, testo="x", numero_pagina=1)
    s = crea_scadenza(documento_id=doc.id, categoria="pagamento", data=scade, data_calcolata=scade)
    archivio.salva_elaborazione(doc, [], [p], np.ones((1, 4)), [s])
    return doc


def test_tre_bollette_bimestrali(gestore, archivio, crea_scadenza):
    assert gestore.suggerisci_ricorrenza(_bolletta(archivio, crea_scadenza, 1, "2026-08-20").id) is None
    assert gestore.suggerisci_ricorrenza(_bolletta(archivio, crea_scadenza, 2, "2026-10-20", "ENERGIA CHIARA SPA").id) is None
    s = gestore.suggerisci_ricorrenza(_bolletta(archivio, crea_scadenza, 3, "2026-12-20").id)
    assert s.regola_ricorrenza == "FREQ=MONTHLY;INTERVAL=2" and s.stato == "proposta"
    assert archivio.registro.dovuti(datetime(2030, 1, 1)) == []  # nessuna serie attiva prima della conferma
    attese = ["2027-02-20", "2027-04-20", "2027-06-20", "2027-08-20", "2027-10-20", "2027-12-20", "2028-02-20"]
    assert [d.isoformat() for d in gestore.anteprima(s)] == attese
    gestore.conferma(s.id)
    assert archivio.registro.dovuti(datetime(2030, 1, 1))
    assert gestore.completa(s.id).data_calcolata == date(2027, 4, 20)
    assert gestore.suggerisci_ricorrenza(_bolletta(archivio, crea_scadenza, 4, "2027-02-20").id) is None


def test_ics_conforme(gestore, archivio, crea_scadenza):
    a = salva(archivio, crea_scadenza(descrizione="Disdetta; casa, Müller", categoria="disdetta", data="2027-06-30", data_calcolata="2027-06-30"))
    b = salva(archivio, crea_scadenza(tipo="RICORRENTE", categoria="pagamento", regola_ricorrenza="FREQ=MONTHLY;BYMONTHDAY=5", data_calcolata="2027-01-05"))
    salva(archivio, crea_scadenza(descrizione="mai confermata", data="2027-07-01", data_calcolata="2027-07-01"))
    gestore.conferma(a.id), gestore.conferma(b.id)
    dati = gestore.esporta_ics(titoli_generici=False)
    cal = icalendar.Calendar.from_ical(dati)
    eventi = cal.walk("VEVENT")
    assert cal["VERSION"] == "2.0" and cal["PRODID"] and len(eventi) == 2
    assert all(e["UID"] and e["DTSTAMP"] and e["DTSTART"] for e in eventi)
    per_uid = {str(e["UID"]).split("@")[0]: e for e in eventi}
    assert str(per_uid[a.id]["SUMMARY"]) == "Disdetta; casa, Müller"
    assert len(per_uid[a.id].walk("VALARM")) == 5
    assert per_uid[b.id]["RRULE"].to_ical() == b"FREQ=MONTHLY;BYMONTHDAY=5"
    assert all(len(r) <= 75 for r in dati.split(b"\r\n")) and b"\n" not in dati.replace(b"\r\n", b"")
    assert b"Disdetta" not in gestore.esporta_ics(titoli_generici=True)


@pytest.mark.parametrize("regola, prima, dopo", [("FREQ=MONTHLY;BYMONTHDAY=5", date(2027, 1, 5), date(2027, 2, 5)),
                                                 ("FREQ=MONTHLY", date(2027, 1, 7), date(2027, 2, 7))])
def test_annulla_fatto_di_una_ricorrente(gestore, archivio, crea_scadenza, regola, prima, dopo):
    s = salva(archivio, crea_scadenza(tipo="RICORRENTE", categoria="pagamento", regola_ricorrenza=regola,
                                      data=None, data_calcolata=prima.isoformat(), stato="confermata"))
    assert gestore.completa(s.id).data_calcolata == dopo
    with pytest.raises(OperazioneNonValida):
        gestore.annulla_fatto(s.id, date(2026, 12, 25))
    assert gestore.annulla_fatto(s.id, prima).data_calcolata == prima
    assert archivio.scadenza(s.id).stato == "confermata"


def test_ricorrenza_senza_giorno_si_completa_con_la_data(archivio, gestore, crea_scadenza):
    s = crea_scadenza(tipo="RICORRENTE", categoria="pagamento", regola_ricorrenza="FREQ=MONTHLY")
    gestore.sottografo.ricalcola(s, date(2026, 12, 21))
    archivio.salva_scadenza(s)
    assert s.stato == "in_attesa_ancora" and gestore.anteprima(s) == []
    giorno = date(2026, 12, 31)
    s = gestore.fornisci_ancora(s.id, giorno)
    assert s.stato == "proposta" and s.data_calcolata == giorno
    assert gestore.conferma(s.id).stato == "confermata" and len(gestore.anteprima(s)) >= 7


def test_annullare_fatta_la_riporta_tra_le_prossime(gestore, archivio, crea_scadenza):
    s = salva(archivio, crea_scadenza(categoria="pagamento", data="2027-03-18", data_calcolata="2027-03-18"))
    gestore.conferma(s.id)
    prima = [p.istante for p in archivio.promemoria(s.id)]
    assert gestore.completa(s.id).stato == "completata" and archivio.promemoria(s.id) == []
    with pytest.raises(OperazioneNonValida):
        gestore.annulla_fatto(s.id, date(2027, 3, 19))
    s = gestore.annulla_fatto(s.id, date(2027, 3, 18))
    assert (s.stato, s.data_calcolata) == ("confermata", date(2027, 3, 18))
    assert prima and [p.istante for p in archivio.promemoria(s.id)] == prima


def test_le_ricorrenze_del_31_non_saltano_i_mesi_corti(crea_scadenza):
    calc, da = CalcolatoreDate(), date(2027, 1, 1)
    serie = lambda regola, origine=None: [str(g) for g in calc.occorrenze(crea_scadenza(tipo="RICORRENTE", regola_ricorrenza=regola, data=origine), da, mesi=5)]
    assert serie("FREQ=MONTHLY;BYMONTHDAY=31") == ["2027-01-31", "2027-02-28", "2027-03-31", "2027-04-30", "2027-05-31"]
    assert serie("FREQ=MONTHLY;BYMONTHDAY=30")[1] == "2027-02-28"
    assert serie("FREQ=MONTHLY;INTERVAL=2", "2026-08-31") == ["2027-02-28", "2027-04-30"]
    assert serie("FREQ=YEARLY", "2024-02-29") == ["2027-02-28"]
    assert serie("FREQ=MONTHLY;BYMONTHDAY=5") == [f"2027-0{m}-05" for m in range(1, 6)]


@pytest.mark.parametrize("valori", [{"minuti_blocco": 0}, {"minuti_blocco": None}, {"ora_promemoria": 25}, {"ora_promemoria": "9"},
                                    {"silenzio_inizio": ""}, {"promemoria": {}}, {"silenzio_attivo": "no"}])
def test_impostazioni_sbagliate_rifiutate_senza_salvarle(archivio, valori):
    g = GestoreScadenze(archivio, SottoGrafoScadenze(None))
    prima = g.impostazioni()
    with pytest.raises(OperazioneNonValida):
        g.aggiorna_impostazioni(valori)
    assert g.impostazioni() == prima


def test_data_impossibile_rifiutata_senza_salvarla(archivio, crea_scadenza):
    g, s = GestoreScadenze(archivio, SottoGrafoScadenze(None)), crea_scadenza(data="2027-03-15", data_calcolata="2027-03-15")
    archivio.salva_scadenza(s)
    for dati in ({"data": "0001-01-01"}, {"data": "9999-12-31"}, {"descrizione": "  "}):
        with pytest.raises(OperazioneNonValida):
            g.modifica(s.id, dati)
    assert archivio.scadenza(s.id) == s


def test_cambiare_impostazioni_non_perde_i_promemoria_rimandati(archivio, crea_scadenza):
    adesso = [datetime(2027, 3, 1, 10)]
    g = GestoreScadenze(archivio, SottoGrafoScadenze(None), orologio=lambda: adesso[0])
    s = crea_scadenza(categoria="pagamento", data="2027-03-04", data_calcolata="2027-03-04")
    archivio.salva_scadenza(s)
    g.conferma(s.id)
    primo = archivio.registro.in_attesa(s.id)[0]
    archivio.registro.posticipa(primo["id"], datetime(2027, 3, 2, 10, 5))
    for ora in (10, 11, 11):  # anche più volte di seguito, senza doppioni
        g.aggiorna_impostazioni({"ora_promemoria": ora})
    istanti = [r["istante"] for r in archivio.registro.in_attesa(s.id)]
    assert istanti.count("2027-03-02T10:05:00") == 1, istanti
    assert len(istanti) == len(set(istanti))
