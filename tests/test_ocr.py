"""OCR reale con Tesseract su pagine storte, ruotate e rumorose."""

import shutil
from io import BytesIO

import numpy as np
import pymupdf
import pytest
from PIL import Image

from offload import ocr
from offload.pipeline import PipelineIngestione

pytestmark = pytest.mark.skipif(shutil.which("tesseract") is None, reason="Tesseract non installato")
TESTO = ("Raccomandata\n\nCon la presente La informiamo che potrà presentare reclamo entro 30 giorni dalla ricezione.\n\n"
         "L'importo di euro 740,00 sarà addebitato il 18/03/2027 sul conto indicato nel contratto.")


def pagina(dpi=200):
    d = pymupdf.open()
    p = d.new_page()
    p.insert_textbox((70, 90, 520, 400), TESTO, fontsize=13)
    px = p.get_pixmap(dpi=dpi)
    return d, Image.frombytes("RGB", (px.width, px.height), px.samples)


@pytest.mark.parametrize("gradi", [0, 2.5, -2.5, 90, 180, 270])
def test_riconosce_e_riporta_i_riquadri(gradi):
    _, im = pagina()
    storta = im.rotate(gradi, expand=gradi in (90, 270), fillcolor=(255, 255, 255))
    r = ocr.esegui(storta)
    testo = " ".join(b.testo for b in r.blocchi)
    assert "30 giorni" in testo and "18/03/2027" in testo and r.confidenza > 0.8
    # Il riquadro della parola, riportato sulla pagina di partenza, deve contenere inchiostro.
    parola = next(w for w in r.parole if "18/03/2027" in w["testo"])
    x0, y0, x1, y1 = parola["riquadro"]
    L, A = storta.size
    ritaglio = np.asarray(storta.convert("L").crop((int(x0 * L), int(y0 * A), int(x1 * L) + 1, int(y1 * A) + 1)))
    assert (ritaglio < 120).mean() > 0.04
    assert (x1 - x0) * (y1 - y0) < 0.03


def test_documento_misto_pagina_per_pagina():
    d, im = pagina()
    b = BytesIO()
    im.save(b, "PNG")
    d.new_page().insert_image(d[1].rect, stream=b.getvalue())
    pagine, paragrafi, _ = PipelineIngestione(None, None, None).leggi("x", d.tobytes())
    assert [p["scansione"] for p in pagine] == [False, True]
    assert pagine[0]["ocr_confidenza"] is None and pagine[1]["ocr_confidenza"] > 0.8 and pagine[1]["parole"]
    assert {p.numero_pagina for p in paragrafi} == {1, 2}
    assert all((p.ocr_confidenza is None) == (p.numero_pagina == 1) for p in paragrafi)


def test_titoli_e_tabelle():
    from valutazione.genera_dataset import pdf
    dati = pdf("Polizza", [("Garanzie", "Le garanzie sono elencate nella tabella."), [["Voce", "Importo"], ["Furto", "euro 15.000"]]])
    _, paragrafi, _ = PipelineIngestione(None, None, None).leggi("x", dati)
    assert any(p.tipo == "tabella" and "Furto | euro 15.000" in p.testo for p in paragrafi)
    assert any(p.testo.startswith("Garanzie\n") for p in paragrafi)
