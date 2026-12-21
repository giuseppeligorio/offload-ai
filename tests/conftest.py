import numpy as np
import pytest

from offload import archivio as modulo_archivio
from offload.archivio import GestoreArchivio
from offload.modelli import Evidenza, Paragrafo, Scadenza

PASSPHRASE = "cavallo batteria graffetta"


@pytest.fixture
def kdf_veloce(monkeypatch):
    """Argon2id leggero: il costo reale è verificato in un test dedicato."""
    monkeypatch.setattr(modulo_archivio, "MEMORIA_KIB", 1024)
    monkeypatch.setattr(modulo_archivio, "_calibra_giri", lambda memoria=1024: 1)


@pytest.fixture
def archivio(tmp_path, kdf_veloce):
    a = GestoreArchivio(tmp_path)
    a.crea(PASSPHRASE)
    yield a
    a.blocca()


@pytest.fixture
def crea_scadenza():
    def _crea(**campi):
        base = dict(tipo="ASSOLUTA", categoria="altro", descrizione="Prova",
                    evidenza=Evidenza(pagina=1, testo_blocco="testo"))
        return Scadenza(**(base | campi))
    return _crea


@pytest.fixture
def documento_salvato(archivio, crea_scadenza):
    """Documento con un paragrafo e una scadenza, contenente stringhe riconoscibili."""
    doc = archivio.salva_documento(b"%PDF-1.7 SEGRETOPDF" * 20, "Contratto.pdf")
    p = Paragrafo(documento_id=doc.id, ordine=0, testo="SEGRETOTESTO della clausola", numero_pagina=1)
    s = crea_scadenza(documento_id=doc.id, descrizione="SEGRETOSCADENZA", data="2027-03-15",
                      data_calcolata="2027-03-15")
    archivio.salva_elaborazione(doc, [{"numero": 1, "scansione": False, "ocr_confidenza": None, "parole": []}],
                                [p], np.full((1, 8), 0.123456, dtype=np.float32), [s])
    return doc, p, s
