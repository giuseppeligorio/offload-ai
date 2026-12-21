from datetime import date, datetime, timedelta

import pytest

from offload.modelli import Promemoria
from offload.registro import Registro
from offload.sentinella import ServizioSentinella


class Orologio:
    def __init__(self, iso):
        self.ora = datetime.fromisoformat(iso)

    def __call__(self):
        return self.ora

    def avanza(self, **k):
        self.ora += timedelta(**k)


@pytest.fixture
def banco(tmp_path):
    registro, orologio, mostrate = Registro(tmp_path), Orologio("2026-12-18T17:00:00"), []
    return registro, orologio, mostrate, ServizioSentinella(registro, mostrate.append, orologio)


def aggiungi(registro, id_, evento, istante, titolo=None):
    p = Promemoria(scadenza_id=id_, istante=istante, data_evento=evento, categoria="pagamento")
    registro.imposta(id_, date.fromisoformat(evento), titolo or id_, [p])
    return p


def test_puntualita_e_nessun_doppione(banco):
    registro, orologio, mostrate, s = banco
    aggiungi(registro, "luce", "2026-12-25", "2026-12-18T17:05:00", "Bolletta luce")
    primo = None
    for _ in range(40):  # un controllo ogni 30 secondi
        s.controlla_promemoria()
        if mostrate and primo is None:
            primo = orologio.ora
        orologio.avanza(seconds=30)
    assert len(mostrate) == 1 and mostrate[0].titolo == "Bolletta luce"
    assert "tra 7 giorni" in mostrate[0].testo
    assert timedelta(0) <= primo - datetime(2026, 12, 18, 17, 5) <= timedelta(seconds=60)


def test_recupero_da_venerdi_a_martedi(banco):
    """Scenario 6: una sola notifica con ciò che è scaduto e ciò che sta per scadere."""
    registro, orologio, mostrate, s = banco
    aggiungi(registro, "gas", "2026-12-20", "2026-12-19T09:00:00", "Bolletta gas")
    aggiungi(registro, "luce", "2026-12-23", "2026-12-21T09:00:00", "Bolletta luce")
    aggiungi(registro, "corso", "2026-12-28", "2026-12-26T09:00:00", "Saldo corso")
    s.controlla_promemoria()
    assert mostrate == []
    orologio.ora = datetime(2026, 12, 22, 8, 30)
    s.controlla_promemoria()
    assert len(mostrate) == 1
    n = mostrate[0]
    assert "1 scadenza superata" in n.titolo and "2 in arrivo" in n.titolo
    assert [r.split(":")[0] for r in n.testo.split("\n")] == ["Bolletta gas", "Bolletta luce", "Saldo corso"]
    orologio.avanza(seconds=30)
    s.controlla_promemoria()
    assert len(mostrate) == 1  # niente doppioni dopo il recupero
    orologio.ora = datetime(2026, 12, 22, 8, 32)
    ServizioSentinella(registro, mostrate.append, orologio).controlla_promemoria()  # riavvio del servizio
    assert len(mostrate) == 1


def test_ore_di_silenzio(banco):
    registro, orologio, mostrate, s = banco
    for k, v in (("silenzio_attivo", "True"), ("silenzio_inizio", "22:00"), ("silenzio_fine", "08:00")):
        registro.scrivi_stato(k, v)
    aggiungi(registro, "x", "2026-12-20", "2026-12-18T23:00:00")
    orologio.ora = datetime(2026, 12, 18, 21, 59)
    while orologio.ora < datetime(2026, 12, 19, 7, 59):
        s.controlla_promemoria()
        orologio.avanza(minutes=1)
    assert mostrate == []
    orologio.ora = datetime(2026, 12, 19, 8, 0)
    s.controlla_promemoria()
    assert len(mostrate) == 1


def test_recupero_durante_il_silenzio_non_si_perde(banco):
    registro, orologio, mostrate, s = banco
    for k, v in (("silenzio_attivo", "True"), ("silenzio_inizio", "22:00"), ("silenzio_fine", "08:00")):
        registro.scrivi_stato(k, v)
    s.controlla_promemoria()
    aggiungi(registro, "a", "2026-12-21", "2026-12-20T09:00:00")
    aggiungi(registro, "b", "2026-12-22", "2026-12-20T09:00:00")
    orologio.ora = datetime(2026, 12, 21, 23, 0)
    s.controlla_promemoria()
    assert mostrate == []
    for _ in range(9 * 60 + 5):
        orologio.avanza(minutes=1)
        s.controlla_promemoria()
    assert len(mostrate) == 1 and mostrate[0].titolo.startswith("Mentre il computer era spento")


def test_azioni_rapide(banco):
    registro, orologio, mostrate, s = banco
    aggiungi(registro, "a", "2026-12-25", "2026-12-18T16:00:00")
    s.controlla_promemoria()
    s.ricordamelo_domani(mostrate[0])
    orologio.avanza(hours=23, minutes=55)
    registro.scrivi_stato("ultimo_controllo", orologio.ora.isoformat())
    s.controlla_promemoria()
    assert len(mostrate) == 1
    orologio.avanza(minutes=6)
    s.controlla_promemoria()
    assert len(mostrate) == 2
    s.fatto(mostrate[1])
    assert registro.preleva_azioni()[0]["scadenza_id"] == "a"
    assert registro.preleva_azioni() == []


def test_riepilogo_mattutino_una_volta_al_giorno(banco):
    registro, orologio, mostrate, s = banco
    registro.scrivi_stato("riepilogo_mattutino", "True")
    registro.scrivi_stato("ora_promemoria", "9")
    aggiungi(registro, "a", "2026-12-24", "2026-12-23T09:00:00", "Rata")
    orologio.ora = datetime(2026, 12, 19, 8, 59)
    for _ in range(20):
        s.controlla_promemoria()
        orologio.avanza(minutes=1)
    assert len(mostrate) == 1 and "Rata" in mostrate[0].testo


def test_registro_senza_testo_dei_documenti(archivio, documento_salvato):
    from offload.gestore_scadenze import GestoreScadenze
    from offload.scadenze import SottoGrafoScadenze
    g = GestoreScadenze(archivio, SottoGrafoScadenze(None))
    g.aggiorna_impostazioni({"modalita_riservata": True})
    s = g.conferma(documento_salvato[2].id)
    archivio.blocca()
    dati = archivio.registro.percorso.read_bytes()
    assert b"SEGRETO" not in dati and b"Scadenza #" in dati
    assert archivio.registro.dovuti(datetime(2030, 1, 1))[0]["scadenza_id"] == s.id
