"""PipelineIngestione: workflow deterministico da PDF a paragrafi indicizzati (RS-1, RS-2)."""

from __future__ import annotations

import logging
import queue
import re
import threading
from collections import Counter
from collections.abc import Callable
from datetime import date

import pymupdf
from PIL import Image

from . import ocr
from .archivio import ArchivioBloccato, FileManomesso, GestoreArchivio
from .llm import ModelloLocale, ModelloNonDisponibile
from .modelli import Documento, Paragrafo, StatoDocumento
from .scadenze import SottoGrafoScadenze
from .testo import date_impossibili, trova_date

log = logging.getLogger("offload")
pymupdf.TOOLS.mupdf_display_errors(False)

MIN_CARATTERI = 50
MAX_ANOMALI = 0.5
MAX_BLOCCO = 1200
FASI = ("lettura", "conversione", "indicizzazione", "ricerca scadenze")


class PDFNonValido(Exception):
    pass


def controlla_pdf(dati: bytes) -> None:
    """Rifiuta con un motivo comprensibile ciò che non è un PDF leggibile (RS-1.2)."""
    if b"%PDF-" not in dati[:1024]:
        raise PDFNonValido("Il file non è un PDF. Salvalo o esportalo in formato PDF e riprova.")
    try:
        with pymupdf.open(stream=dati, filetype="pdf") as pdf:
            if pdf.needs_pass:
                raise PDFNonValido("Il PDF è protetto da password. Salvane una copia senza password e riprova.")
            if pdf.page_count == 0:
                raise PDFNonValido("Il PDF non contiene pagine.")
            pdf[0].get_text()
    except PDFNonValido:
        raise
    except Exception as errore:
        raise PDFNonValido("Il PDF è danneggiato e non si riesce a leggere. Prova a scaricarlo di nuovo.") from errore


def _pulisci(testo: str) -> str:
    testo = re.sub(r"(\w)[-\u00ad]\n(\w)", r"\1\2", testo)  # parole spezzate a fine riga
    return re.sub(r"[ \t]+", " ", testo).strip()


class PipelineIngestione:
    def __init__(self, archivio: GestoreArchivio, modello: ModelloLocale, scadenze: SottoGrafoScadenze):
        self.archivio, self.modello, self.scadenze = archivio, modello, scadenze
        self.avanzamento: dict[str, dict] = {}
        self.al_termine: Callable[[Documento], None] | None = None
        self._coda: queue.Queue[tuple[str, bool]] = queue.Queue()
        self._lavoratore: threading.Thread | None = None

    # --- esecuzione in background (RS-1.7) ---
    def accoda(self, documento_id: str, completa: bool = False) -> None:
        self.avanzamento[documento_id] = {"fase": FASI[0], "numero": 1, "totale": len(FASI)}
        self._coda.put((documento_id, completa))
        if self._lavoratore is None or not self._lavoratore.is_alive():
            self._lavoratore = threading.Thread(target=self._lavora, daemon=True, name="ingestione")
            self._lavoratore.start()

    @property
    def occupata(self) -> bool:
        return self._coda.unfinished_tasks > 0

    def attendi(self) -> None:
        self._coda.join()

    def _lavora(self) -> None:
        while True:
            documento_id, completa = self._coda.get()
            try:
                self.elabora(documento_id, completa)
            except Exception as errore:  # noqa: BLE001 - il lavoratore non deve fermarsi
                log.error("Elaborazione interrotta: %s", type(errore).__name__)  # mai il testo (RS-12.10)
            finally:
                self.avanzamento.pop(documento_id, None)
                self._coda.task_done()

    def _fase(self, documento_id: str, indice: int) -> None:
        self.avanzamento[documento_id] = {"fase": FASI[indice], "numero": indice + 1, "totale": len(FASI)}

    # --- workflow ---
    def elabora(self, documento_id: str, completa: bool = False) -> None:
        try:
            doc = self.archivio.documento(documento_id)
            if completa and doc.stato == StatoDocumento.PRONTO:
                self._fase(documento_id, 3)
                return self._scansione_completa(doc)
            self._fase(documento_id, 0)
            pagine, paragrafi, avvisi = self.leggi(documento_id, self.archivio.leggi_pdf(documento_id))
            if not paragrafi:
                raise ValueError("Non è stato trovato testo leggibile. Se è una foto, ripetila con più luce.")
            self._fase(documento_id, 2)
            vettori = self.modello.vettori([self.testo_indice(doc, p) for p in paragrafi])
            self._descrivi(doc, paragrafi, len(pagine))
            doc.avvisi = avvisi + [f"Pagina {n}: contiene istruzioni rivolte a un'intelligenza artificiale. Le ho ignorate."
                                   for n in sorted({p.numero_pagina for p in paragrafi if self.scadenze.sospetto(p.testo)})]
            doc.avvisi += [f"Pagina {p.numero_pagina}: la data {d} non esiste, quindi non l'ho usata. Controlla il documento."
                           for p in paragrafi for d in date_impossibili(p.testo)]
            self._fase(documento_id, 3)
            scadenze = self.scadenze.estrai(doc, paragrafi, completa=completa)
            self.archivio.salva_elaborazione(doc, pagine, paragrafi, vettori, scadenze)
            if self.al_termine:
                self.al_termine(doc)
        except ArchivioBloccato:
            raise  # allo sblocco il documento risulta interrotto e si può riprovare
        except (ModelloNonDisponibile, ocr.OCRNonDisponibile, FileManomesso, ValueError) as errore:
            self.archivio.segna_errore(documento_id, str(errore))
        except Exception as errore:
            self.archivio.segna_errore(documento_id, "Elaborazione non riuscita. Puoi riprovare o caricare di nuovo il file.")
            raise errore

    def _scansione_completa(self, doc: Documento) -> None:
        """Analizza tutti i blocchi e aggiunge solo ciò che manca: le scadenze già presenti non cambiano (RS-5.3)."""
        chiave = lambda s: (s.evidenza.paragrafo_id, s.tipo, s.offset and s.offset.valore)
        note = self.archivio.scadenze(doc.id)
        viste = {chiave(s) for s in note} | {(s.data_calcolata, s.categoria) for s in note if s.data_calcolata}
        try:
            for s in self.scadenze.estrai(doc, self.archivio.paragrafi(doc.id), completa=True):
                if chiave(s) not in viste and (s.data_calcolata, s.categoria) not in viste:
                    self.archivio.salva_scadenza(s)
        except ModelloNonDisponibile as errore:
            doc.avvisi = [f"Scansione completa non riuscita. {errore}"]
            self.archivio.aggiorna_documento(doc)

    def leggi(self, documento_id: str, dati: bytes) -> tuple[list[dict], list[Paragrafo], list[str]]:
        pagine, grezzi, avvisi = [], [], []
        with pymupdf.open(stream=dati, filetype="pdf") as pdf:
            corpo = self._corpo_testo(pdf)
            for numero, pagina in enumerate(pdf, start=1):
                scansione = self.rileva_scansione(pagina)
                info = {"numero": numero, "scansione": scansione, "ocr_confidenza": None, "parole": []}
                if scansione:
                    letta = self.esegui_ocr(pagina)
                    info |= {"ocr_confidenza": letta.confidenza, "parole": letta.parole}
                    if letta.parole and letta.confidenza < ocr.SOGLIA_QUALITA:
                        avvisi.append(f"Pagina {numero}: scansione poco leggibile. Ripetila con un'illuminazione migliore.")
                    grezzi += [(numero, "testo", b.testo, b.riquadro, b.confidenza) for b in letta.blocchi]
                else:
                    grezzi += [(numero, tipo, testo, riquadro, None)
                               for tipo, testo, riquadro in self._testo_strutturato(pagina, corpo)]
                pagine.append(info)
        self._fase(documento_id, 1)
        return pagine, self.dividi_paragrafi(documento_id, grezzi), avvisi

    @staticmethod
    def testo_indice(doc: Documento, p: Paragrafo) -> str:
        """Il nome del documento aiuta a trovare «la caparra del contratto d'affitto»."""
        return f"{doc.nome.removesuffix('.pdf')}\n{p.testo}"

    @staticmethod
    def rileva_scansione(pagina) -> bool:
        caratteri = [c for c in pagina.get_text() if not c.isspace()]
        leggibili = sum(c.isalnum() or c in ".,;:!?'\"()[]/%€$&@#*+-–—_=<>°«»’‘“”•|\\" for c in caratteri)
        return leggibili < MIN_CARATTERI or (len(caratteri) - leggibili) / len(caratteri) > MAX_ANOMALI

    @staticmethod
    def esegui_ocr(pagina) -> ocr.PaginaOCR:
        # Le foto salvate in PDF possono avere pagine di oltre un metro: oltre LATO_MASSIMO non si legge meglio.
        zoom = min(ocr.DPI / 72, ocr.LATO_MASSIMO / max(pagina.rect.width, pagina.rect.height))
        px = pagina.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), colorspace=pymupdf.csRGB)
        # L'immagine resta in memoria; pytesseract usa e cancella i propri file temporanei.
        return ocr.esegui(Image.frombytes("RGB", (px.width, px.height), px.samples))

    @staticmethod
    def _corpo_testo(pdf) -> float:
        """Dimensione del carattere più usata: serve a riconoscere i titoli."""
        misure: Counter[float] = Counter()
        for pagina in pdf:
            for b in pagina.get_text("dict")["blocks"]:
                for riga in b.get("lines", []):
                    for s in riga["spans"]:
                        misure[round(s["size"], 1)] += len(s["text"])
        return misure.most_common(1)[0][0] if misure else 10.0

    @staticmethod
    def _testo_strutturato(pagina, corpo: float):
        L, A = pagina.rect.width, pagina.rect.height
        frazioni = lambda r: [r[0] / L, r[1] / A, r[2] / L, r[3] / A]
        elementi, zone = [], []
        for t in pagina.find_tables().tables:
            righe = [[_pulisci(c or "").replace("\n", " ") for c in riga] for riga in t.extract()]
            testo = "\n".join(" | ".join(r) for r in righe if any(r))
            if len(righe) > 1 and t.col_count > 1 and testo:
                zone.append(pymupdf.Rect(t.bbox))
                elementi.append((t.bbox[1], "tabella", testo, frazioni(t.bbox)))
        for b in pagina.get_text("dict", sort=True)["blocks"]:
            if b["type"] != 0:
                continue
            r = pymupdf.Rect(b["bbox"])
            if any((r & z).get_area() > 0.5 * r.get_area() for z in zone):
                continue
            spans = [s for riga in b["lines"] for s in riga["spans"] if s["text"].strip()]
            testo = _pulisci("\n".join("".join(s["text"] for s in riga["spans"]) for riga in b["lines"]))
            if not testo:
                continue
            grassetto = all(s["flags"] & 16 for s in spans)
            grande = max(s["size"] for s in spans) >= corpo * 1.15
            titolo = len(testo) < 120 and (grande or grassetto) and not testo.endswith((".", ";", ","))
            elementi.append((r.y0, "titolo" if titolo else "testo", testo, frazioni(b["bbox"])))
        return [(tipo, testo, riquadro) for _, tipo, testo, riquadro in sorted(elementi, key=lambda e: e[0])]

    @staticmethod
    def dividi_paragrafi(documento_id: str, grezzi: list[tuple]) -> list[Paragrafo]:
        """Un titolo resta unito al paragrafo che introduce; i blocchi lunghi si dividono per frasi."""
        paragrafi: list[Paragrafo] = []

        def aggiungi(numero, tipo, testo, riquadro, conf):
            paragrafi.append(Paragrafo(documento_id=documento_id, ordine=len(paragrafi), testo=testo,
                                       numero_pagina=numero, tipo=tipo, riquadro=riquadro, ocr_confidenza=conf))

        unisci = lambda a, b: [min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])]
        titolo = None
        for numero, tipo, testo, riquadro, conf in grezzi:
            if tipo == "titolo":
                if titolo:
                    aggiungi(*titolo)
                titolo = (numero, tipo, testo, riquadro, conf)
                continue
            if titolo and titolo[0] == numero:
                testo, riquadro = f"{titolo[2]}\n{testo}", unisci(titolo[3], riquadro)
            elif titolo:
                aggiungi(*titolo)
            titolo = None
            if len(testo) <= MAX_BLOCCO or tipo == "tabella":
                aggiungi(numero, tipo, testo, riquadro, conf)
                continue
            parte = ""
            for frase in re.split(r"(?<=[.;:])\s+", testo):
                if parte and len(parte) + len(frase) > MAX_BLOCCO:
                    aggiungi(numero, tipo, parte, riquadro, conf)
                    parte = ""
                parte = f"{parte} {frase}".strip()
            if parte:
                aggiungi(numero, tipo, parte, riquadro, conf)
        if titolo:
            aggiungi(*titolo)
        return paragrafi

    @staticmethod
    def _descrivi(doc: Documento, paragrafi: list[Paragrafo], pagine: int) -> None:
        """Tipo, anno e fornitore, usati per i filtri e per riconoscere le bollette periodiche."""
        testo = "\n".join(p.testo for p in paragrafi)
        inizio = testo[:1500].lower()
        punteggi = {tipo: sum(3 * (parola in inizio) + min(testo.lower().count(parola), 3) for parola in parole)
                    for tipo, parole in {
                        "polizza": ("polizza", "assicurat", "premio", "contraente"),
                        "bolletta": ("bolletta", "fattura", "fornitura", "consumi", "totale da pagare"),
                        "contratto": ("contratto", "locazione", "conduttore", "locatore", "le parti"),
                        "lettera": ("raccomandata", "oggetto:", "gentile", "egregio", "spett", "distinti saluti")}.items()}
        migliore = max(punteggi, key=punteggi.get)
        doc.tipo = migliore if punteggi[migliore] >= 4 else "altro"
        anni = [d.year for d in trova_date(testo) if 1990 <= d.year <= date.today().year + 1]
        doc.anno = anni[0] if anni else None
        doc.pagine = pagine
        if doc.tipo == "bolletta":
            m = re.search(r"\b([A-Z][\w&'. ]{1,40}?\s(?:S\.?p\.?A|S\.?r\.?l)\b\.?)", testo)
            nome = m.group(1) if m else testo.strip().split("\n")[0]
            doc.fornitore = re.sub(r"\s+", " ", nome).strip()[:60]

    # --- correzione manuale dei dati OCR (RS-7.16, RS-7.17) ---
    def correggi(self, paragrafo_id: str, testo: str) -> None:
        p = self.archivio.paragrafo(paragrafo_id)
        p.testo = testo.strip()
        if not p.testo:
            raise ValueError("Il testo corretto non può essere vuoto")
        if p.ocr_confidenza is not None:
            p.ocr_confidenza = 1.0  # verificato dall'utente
        doc = self.archivio.documento(p.documento_id)
        vettore = self.modello.vettori([self.testo_indice(doc, p)])[0]
        tutti = [p if q.id == p.id else q for q in self.archivio.paragrafi(doc.id)]
        nuove = self.scadenze.estrai(doc, tutti, solo=p.id)
        self.archivio.correggi_paragrafo(p, vettore)
        for s in self.archivio.scadenze(doc.id):
            if s.evidenza.paragrafo_id != p.id:
                continue
            if s.stato in ("proposta", "in_attesa_ancora"):
                self.archivio.rimuovi_scadenza(s.id)
            elif s.stato == "confermata":
                # Una scadenza confermata non cambia da sola (RS-7.7): si avvisa l'utente.
                s.avvisi = [*s.avvisi, "Il testo di origine è stato corretto: controlla che la data sia ancora giusta."]
                s.evidenza.testo_blocco = p.testo
                self.archivio.salva_scadenza(s)
        for s in nuove:
            self.archivio.salva_scadenza(s)

    def segna_interrotti(self) -> None:
        """Allo sblocco: i documenti rimasti a metà passano in errore e si possono ripetere."""
        for doc in self.archivio.documenti():
            if doc.stato == StatoDocumento.IN_ELABORAZIONE and doc.id not in self.avanzamento:
                self.archivio.segna_errore(doc.id, "Elaborazione interrotta. Premi Riprova per ricominciare.")
