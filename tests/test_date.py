import time
from datetime import date

import pytest

from offload.calcolatore_date import CalcolatoreDate, e_lavorativo
from offload.modelli import Durata, Offset

C = CalcolatoreDate()
D = date.fromisoformat


@pytest.mark.parametrize("partenza,valore,unita,direzione,atteso", [
    ("2027-05-31", 3, "mesi", "prima", "2027-02-28"),   # fine mese
    ("2028-05-31", 3, "mesi", "prima", "2028-02-29"),   # fine mese in anno bisestile
    ("2027-01-31", 1, "mesi", "dopo", "2027-02-28"),
    ("2028-02-29", 1, "anni", "dopo", "2029-02-28"),    # 29 febbraio
    ("2028-02-28", 1, "giorni", "dopo", "2028-02-29"),
    ("2027-12-31", 6, "mesi", "prima", "2027-06-30"),   # scenario 1
    ("2027-12-31", 3, "mesi", "prima", "2027-09-30"),
    ("2026-11-12", 30, "giorni", "dopo", "2026-12-12"),  # scenario 2: cade di sabato e non si sposta
    ("2026-12-20", 30, "giorni", "dopo", "2027-01-19"),
    ("2027-06-01", 0, "giorni", "dopo", "2027-06-01"),
])
def test_offset_solari(partenza, valore, unita, direzione, atteso):
    assert C.applica(D(partenza), Offset(valore=valore, unita=unita, direzione=direzione)) == D(atteso)


@pytest.mark.parametrize("partenza,n,atteso", [
    ("2026-12-24", 1, "2026-12-28"),   # Natale, Santo Stefano (sabato), domenica
    ("2026-12-31", 2, "2027-01-05"),   # Capodanno e fine settimana
    ("2027-01-05", 1, "2027-01-07"),   # Epifania
    ("2027-03-26", 1, "2027-03-30"),   # Pasquetta 2027 il 29 marzo
    ("2027-04-26", -1, "2027-04-23"),  # 25 aprile di domenica
    ("2027-06-01", 1, "2027-06-03"),   # 2 giugno
    ("2027-08-13", 1, "2027-08-16"),   # Ferragosto di domenica
    ("2027-05-10", 10, "2027-05-24"),
])
def test_giorni_lavorativi(partenza, n, atteso):
    assert C.aggiungi_giorni_lavorativi(D(partenza), n) == D(atteso)


def test_festivita_nazionali():
    for giorno in ("2027-01-01", "2027-01-06", "2027-03-29", "2027-06-02", "2027-11-01", "2027-12-08", "2026-12-25"):
        assert not e_lavorativo(D(giorno))
    # San Francesco è di nuovo festa nazionale dal 2026 (L. 151/2025)
    assert not e_lavorativo(D("2027-10-04"))
    assert e_lavorativo(D("2025-10-03"))


def test_rinnovo_tacito_due_date(crea_scadenza):
    s = crea_scadenza(tipo="RINNOVO_TACITO", ancora={"nome": "scadenza contratto", "data": "2027-12-31"},
                      offset={"valore": 6, "unita": "mesi", "direzione": "prima"},
                      durata_rinnovo={"valore": 4, "unita": "anni"})
    assert C.calcola(s) == D("2027-06-30")
    assert s.ancora.data == D("2027-12-31")
    assert C.fine_rinnovo(s) == D("2031-12-31")
    assert C.spiega(s) == "31/12/2027 − 6 mesi = 30/06/2027"


def test_scadenza_da_durata():
    assert C.scadenza_da_durata(D("2024-01-01"), Durata(valore=4, unita="anni")) == D("2027-12-31")
    assert C.scadenza_da_durata(D("2026-03-15"), Durata(valore=18, unita="mesi")) == D("2027-09-14")


def test_ancora_mancante_non_inventata(crea_scadenza):
    s = crea_scadenza(tipo="RELATIVA", ancora={"nome": "ricezione"},
                      offset={"valore": 30, "unita": "giorni", "direzione": "dopo"})
    assert C.calcola(s) is None
    assert C.spiega(s) == "Data di ricezione + 30 giorni solari"


@pytest.mark.parametrize("regola,origine,da,attese", [
    ("FREQ=MONTHLY;BYMONTHDAY=5", None, "2026-12-21", ["2027-01-05", "2027-02-05", "2027-03-05"]),
    ("FREQ=MONTHLY;INTERVAL=2;BYMONTHDAY=20", "2026-10-20", "2026-12-21", ["2027-02-20", "2027-04-20", "2027-06-20"]),
    ("FREQ=YEARLY", "2025-03-01", "2026-12-21", ["2027-03-01", "2028-03-01", "2029-03-01"]),
    ("FREQ=MONTHLY;BYMONTHDAY=-1", None, "2028-01-31", ["2028-01-31", "2028-02-29", "2028-03-31"]),
])
def test_ricorrenze(crea_scadenza, regola, origine, da, attese):
    s = crea_scadenza(tipo="RICORRENTE", regola_ricorrenza=regola, data=origine)
    assert C.occorrenze(s, D(da), quante=3) == [D(a) for a in attese]
    assert C.calcola(s, oggi=D(da)) == D(attese[0])


def test_tempo_di_calcolo(crea_scadenza):
    s = crea_scadenza(tipo="RELATIVA", ancora={"nome": "ricezione", "data": "2026-12-01"},
                      offset={"valore": 60, "unita": "giorni", "direzione": "dopo", "tipo_giorni": "lavorativi"})
    tempi = []
    for _ in range(200):
        inizio = time.perf_counter()
        C.calcola(s)
        tempi.append(time.perf_counter() - inizio)
    assert sorted(tempi)[190] < 0.1


@pytest.mark.parametrize("regola, frase", [
    ("FREQ=MONTHLY;BYMONTHDAY=5", "Si ripete ogni mese, il giorno 5"),
    ("FREQ=MONTHLY;INTERVAL=2;BYMONTHDAY=20", "Si ripete ogni 2 mesi, il giorno 20"),
    ("FREQ=MONTHLY;BYMONTHDAY=-1", "Si ripete ogni mese, l'ultimo giorno del mese"),
    ("FREQ=YEARLY;BYMONTH=6;BYMONTHDAY=16", "Si ripete ogni anno, il 16 giugno"),
    ("FREQ=YEARLY;BYMONTH=2;BYMONTHDAY=-1", "Si ripete ogni anno, l'ultimo giorno di febbraio"),
    ("FREQ=WEEKLY;BYDAY=MO,TH", "Si ripete ogni settimana, di lunedì e giovedì"),
    ("FREQ=MONTHLY;BYSETPOS=1;BYDAY=MO", "Si ripete, come scritto nel documento"),
    ("boh", "Si ripete, come scritto nel documento"), (None, "Si ripete, come scritto nel documento")])
def test_regola_senza_sigle(regola, frase):
    from offload.calcolatore_date import regola_in_parole
    assert regola_in_parole(regola) == frase
