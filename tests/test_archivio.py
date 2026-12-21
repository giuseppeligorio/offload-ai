import os
import stat
import subprocess
import sys
import textwrap
import time
import zipfile
from io import BytesIO

import numpy as np
import pytest

from offload.archivio import (ArchivioBloccato, FileManomesso, GestoreArchivio, PassphraseErrata,
                              apri_esportazione)
from tests.conftest import PASSPHRASE


def _tutti_i_byte(cartella):
    return b"".join(f.read_bytes() for f in cartella.rglob("*") if f.is_file())


def test_archivio_illeggibile_senza_passphrase(archivio, documento_salvato):
    vettore = np.full(8, 0.123456, dtype=np.float32).tobytes()
    for fase in ("aperto", "bloccato"):
        dati = _tutti_i_byte(archivio.cartella)
        for segreto in (b"SEGRETOPDF", b"SEGRETOTESTO", b"SEGRETOSCADENZA", b"%PDF", b"SQLite format 3\0" * 2, vettore):
            assert segreto not in dati, (fase, segreto)
        archivio.blocca()


def test_passphrase_errata(archivio, documento_salvato):
    archivio.blocca()
    with pytest.raises(PassphraseErrata):
        archivio.sblocca("sbagliata")
    assert not archivio.sbloccato
    archivio.sblocca(PASSPHRASE)
    assert archivio.documenti()[0].nome == "Contratto.pdf"


def test_bloccato_non_da_accesso(archivio, documento_salvato):
    doc, p, _ = documento_salvato
    archivio.blocca()
    assert archivio._matrice is None and archivio._chiave_file is None
    for operazione in (archivio.documenti, archivio.tutti_i_paragrafi, archivio.scadenze,
                       lambda: archivio.leggi_pdf(doc.id), lambda: archivio.somiglianze(np.ones(8))):
        with pytest.raises(ArchivioBloccato):
            operazione()


def test_manomissione_sempre_rilevata(archivio, documento_salvato):
    doc, *_ = documento_salvato
    file = archivio.cartella / "file" / f"{doc.id}.bin"
    originale = file.read_bytes()
    assert archivio.leggi_pdf(doc.id).startswith(b"%PDF")
    for posizione in range(len(originale)):  # ogni singolo byte
        alterato = bytearray(originale)
        alterato[posizione] ^= 1
        file.write_bytes(alterato)
        with pytest.raises(FileManomesso):
            archivio.leggi_pdf(doc.id)
    file.write_bytes(originale[:-1])
    with pytest.raises(FileManomesso):
        archivio.leggi_pdf(doc.id)


def test_scambio_di_file_rilevato(archivio, documento_salvato):
    doc, *_ = documento_salvato
    altro = archivio.salva_documento(b"%PDF altro", "Altro.pdf")
    cartella = archivio.cartella / "file"
    (cartella / f"{altro.id}.bin").write_bytes((cartella / f"{doc.id}.bin").read_bytes())
    with pytest.raises(FileManomesso):
        archivio.leggi_pdf(altro.id)


@pytest.mark.skipif(os.name == "nt", reason="permessi POSIX")
def test_permessi(archivio, documento_salvato, tmp_path, monkeypatch):
    from offload import percorsi
    monkeypatch.setenv("OFFLOAD_DATI", str(tmp_path / "dati"))
    assert stat.S_IMODE(percorsi.cartella_dati().stat().st_mode) == 0o700
    for nome in ("archivio.db", "kdf.json", "registro.sqlite"):
        assert stat.S_IMODE((archivio.cartella / nome).stat().st_mode) == 0o600


def test_eliminazione_completa(archivio, documento_salvato):
    doc, p, s = documento_salvato
    assert archivio.riepilogo_eliminazione(doc.id) == {
        "nome": "Contratto.pdf", "file": 1, "paragrafi": 1, "vettori": 1, "scadenze": 1}
    archivio.elimina(doc.id)
    assert archivio.documenti() == [] and archivio.tutti_i_paragrafi() == [] and archivio.scadenze() == []
    assert archivio.somiglianze(np.ones(8)) == {}
    assert list((archivio.cartella / "file").iterdir()) == []


def test_cancella_tutto_lascia_i_file_altrui(archivio, documento_salvato):
    (archivio.cartella / "mio_file.txt").write_text("non di Offload")
    archivio.cancella_tutto()
    assert not archivio.esiste
    assert {f.name for f in archivio.cartella.iterdir()} == {"mio_file.txt", "registro.sqlite"}


def test_fallimento_senza_dati_parziali(archivio, documento_salvato):
    doc, p, s = documento_salvato
    with pytest.raises(ValueError):  # un vettore in meno dei paragrafi
        archivio.salva_elaborazione(doc, [], [p, p.model_copy(update={"id": "x"})], np.ones((1, 8)), [])
    assert len(archivio.paragrafi(doc.id)) == 1  # transazione annullata: restano i dati precedenti
    archivio.segna_errore(doc.id, "lettura non riuscita")
    assert archivio.documento(doc.id).stato == "errore"
    assert archivio.paragrafi(doc.id) == [] and archivio.scadenze(doc.id) == []


def test_esportazione_cifrata(archivio, documento_salvato):
    dati = archivio.esporta_cifrato("altra passphrase")
    assert b"SEGRETO" not in dati
    with zipfile.ZipFile(BytesIO(apri_esportazione(dati, "altra passphrase"))) as z:
        assert "SEGRETOTESTO" in z.read("dati.json").decode()
        assert any(n.endswith(".pdf") for n in z.namelist())
    with pytest.raises(PassphraseErrata):
        apri_esportazione(dati, "sbagliata")


def test_interruzione_durante_la_scrittura(tmp_path):
    """Un processo ucciso mentre scrive non corrompe il database (RS-1.13)."""
    codice = textwrap.dedent(f"""
        import sys; from pathlib import Path
        from offload import archivio as m
        m.MEMORIA_KIB = 1024; m._calibra_giri = lambda memoria=1024: 1
        a = m.GestoreArchivio(Path({str(tmp_path)!r})); a.crea("prova"); print("via", flush=True)
        i = 0
        while True: a.aggiungi_messaggio("utente", f"messaggio {{i}} " + "x" * 5000); i += 1
    """)
    p = subprocess.Popen([sys.executable, "-c", codice], stdout=subprocess.PIPE)
    p.stdout.readline()
    time.sleep(0.7)
    p.kill()
    p.wait()
    a = GestoreArchivio(tmp_path)
    a.sblocca("prova")
    assert a._conn().execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    numeri = [int(m["testo"].split()[1]) for m in a.messaggi()]
    assert numeri and numeri == list(range(len(numeri)))
    a.blocca()


def test_costo_derivazione_chiave(tmp_path):
    """Con i parametri reali ogni tentativo costa almeno 0,5 s (RS-12.7)."""
    a = GestoreArchivio(tmp_path)
    a.crea(PASSPHRASE)
    a.blocca()
    inizio = time.perf_counter()
    with pytest.raises(PassphraseErrata):
        a.sblocca("sbagliata")
    assert time.perf_counter() - inizio >= 0.5
    assert PASSPHRASE.encode() not in _tutti_i_byte(tmp_path)


def test_chat_di_un_archivio_precedente_raccolte_per_giorno(archivio):
    from tests.conftest import PASSPHRASE
    with archivio._conn() as db:
        db.execute("DROP TABLE messaggi")
        db.execute("CREATE TABLE messaggi(id INTEGER PRIMARY KEY AUTOINCREMENT, ruolo TEXT NOT NULL, testo TEXT NOT NULL, dati TEXT, istante TEXT NOT NULL)")
        db.executemany("INSERT INTO messaggi(ruolo,testo,istante) VALUES(?,?,?)", [
            ("utente", "a", "2026-12-19T10:00:00"), ("offload", "b", "2026-12-19T10:00:05"), ("utente", "c", "2026-12-20T09:00:00")])
    archivio.blocca()
    archivio.sblocca(PASSPHRASE)
    assert [(c["prima"], c["domande"], c["inizio"][:10]) for c in archivio.conversazioni()] == [("c", 1, "2026-12-20"), ("a", 1, "2026-12-19")]
    assert [m["testo"] for m in archivio.messaggi("giorno-2026-12-19")] == ["a", "b"] and len(archivio.messaggi()) == 3
