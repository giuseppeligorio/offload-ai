"""OCR locale con Tesseract: preparazione dell'immagine, parole, confidenza (RS-2.3 - RS-2.5)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field

import numpy as np
import pytesseract
from PIL import Image, ImageFilter, ImageOps

DPI = 300
SOGLIA_QUALITA = 0.75
# Un solo thread per processo: lascia reattiva l'interfaccia durante l'elaborazione.
os.environ.setdefault("OMP_THREAD_LIMIT", "2")


@dataclass
class BloccoOCR:
    testo: str
    riquadro: list[float]
    confidenza: float


@dataclass
class PaginaOCR:
    blocchi: list[BloccoOCR] = field(default_factory=list)
    parole: list[dict] = field(default_factory=list)
    confidenza: float = 0.0


def _rotazione(immagine: Image.Image) -> int:
    """Gradi (0, 90, 180, 270) di cui ruotare in senso orario per raddrizzare la pagina."""
    try:
        osd = pytesseract.image_to_osd(immagine, output_type=pytesseract.Output.DICT)
    except pytesseract.TesseractError:
        return 0  # troppo poco testo per stabilire l'orientamento
    return int(osd["rotate"]) if osd["orientation_conf"] >= 2 else 0


def _inclinazione(immagine: Image.Image) -> float:
    """Angolo di inclinazione: quello che rende più netta l'alternanza tra righe e spazi."""
    piccola = immagine.copy()
    piccola.thumbnail((900, 900))
    scura = ImageOps.invert(piccola)

    def nettezza(angolo: float) -> float:
        righe = np.asarray(scura.rotate(angolo, fillcolor=0), dtype=np.float32).sum(axis=1)
        return float(((righe[1:] - righe[:-1]) ** 2).sum())

    grossolano = max(np.arange(-8, 8.1, 1.0), key=nettezza)
    fine = max(np.arange(grossolano - 0.8, grossolano + 0.81, 0.2), key=nettezza)
    return float(fine) if abs(fine) >= 0.3 else 0.0


def _uniforma(grigia: Image.Image) -> Image.Image:
    """Toglie ombre e rumore: ogni punto è confrontato con la luce della carta che lo circonda."""
    piccola = grigia.resize((max(1, grigia.width // 12), max(1, grigia.height // 12)), Image.Resampling.BOX)
    carta = piccola.filter(ImageFilter.MaxFilter(5)).filter(ImageFilter.GaussianBlur(4)).resize(grigia.size)
    # Il rumore si misura sulla differenza da una versione appena sfocata: più è forte, più si leviga.
    a = np.asarray(grigia, dtype=np.float32)
    rumore = float(np.median(np.abs(a - np.asarray(grigia.filter(ImageFilter.GaussianBlur(1.5)), dtype=np.float32))))
    liscia = grigia.filter(ImageFilter.GaussianBlur(min(2.2, 0.6 + rumore * 0.35)))
    rapporto = np.asarray(liscia, dtype=np.float32) / np.maximum(np.asarray(carta, dtype=np.float32), 1)
    # Sotto 0,35 è inchiostro, sopra 0,85 è carta.
    return Image.fromarray((np.clip((rapporto - 0.35) / 0.5, 0, 1) * 255).astype(np.uint8))


def prepara(immagine: Image.Image) -> tuple[Image.Image, int, float]:
    grigia = _uniforma(ImageOps.grayscale(immagine))
    gradi = _rotazione(grigia)
    if gradi:
        grigia = grigia.rotate(-gradi, expand=True, fillcolor=255)
    angolo = _inclinazione(grigia)
    if angolo:
        grigia = grigia.rotate(angolo, fillcolor=255, resample=Image.Resampling.BICUBIC)
    return grigia, gradi, angolo


def _riporta(x0, y0, x1, y1, larghezza, altezza, gradi, angolo) -> list[float]:
    """Riporta un riquadro dell'immagine raddrizzata sulla pagina originale (frazioni 0-1)."""
    punti = np.array([[x0, y0], [x1, y0], [x1, y1], [x0, y1]], dtype=float)
    centro = np.array([larghezza / 2, altezza / 2])
    # PIL ruota in senso antiorario con l'asse y verso il basso: qui applichiamo l'inversa.
    a = np.deg2rad(angolo)
    punti = (punti - centro) @ np.array([[np.cos(a), np.sin(a)], [-np.sin(a), np.cos(a)]]) + centro
    x, y = punti[:, 0] / larghezza, punti[:, 1] / altezza
    if gradi == 90:
        x, y = y, 1 - x
    elif gradi == 180:
        x, y = 1 - x, 1 - y
    elif gradi == 270:
        x, y = 1 - y, x
    limita = lambda v: float(min(1.0, max(0.0, v)))
    return [limita(x.min()), limita(y.min()), limita(x.max()), limita(y.max())]


def esegui(immagine: Image.Image) -> PaginaOCR:
    pronta, gradi, angolo = prepara(immagine)
    larghezza, altezza = pronta.size
    d = pytesseract.image_to_data(pronta, lang="ita", config=f"--dpi {DPI}", output_type=pytesseract.Output.DICT)
    pagina, gruppi = PaginaOCR(), {}
    for i, testo in enumerate(d["text"]):
        conf = float(d["conf"][i])
        if not testo.strip() or conf < 0:
            continue
        x, y, l, h = d["left"][i], d["top"][i], d["width"][i], d["height"][i]
        parola = {"testo": testo, "confidenza": round(conf / 100, 3),
                  "riquadro": _riporta(x, y, x + l, y + h, larghezza, altezza, gradi, angolo)}
        pagina.parole.append(parola)
        gruppi.setdefault((d["block_num"][i], d["par_num"][i]), []).append(
            (d["line_num"][i], parola, (x, y, x + l, y + h)))
    for elementi in gruppi.values():
        righe: dict[int, list[str]] = {}
        for riga, parola, _ in elementi:
            righe.setdefault(riga, []).append(parola["testo"])
        q = np.array([e[2] for e in elementi])
        pagina.blocchi.append(BloccoOCR(
            testo="\n".join(" ".join(r) for r in righe.values()),
            riquadro=_riporta(q[:, 0].min(), q[:, 1].min(), q[:, 2].max(), q[:, 3].max(),
                              larghezza, altezza, gradi, angolo),
            confidenza=float(np.mean([e[1]["confidenza"] for e in elementi]))))
    if pagina.parole:
        pagina.confidenza = float(np.mean([p["confidenza"] for p in pagina.parole]))
    return pagina
