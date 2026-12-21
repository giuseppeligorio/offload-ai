"""OCR locale con Tesseract: preparazione dell'immagine, parole, confidenza (RS-2.3 - RS-2.5)."""

from __future__ import annotations

import os
import shutil
from dataclasses import dataclass, field

import numpy as np
import pytesseract
from PIL import Image, ImageFilter, ImageOps

DPI = 300
LATO_MASSIMO = 4200  # pixel
SOGLIA_QUALITA = 0.75
# Un solo thread per processo: lascia reattiva l'interfaccia durante l'elaborazione.
os.environ.setdefault("OMP_THREAD_LIMIT", "2")
_POSTI = ("/opt/homebrew/bin/tesseract", "/usr/local/bin/tesseract", "/opt/local/bin/tesseract", "/usr/bin/tesseract",
          r"C:\Program Files\Tesseract-OCR\tesseract.exe")


class OCRNonDisponibile(Exception):
    pass


def trova_tesseract() -> str | None:
    """Il Terminale o l'avvio automatico possono non conoscere la cartella di Homebrew: si cerca anche nei posti soliti."""
    return shutil.which("tesseract") or next((p for p in _POSTI if os.path.exists(p)), None)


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


def _rotazione(immagine: Image.Image) -> int | None:
    """Gradi (0, 90, 180, 270) di cui ruotare in senso orario per raddrizzare la pagina; None se non si capisce."""
    try:
        osd = pytesseract.image_to_osd(immagine, output_type=pytesseract.Output.DICT)
    except pytesseract.TesseractError:
        return None  # troppo poco testo per stabilire l'orientamento
    return int(osd["rotate"]) if osd["orientation_conf"] >= 2 else None


def _inchiostro(grigia: Image.Image, lato: int) -> tuple[np.ndarray, np.ndarray, np.ndarray, tuple[int, int]]:
    """Coordinate e peso dei punti scuri di una copia ridotta: bastano per trovare le righe."""
    piccola = grigia.copy()
    piccola.thumbnail((lato, lato))
    scuro = 255 - np.asarray(piccola, dtype=np.float32)
    y, x = np.nonzero(scuro > 60)
    return x.astype(np.float32), y.astype(np.float32), scuro[y, x], piccola.size


def _nettezza(posizioni: np.ndarray, peso: np.ndarray) -> float:
    """Alta quando i punti si dispongono in righe nette, separate da spazi vuoti."""
    righe = np.bincount((posizioni - posizioni.min()).astype(np.int32), weights=peso)
    return float((np.diff(righe) ** 2).sum())


def _inclinazione(grigia: Image.Image) -> float:
    """Angolo tra -45 e 45 gradi che allinea il testo ai bordi, qualunque sia il lato in alto."""
    x, y, peso, _ = _inchiostro(grigia, 1200)
    if len(x) < 50:
        return 0.0
    # I pixel stanno su una griglia che a 0 e 45 gradi sembra fatta di righe: un piccolo spostamento casuale la nasconde.
    caso = np.random.default_rng(0)
    x, y = x + caso.uniform(-0.7, 0.7, len(x)), y + caso.uniform(-0.7, 0.7, len(y))

    def nettezza(angolo: float) -> float:
        a = np.deg2rad(angolo)
        return max(_nettezza(y * np.cos(a) - x * np.sin(a), peso), _nettezza(x * np.cos(a) + y * np.sin(a), peso))

    grossolano = max(np.arange(-45, 45, 0.5), key=nettezza)
    fine = max(np.arange(grossolano - 0.4, grossolano + 0.41, 0.1), key=nettezza)
    return float(fine) if abs(fine) >= 0.3 else 0.0


def _curvatura(grigia: Image.Image) -> np.ndarray | None:
    """Per ogni punto di una griglia, quanto la riga sale o scende rispetto al centro della pagina.

    Serve per le foto in prospettiva e per i fogli non piani: la pendenza delle righe si misura a zone,
    si descrive con una superficie regolare e si segue da sinistra a destra. None se le righe sono già dritte.
    """
    x, y, peso, (L, A) = _inchiostro(grigia, 1400)
    pendenze, dove, quanto = np.arange(-0.24, 0.241, 0.01), [], []
    for cx in np.linspace(0.08, 0.92, 9):
        for cy in np.linspace(0.06, 0.94, 12):
            zona = (np.abs(x / L - cx) < 0.09) & (np.abs(y / A - cy) < 0.07)
            if zona.sum() < 150:
                continue
            u, v, w = x[zona] - cx * L, y[zona], peso[zona]
            voti = np.array([_nettezza(v - s * u, w) for s in pendenze])
            m = int(voti.argmax())
            contrasto = voti[m] / np.median(voti)
            if 0 < m < len(pendenze) - 1 and contrasto > 1.5:
                dove.append((cx, cy, pendenze[m]))
                quanto.append(min(contrasto, 4.0))
    if len(dove) < 6:
        return None
    px, py, s = np.array(dove).T
    termini = lambda a, b: np.stack([np.ones_like(a), a, b, a * a, a * b, a ** 3, a * a * b], axis=-1)
    M, peso_zone = termini(px - 0.5, py - 0.5), np.sqrt(np.array(quanto))
    for _ in range(4):  # le zone che non seguono le altre (firme, timbri, bordi) contano sempre meno
        W = peso_zone[:, None]
        regola = 0.05 * np.eye(M.shape[1])
        c = np.linalg.solve((M * W).T @ (M * W) + regola * [0, 1, 1, 1, 1, 1, 1], (M * W).T @ (s * peso_zone))
        scarto = np.abs(M @ c - s)
        peso_zone = np.sqrt(np.array(quanto)) / (1 + (scarto / 0.02) ** 2)
    # Fuori dalle zone misurate la pendenza resta quella del bordo: la superficie non va oltre ciò che si è visto.
    dentro = lambda v, m: np.clip(v, m.min(), m.max())
    colonne, righe = np.linspace(0, 1, 65), np.linspace(0, 1, 81)
    griglia = np.zeros((len(righe), len(colonne)), dtype=np.float32)
    passo, centro = (colonne[1] - colonne[0]) * L / A, len(colonne) // 2
    for verso in (1, -1):
        q = righe.copy()
        for i in range(centro, len(colonne) - 1 if verso > 0 else 0, verso):
            a = np.full_like(q, colonne[i] + verso * (colonne[1] - colonne[0]) / 2)
            q = q + verso * passo * (termini(dentro(a, px) - 0.5, dentro(q, py) - 0.5) @ c)
            griglia[:, i + verso] = q - righe
    return griglia if np.abs(griglia).max() * A > 4 else None


def _dalla_griglia(griglia: np.ndarray, x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Valore della griglia nei punti x, y (frazioni 0-1)."""
    r, c = griglia.shape[0] - 1, griglia.shape[1] - 1
    x, y = np.clip(x, 0, 1) * c, np.clip(y, 0, 1) * r
    i, j = np.minimum(x.astype(int), c - 1), np.minimum(y.astype(int), r - 1)
    p, q = x - i, y - j
    return ((griglia[j, i] * (1 - p) + griglia[j, i + 1] * p) * (1 - q)
            + (griglia[j + 1, i] * (1 - p) + griglia[j + 1, i + 1] * p) * q)


def _spiana(grigia: Image.Image, griglia: np.ndarray) -> Image.Image:
    """Sposta ogni colonna in verticale, in modo che le righe di testo diventino orizzontali."""
    L, A = grigia.size
    a = np.asarray(grigia)
    colonne = np.arange(L)
    piana = np.empty_like(a)
    for inizio in range(0, A, 256):  # a fasce, per non occupare troppa memoria
        y = np.arange(inizio, min(A, inizio + 256), dtype=np.float32)[:, None]
        da = y + _dalla_griglia(griglia, (colonne / L)[None, :], y / A) * A
        fuori = (da < 0) | (da > A - 2)
        da = np.clip(da, 0, A - 2)
        j = da.astype(np.int32)
        q = da - j
        valori = a[j, colonne] * (1 - q) + a[j + 1, colonne] * q
        piana[inizio:inizio + 256] = np.where(fuori, 255, valori)
    return Image.fromarray(piana)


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


@dataclass
class _Pagina:
    """Pagina raddrizzata, con quanto serve per tornare alle posizioni di partenza."""
    immagine: Image.Image
    larghezza: int  # misure dell'originale
    altezza: int
    angolo: float
    gradi: int
    griglia: np.ndarray | None = None

    def riporta(self, x0, y0, x1, y1) -> list[float]:
        """Riquadro della pagina raddrizzata riportato sull'originale (frazioni 0-1)."""
        L, A = self.immagine.size
        x, y = np.array([x0, x1, x1, x0], dtype=float), np.array([y0, y0, y1, y1], dtype=float)
        if self.griglia is not None:
            y = y + _dalla_griglia(self.griglia, x / L, y / A) * A
        x, y = x - L / 2, y - A / 2
        for _ in range(self.gradi // 90):  # annulla un quarto di giro alla volta
            x, y = y, -x
        # PIL ruota in senso antiorario con l'asse y verso il basso: qui applichiamo l'inversa.
        a = np.deg2rad(self.angolo)
        x, y = x * np.cos(a) - y * np.sin(a), x * np.sin(a) + y * np.cos(a)
        x, y = x / self.larghezza + 0.5, y / self.altezza + 0.5
        limita = lambda v: float(min(1.0, max(0.0, v)))
        return [limita(x.min()), limita(y.min()), limita(x.max()), limita(y.max())]


def _ruota(dritta: Image.Image, gradi: int) -> Image.Image:
    return dritta.rotate(-gradi, expand=True) if gradi else dritta


def _leggi(p: _Pagina) -> PaginaOCR:
    d = pytesseract.image_to_data(p.immagine, lang="ita", config=f"--dpi {DPI}", output_type=pytesseract.Output.DICT)
    pagina, gruppi = PaginaOCR(), {}
    for i, testo in enumerate(d["text"]):
        conf = float(d["conf"][i])
        if not testo.strip() or conf < 0:
            continue
        x, y, l, h = d["left"][i], d["top"][i], d["width"][i], d["height"][i]
        parola = {"testo": testo, "confidenza": round(conf / 100, 3), "riquadro": p.riporta(x, y, x + l, y + h)}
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
            riquadro=p.riporta(q[:, 0].min(), q[:, 1].min(), q[:, 2].max(), q[:, 3].max()),
            confidenza=float(np.mean([e[1]["confidenza"] for e in elementi]))))
    if pagina.parole:
        pagina.confidenza = float(np.mean([p["confidenza"] for p in pagina.parole]))
    return pagina


def esegui(immagine: Image.Image) -> PaginaOCR:
    programma = trova_tesseract()
    if programma is None:
        raise OCRNonDisponibile("Questo documento è una scansione, ma manca Tesseract, il programma che le legge. "
                                "Esegui di nuovo l'installazione di Offload e poi premi Riprova.")
    pytesseract.pytesseract.tesseract_cmd = programma
    grigia = _uniforma(ImageOps.grayscale(immagine))
    angolo = _inclinazione(grigia)
    dritta = grigia.rotate(angolo, expand=True, fillcolor=255, resample=Image.Resampling.BICUBIC) if angolo else grigia
    verso = _rotazione(dritta)

    def prova(gradi: int, spiana: bool) -> tuple[PaginaOCR, bool]:
        girata = _ruota(dritta, gradi)
        griglia = _curvatura(girata) if spiana else None
        pronta = girata if griglia is None else _spiana(girata, griglia)
        return _leggi(_Pagina(pronta, *grigia.size, angolo, gradi, griglia)), griglia is not None

    migliore, spianata = prova(verso or 0, True)
    if migliore.confidenza >= SOGLIA_QUALITA:
        return migliore
    # Lettura incerta: si riprova senza spianare e, se il verso non era chiaro, con gli altri tre lati in alto.
    altre = [(verso or 0, False)] * spianata + [(g, True) for g in (180, 90, 270) if verso is None]
    voto = lambda r: sum(p["confidenza"] ** 2 for p in r.parole if len(p["testo"]) > 2)
    for gradi, spiana in altre:
        migliore = max(migliore, prova(gradi, spiana)[0], key=voto)
    return migliore
