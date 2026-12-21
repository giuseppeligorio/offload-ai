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


def controlla(im):
    r = ocr.esegui(im)
    testo = " ".join(b.testo for b in r.blocchi)
    assert "30 giorni" in testo and "18/03/2027" in testo and r.confidenza > 0.8
    # Il riquadro della parola, riportato sulla pagina di partenza, deve contenere inchiostro.
    parola = next(w for w in r.parole if "18/03/2027" in w["testo"])
    x0, y0, x1, y1 = parola["riquadro"]
    L, A = im.size
    ritaglio = np.asarray(im.convert("L").crop((int(x0 * L), int(y0 * A), int(x1 * L) + 1, int(y1 * A) + 1)))
    assert (ritaglio < 120).mean() > 0.02
    assert (x1 - x0) * (y1 - y0) < 0.03
    return parola["riquadro"]


@pytest.mark.parametrize("gradi", [0, 2.5, -2.5, 12, -18, 25, -40, 90, 97, 180, 194, 270])
def test_riconosce_e_riporta_i_riquadri(gradi):
    _, im = pagina()
    controlla(im.rotate(gradi, expand=True, fillcolor=(255, 255, 255)))


def test_pagina_in_prospettiva():
    _, im = pagina()
    L, A = im.size
    # Angoli del foglio visti da una foto scattata di lato.
    controlla(im.transform((L, A), Image.Transform.QUAD, (-0.1 * L, -0.06 * A, 0, A, L * 1.04, A * 1.05, L, 0),
                           Image.Resampling.BICUBIC, fillcolor=(255, 255, 255)))


def test_foglio_curvo():
    _, im = pagina()
    a = np.asarray(im)
    onda = (0.03 * a.shape[0] * np.sin(np.pi * np.arange(a.shape[1]) / a.shape[1])).astype(int)
    curvo = np.stack([np.roll(a[:, x], onda[x], axis=0) for x in range(a.shape[1])], axis=1)
    riquadro, dritto = controlla(Image.fromarray(curvo)), controlla(im)
    centro = int((dritto[0] + dritto[2]) / 2 * a.shape[1])
    assert abs((riquadro[1] + riquadro[3] - dritto[1] - dritto[3]) / 2 - onda[centro] / a.shape[0]) < 0.006


def test_foto_con_pagina_enorme():
    """Una foto da telefono salvata a 72 punti per pollice diventa una pagina di oltre un metro."""
    _, im = pagina()
    b = BytesIO()
    im.resize((2480, 3508)).rotate(7, fillcolor=(255, 255, 255)).save(b, "PDF", resolution=72)
    pagine, paragrafi, _ = PipelineIngestione(None, None, None).leggi("x", b.getvalue())
    assert pagine[0]["ocr_confidenza"] > 0.8 and "18/03/2027" in " ".join(p.testo for p in paragrafi)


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


def test_tesseract_si_trova_anche_fuori_dal_path(monkeypatch):
    """Un Terminale che non conosce /opt/homebrew/bin faceva fallire tutte le scansioni."""
    vero = shutil.which("tesseract")
    monkeypatch.setattr(ocr, "_POSTI", ("/non/esiste", vero))
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    _, im = pagina()
    assert "18/03/2027" in " ".join(b.testo for b in ocr.esegui(im).blocchi)


def test_senza_tesseract_il_messaggio_e_chiaro(monkeypatch):
    monkeypatch.setattr(ocr, "trova_tesseract", lambda: None)
    with pytest.raises(ocr.OCRNonDisponibile, match="manca Tesseract"):
        ocr.esegui(pagina()[1])
