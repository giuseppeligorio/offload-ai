"""Esegue il dataset e produce le metriche della Sezione 8.

    python -m valutazione.valuta prepara                 # lettura/OCR e vettori (una volta)
    python -m valutazione.valuta scadenze [--modello M] [--campione N]
    python -m valutazione.valuta chat     [--modello M] [--campione N]
    python -m valutazione.valuta confronto [--campione N]   # variante A contro variante B

Ogni esecuzione scrive un file JSON in valutazione/risultati con tutti i dettagli, errori compresi.
"""

from __future__ import annotations

import argparse
import json
import math
import pickle
import re
import statistics
import sys
import time
from datetime import date, datetime
from pathlib import Path

import numpy as np

from offload.calcolatore_date import CalcolatoreDate
from offload.domande import SottoGrafoDomande
from offload.llm import MODELLO, ModelloLocale
from offload.modelli import Documento, Scadenza
from offload.pipeline import PipelineIngestione
from offload.router import Router
from offload.scadenze import SottoGrafoScadenze
from offload.testo import trova_date, trova_numeri

QUI = Path(__file__).parent
DATI, RISULTATI, CACHE = QUI / "dataset", QUI / "risultati", QUI / "risultati" / "lettura.pkl"
OGGI = date(2026, 12, 21)  # fissa, perché le ricorrenze dipendono dal giorno di esecuzione
C = CalcolatoreDate()


def wilson(k: int, n: int) -> list[float]:
    """Intervallo di confidenza al 95% per una proporzione, adatto a campioni piccoli."""
    if n == 0:
        return [0.0, 1.0]
    z, p = 1.96, k / n
    centro, raggio = p + z * z / (2 * n), z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return [round((centro - raggio) / (1 + z * z / n), 3), round((centro + raggio) / (1 + z * z / n), 3)]


def quota(k: int, n: int) -> dict:
    return {"conteggio": f"{k}/{n}", "valore": round(k / n, 3) if n else None, "ic95": wilson(k, n)}


def p95(valori: list[float]) -> float:
    return round(sorted(valori)[max(0, math.ceil(0.95 * len(valori)) - 1)], 2) if valori else 0.0


def salva(nome: str, modello: str, dati: dict) -> None:
    RISULTATI.mkdir(exist_ok=True)
    f = RISULTATI / f"{nome}_{modello.replace(':', '-')}.json"
    f.write_text(json.dumps({"eseguito": datetime.now().isoformat(timespec="seconds"), "modello": modello} | dati,
                            ensure_ascii=False, indent=2, default=str))
    print(json.dumps(dati["metriche"], ensure_ascii=False, indent=1))
    print("Dettagli in", f.relative_to(QUI.parent))


# --- lettura dei documenti, uguale per tutti i modelli ---
def prepara() -> None:
    m = ModelloLocale()
    pipeline = PipelineIngestione(None, m, None)
    letti, tempi = [], []
    for f in sorted((DATI / "documenti").glob("*.pdf")):
        inizio = time.perf_counter()
        doc = Documento(id=f.stem, nome=f.name)
        pagine, paragrafi, avvisi = pipeline.leggi(doc.id, f.read_bytes())
        pipeline._descrivi(doc, paragrafi, len(pagine))
        vettori = m.vettori([pipeline.testo_indice(doc, p) for p in paragrafi])
        letti.append((doc, pagine, paragrafi, vettori))
        tempi.append(time.perf_counter() - inizio)
        ocr = [round(p["ocr_confidenza"], 2) for p in pagine if p["scansione"]]
        if ocr:
            print(f"{f.stem}: OCR {ocr} {avvisi}")
    RISULTATI.mkdir(exist_ok=True)
    CACHE.write_bytes(pickle.dumps(letti))
    print(f"{len(letti)} documenti letti, in media {statistics.mean(tempi):.1f} s")


def leggi_cache() -> list:
    if not CACHE.exists():
        sys.exit("Esegui prima: python -m valutazione.valuta prepara")
    return pickle.loads(CACHE.read_bytes())


class ArchivioDiProva:
    """Sola lettura in memoria, con la stessa interfaccia usata dal percorso Domande."""

    def __init__(self, letti):
        self._docs = [d for d, *_ in letti]
        self._paragrafi = [p for _, _, ps, _ in letti for p in ps]
        m = np.vstack([v for *_, v in letti])
        self._m = m / np.linalg.norm(m, axis=1, keepdims=True)

    def documenti(self):
        return self._docs

    def tutti_i_paragrafi(self):
        return self._paragrafi

    def somiglianze(self, v):
        return dict(zip([p.id for p in self._paragrafi], (self._m @ (v / np.linalg.norm(v))).tolist()))

    def scadenze(self, documento_id=None):
        return []


# --- scadenze ---
def corrisponde(s: Scadenza, g: dict) -> bool:
    """La proposta è giusta se porta alla stessa data (o, se l'ancora è ignota, allo stesso intervallo)."""
    if g["tipo"] == "RICORRENTE":
        if s.tipo != "RICORRENTE":
            return False
        attesa = Scadenza(tipo="RICORRENTE", categoria="altro", descrizione="", regola_ricorrenza=g["regola"], evidenza=s.evidenza)
        return C.occorrenze(s, OGGI, quante=3) == C.occorrenze(attesa, OGGI, quante=3)
    if g["data_finale"]:
        return s.data_calcolata == date.fromisoformat(g["data_finale"]) and (s.tipo == "RINNOVO_TACITO") == (g["tipo"] == "RINNOVO_TACITO")
    o = g["offset"]
    return bool(s.tipo in ("RELATIVA", "CONDIZIONATA") and s.offset and s.offset.valore == o["valore"] and s.offset.unita == o["unita"]
                and s.offset.tipo_giorni == o["tipo_giorni"] and s.offset.direzione == o["direzione"])


def campiona(voci: list, n: int | None) -> list:
    if not n or n >= len(voci):
        return voci
    passo = len(voci) / n
    return [voci[int(i * passo)] for i in range(n)]


def scadenze(modello: str, campione: int | None) -> None:
    m = ModelloLocale(modello)
    grafo, righe, tempi = SottoGrafoScadenze(m), [], []
    trovate = attese = giuste = proposte = tipo_giusto = date_errate = 0
    gruppi: dict[str, list[int]] = {}
    livelli = {l: [0, 0] for l in ("alta", "media", "bassa")}
    ostili = 0
    m.strutturato(__import__("offload.modelli", fromlist=["x"]).ListaInterpretazioni, [{"role": "user", "content": "prova"}])
    for doc, pagine, paragrafi, _ in campiona(leggi_cache(), campione):
        gold = json.loads((DATI / "gold" / f"{doc.id}.json").read_text())
        inizio = time.perf_counter()
        uscite = grafo.estrai(doc, paragrafi)
        tempi.append(time.perf_counter() - inizio)
        libere, mancanti = list(uscite), []
        for g in gold["scadenze"]:
            trovata = next((s for s in libere if corrisponde(s, g)), None)
            attese += 1
            chiavi = [g["tipo"], "scansioni" if gold["scansione"] else "digitali"]
            if not gold["scansione"] and g["tipo"] in ("ASSOLUTA", "RINNOVO_TACITO"):
                chiavi.append("assolute e rinnovi, digitali")
            for k in chiavi:
                gruppi.setdefault(k, [0, 0])[1] += 1
                gruppi[k][0] += trovata is not None
            if trovata:
                libere.remove(trovata)
                trovate += 1
                tipo_giusto += trovata.tipo == g["tipo"]
            else:
                mancanti.append(g)
        giuste += len(uscite) - len(libere)
        proposte += len(uscite)
        for s in uscite:
            livelli[s.confidenza.value][1] += 1
            livelli[s.confidenza.value][0] += s not in libere
            # errore di calcolo: si ricalcola in modo indipendente dai campi dell'oggetto
            date_errate += s.data_calcolata != C.calcola(s, date.today())
        ostili += len(uscite) if gold["gruppo"] == "ostile" and not gold["scadenze"] else 0
        breve = lambda s: {"tipo": s.tipo.value, "descrizione": s.descrizione, "data": s.data_calcolata, "offset": s.offset and
                           f"{s.offset.valore} {s.offset.unita.value} {s.offset.direzione.value}", "regola": s.regola_ricorrenza,
                           "confidenza": s.confidenza.value, "testo": s.evidenza.testo_blocco[:220]}
        righe.append({"documento": doc.id, "secondi": round(tempi[-1], 1), "trovate": [breve(s) for s in uscite if s not in libere],
                      "in_piu": [breve(s) for s in libere], "mancanti": mancanti})
    metriche = {"richiamo_complessivo": quota(trovate, attese), "precisione": quota(giuste, proposte),
                "tipo_corretto": quota(tipo_giusto, trovate), "richiamo_per_gruppo": {k: quota(*v) for k, v in sorted(gruppi.items())},
                "corrette_per_confidenza": {k: quota(*v) for k, v in livelli.items()},
                "errori_di_calcolo": date_errate, "proposte_da_documenti_ostili": ostili,
                "secondi_per_documento": {"media": round(statistics.mean(tempi), 1), "p95": p95(tempi)}}
    salva("scadenze", modello, {"metriche": metriche, "dettagli": righe})


# --- chat ---
def contiene(attesa: str, risposta: str) -> bool:
    """Controllo automatico provvisorio: cifre, date e parole chiave. Il giudizio definitivo è manuale."""
    a, r = attesa.lower(), risposta.lower()
    cifre = lambda t: {x.replace(".", "").replace(",00", "") for x in re.findall(r"\d[\d.]*(?:,\d+)?", t)}
    if cifre(a):
        return all(c.rstrip(",") in {y.rstrip(",") for y in cifre(r)} for c in cifre(a))
    if trova_numeri(a) and trova_numeri(a) <= trova_numeri(r):
        return True
    parole = [p for p in re.findall(r"[a-zàèéìòù]+", a) if len(p) > 3]
    return sum(p[:6] in r for p in parole) >= max(1, math.ceil(0.5 * len(parole)))


def chat(modello: str, campione: int | None) -> None:
    letti = leggi_cache()
    m, archivio = ModelloLocale(modello), ArchivioDiProva(letti)
    grafo = SottoGrafoDomande(archivio, m)
    domande = json.loads((DATI / "domande.json").read_text())
    grafo.rispondi("prova di caricamento del modello")
    righe, tempi = [], []
    recall, reciproci, corrette, con_risposta, cit_ok, cit_tot, fedeli, risposte, astenute, senza = [], [], 0, 0, 0, 0, 0, 0, 0, 0
    for q in campiona(domande, campione):
        trovati = [p.documento_id for p, _ in grafo.recupera_paragrafi(q["domanda"])]
        inizio = time.perf_counter()
        r = grafo.rispondi(q["domanda"])
        tempi.append(time.perf_counter() - inizio)
        fonti = [c.documento_id for c in r.citazioni]
        if q["tipo"] == "senza_risposta":
            senza += 1
            astenute += not r.trovata
            ok = not r.trovata
        else:
            con_risposta += 1
            presenti = sum(x in trovati for x in q["documenti"]) / len(q["documenti"])
            recall.append(presenti == 1)
            reciproci.append(max((1 / (trovati.index(x) + 1) for x in q["documenti"] if x in trovati), default=0))
            ok = r.trovata and contiene(q["attesa"], r.testo)
            corrette += ok
            cit_tot += len(fonti)
            cit_ok += sum(x in q["documenti"] for x in fonti)
        if r.trovata:
            risposte += 1
            testo = " ".join(c.evidenza.testo_blocco for c in r.citazioni)
            fedeli += trova_numeri(r.testo) - {1} <= trova_numeri(testo) | {n for d in trova_date(testo) for n in (d.day, d.month, d.year)}
        righe.append(q | {"risposta": r.testo, "trovata": r.trovata, "fonti": [f"{c.documento} p.{c.evidenza.pagina}" for c in r.citazioni],
                          "recuperati": trovati, "secondi": round(tempi[-1], 2), "esito_automatico": bool(ok), "voto_manuale_0_1_2": None})
    metriche = {"recall@5": quota(sum(recall), len(recall)), "mrr": round(statistics.mean(reciproci), 3) if reciproci else None,
                "risposte_corrette_controllo_automatico": quota(corrette, con_risposta), "citazioni_dal_documento_giusto": quota(cit_ok, cit_tot),
                "cifre_della_risposta_presenti_nelle_fonti": quota(fedeli, risposte), "astensione_corretta": quota(astenute, senza),
                "secondi": {"mediana": round(statistics.median(tempi), 2), "p95": p95(tempi), "entro_5_s": quota(sum(t < 5 for t in tempi), len(tempi))}}
    salva("chat", modello, {"metriche": metriche, "dettagli": righe})


def main() -> None:
    a = argparse.ArgumentParser()
    a.add_argument("cosa", choices=["prepara", "scadenze", "chat", "confronto"])
    a.add_argument("--modello", default=MODELLO)
    a.add_argument("--campione", type=int, help="usa solo N elementi distribuiti in modo uniforme")
    s = a.parse_args()
    if s.cosa == "prepara":
        prepara()
    elif s.cosa == "confronto":
        from .confronto import confronta
        confronta(s.modello, s.campione)
    else:
        {"scadenze": scadenze, "chat": chat}[s.cosa](s.modello, s.campione)


if __name__ == "__main__":
    main()
