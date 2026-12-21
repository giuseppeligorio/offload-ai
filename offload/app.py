"""Backend locale: espone i servizi all'interfaccia web. In ascolto solo su questo computer."""

from __future__ import annotations

import asyncio
import base64
import contextlib
import hmac
import secrets
import time
import uuid
from datetime import date
from pathlib import Path

import pymupdf
from fastapi import FastAPI, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ValidationError

from . import __version__, avvio_automatico
from .archivio import ArchivioBloccato, DocumentoGiaPresente, FileManomesso, GestoreArchivio, PassphraseErrata
from .domande import Scambio, SottoGrafoDomande
from .gestore_scadenze import GestoreScadenze, OperazioneNonValida
from .llm import ModelloLocale, ModelloNonDisponibile
from .modelli import Risposta, Scadenza, StatoDocumento, StatoScadenza, TipoScadenza
from .percorsi import cartella_dati, cartella_sincronizzata, disco_cifrato
from .pipeline import PDFNonValido, PipelineIngestione, controlla_pdf
from .rete import connessioni_esterne
from .router import Assistente, Router
from .scadenze import SottoGrafoScadenze, domanda_ancora

STATICI = Path(__file__).parent / "static"
MAX_BYTE = 50 * 1024 * 1024
MIN_PASSPHRASE = 10
PUBBLICHE = {"/api/stato", "/api/crea", "/api/sblocca", "/api/sblocca-portachiavi"}
DA_RIVEDERE = (StatoScadenza.PROPOSTA, StatoScadenza.IN_ATTESA_ANCORA)
AVVISO_LEGALE = ("Offload segnala ciò che il testo dice e calcola le date: non fornisce interpretazione legale. "
                 "La responsabilità della lettura resta a te.")


class Accesso(BaseModel):
    passphrase: str
    ricorda: bool = False


class NuovoAccesso(Accesso):
    passphrase: str = Field(min_length=MIN_PASSPHRASE)


class Testo(BaseModel):
    testo: str = Field(min_length=1, max_length=5000, pattern=r"\S")


class Giorno(BaseModel):
    data: date


class Esportazione(BaseModel):
    titoli_generici: bool = True


class Conferma(BaseModel):
    conferma: str


class Portachiavi:
    """Opzione spiegata nell'interfaccia: chi sblocca la sessione del computer sblocca anche l'archivio (RS-12.19)."""

    def __init__(self, cartella: Path):
        self.conto = str(cartella)

    def _keyring(self):
        import keyring
        return keyring

    def leggi(self) -> bytes | None:
        try:
            valore = self._keyring().get_password("Offload AI", self.conto)
        except Exception:  # noqa: BLE001 - portachiavi assente o negato
            return None
        return base64.b64decode(valore) if valore else None

    def salva(self, chiave: bytes) -> None:
        self._keyring().set_password("Offload AI", self.conto, base64.b64encode(chiave).decode())

    def cancella(self) -> None:
        with contextlib.suppress(Exception):
            self._keyring().delete_password("Offload AI", self.conto)


def crea_app(cartella: Path | None = None, modello: ModelloLocale | None = None,
             portachiavi: Portachiavi | None = None) -> FastAPI:
    cartella = cartella or cartella_dati()
    modello = modello or ModelloLocale()
    portachiavi = portachiavi or Portachiavi(cartella)
    archivio = GestoreArchivio(cartella)
    sotto_scadenze = SottoGrafoScadenze(modello)
    pipeline = PipelineIngestione(archivio, modello, sotto_scadenze)
    gestore = GestoreScadenze(archivio, sotto_scadenze)
    assistente = Assistente(Router(modello), SottoGrafoDomande(archivio, modello), sotto_scadenze, archivio)
    pipeline.al_termine = lambda doc: gestore.suggerisci_ricorrenza(doc.id)
    conversazione = uuid.uuid4().hex  # ogni avvio dell'app apre una chat pulita; bloccare e sbloccare non la chiude
    sessione = {"token": None, "attivita": time.monotonic(), "portachiavi": None}

    def blocca() -> None:
        archivio.blocca()
        sessione["token"] = None

    async def sorveglia() -> None:
        while True:
            await asyncio.sleep(5)
            if archivio.sbloccato and not pipeline.occupata:
                minuti = gestore.impostazioni()["minuti_blocco"]
                if time.monotonic() - sessione["attivita"] > minuti * 60:
                    blocca()

    @contextlib.asynccontextmanager
    async def ciclo_vita(_: FastAPI):
        compito = asyncio.create_task(sorveglia())
        yield
        compito.cancel()
        archivio.blocca()

    app = FastAPI(title="Offload AI", version=__version__, lifespan=ciclo_vita, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.archivio, app.state.pipeline, app.state.gestore, app.state.sessione = archivio, pipeline, gestore, sessione

    # --- protezione delle richieste (RS-12.2) ---
    @app.middleware("http")
    async def proteggi(request: Request, successivo):
        host = request.headers.get("host", "")
        origine = request.headers.get("origin")
        cliente = request.client.host if request.client else ""
        if (host.rsplit(":", 1)[0] not in ("127.0.0.1", "localhost") or cliente not in ("127.0.0.1", "::1", "testclient")
                or (origine is not None and origine not in (f"http://{host}",))
                or request.headers.get("sec-fetch-site", "same-origin") not in ("same-origin", "none")):
            return JSONResponse({"detail": "Richiesta rifiutata: Offload risponde solo a questo computer."}, 403)
        percorso = request.url.path
        if percorso.startswith("/api/") and percorso not in PUBBLICHE:
            if not archivio.sbloccato:
                return JSONResponse({"detail": "L'archivio è bloccato. Inserisci la password."}, 423)
            if not hmac.compare_digest(request.cookies.get("offload_sessione", ""), sessione["token"] or "-"):
                return JSONResponse({"detail": "Sessione non riconosciuta. Inserisci la password."}, 423)
            if not request.headers.get("x-sfondo"):
                sessione["attivita"] = time.monotonic()
        risposta = await successivo(request)
        risposta.headers.update({
            "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer",
            "Content-Security-Policy": "default-src 'self'; img-src 'self' blob:; frame-ancestors 'none'; form-action 'self'"})
        return risposta

    errori = {ArchivioBloccato: (423, None), PassphraseErrata: (401, None), ModelloNonDisponibile: (503, None),
              FileManomesso: (409, None), OperazioneNonValida: (400, None),
              KeyError: (404, "Elemento non trovato: forse è stato eliminato. Aggiorna la pagina."),
              ValidationError: (400, "Alcuni valori non sono validi. Controlla i campi e riprova.")}
    for classe, (codice, testo) in errori.items():
        app.add_exception_handler(classe, lambda _, e, c=codice, t=testo: JSONResponse({"detail": t or str(e)}, c))

    # --- accesso ---
    @app.get("/api/stato")
    def stato():
        esterne = connessioni_esterne()
        base = {"versione": __version__, "esiste": archivio.esiste, "sbloccato": archivio.sbloccato,
                "tutto_in_locale": not esterne, "connessioni_esterne": esterne, "modello": modello.stato(),
                "avviso_legale": AVVISO_LEGALE, "minimo_passphrase": MIN_PASSPHRASE}
        if not archivio.sbloccato:
            if sessione["portachiavi"] is None:
                sessione["portachiavi"] = archivio.esiste and portachiavi.leggi() is not None
            return base | {"portachiavi": sessione["portachiavi"], "disco_cifrato": disco_cifrato(),
                           "cartella_sincronizzata": cartella_sincronizzata(cartella)}
        return base | {"da_rivedere": sum(s.stato in DA_RIVEDERE for s in archivio.scadenze()),
                       "avanzamento": pipeline.avanzamento}

    def apri_sessione(risposta: Response) -> dict:
        sessione["token"], sessione["attivita"] = sessione["token"] or secrets.token_urlsafe(32), time.monotonic()
        risposta.set_cookie("offload_sessione", sessione["token"], httponly=True, samesite="strict")
        if not pipeline.occupata:
            pipeline.segna_interrotti()
        gestore.allo_sblocco()
        return {"ok": True}

    def ricorda(chiave: bytes) -> None:
        portachiavi.salva(chiave)
        sessione["portachiavi"] = True

    @app.post("/api/crea")
    def crea(dati: NuovoAccesso, risposta: Response):
        if archivio.esiste:
            raise HTTPException(409, "L'archivio esiste già: inserisci la password scelta la prima volta.")
        chiave = archivio.crea(dati.passphrase)
        if dati.ricorda:
            ricorda(chiave)
        return apri_sessione(risposta)

    @app.post("/api/sblocca")
    def sblocca(dati: Accesso, risposta: Response):
        if not archivio.esiste:
            raise HTTPException(409, "Non c'è ancora un archivio: scegli prima una password.")
        if archivio.sbloccato:
            if not archivio.verifica(dati.passphrase):
                raise PassphraseErrata("La password non è corretta")
        else:
            chiave = archivio.sblocca(dati.passphrase)
            if dati.ricorda:
                ricorda(chiave)
        return apri_sessione(risposta)

    @app.post("/api/sblocca-portachiavi")
    def sblocca_portachiavi(risposta: Response):
        chiave = portachiavi.leggi()
        if chiave is None:
            raise HTTPException(404, "Nessuna chiave nel portachiavi: usa la password.")
        if not archivio.sbloccato:
            archivio.sblocca_con_chiave(chiave)
        return apri_sessione(risposta)

    @app.delete("/api/portachiavi")
    def dimentica_portachiavi():
        portachiavi.cancella()
        sessione["portachiavi"] = False
        return {"ok": True}

    @app.post("/api/blocca")
    def comando_blocca():
        blocca()
        return {"ok": True}

    # --- documenti ---
    @app.get("/api/documenti")
    def documenti():
        return [d.model_dump(mode="json") | {"avanzamento": pipeline.avanzamento.get(d.id)} for d in archivio.documenti()]

    @app.post("/api/documenti")
    def carica(files: list[UploadFile]):
        esiti = []
        for f in files:
            nome = Path((f.filename or "documento.pdf").replace("\\", "/")).name[:150]
            dati = f.file.read(MAX_BYTE + 1)
            try:
                if len(dati) > MAX_BYTE:
                    raise PDFNonValido("Il file supera 50 MB. Dividilo in più parti e riprova.")
                controlla_pdf(dati)
            except PDFNonValido as errore:
                esiti.append({"nome": nome, "accettato": False, "motivo": str(errore)})
                continue
            try:
                doc = archivio.salva_documento(dati, nome)
            except DocumentoGiaPresente as errore:
                gia = errore.documento
                motivo = "c'è già" if gia.nome == nome else f"c'è già con il nome «{gia.nome}»"
                motivo += ". La lettura non era riuscita: premi «Riprova» nell'elenco." if gia.stato == StatoDocumento.ERRORE else ", non l'ho aggiunto di nuovo."
                esiti.append({"nome": nome, "accettato": False, "motivo": motivo, "doppione": gia.id})
                continue
            pipeline.accoda(doc.id)
            esiti.append({"nome": nome, "accettato": True, "id": doc.id})
        return esiti

    @app.post("/api/documenti/{id}/riprova")
    def riprova(id: str):
        doc = archivio.documento(id)
        if doc.stato != "errore":
            raise HTTPException(400, "Il documento è già stato elaborato.")
        doc.stato, doc.errore = StatoDocumento.IN_ELABORAZIONE, None
        archivio.aggiorna_documento(doc)
        pipeline.accoda(id)
        return {"ok": True}

    @app.post("/api/documenti/{id}/scansione-completa")
    def scansione_completa(id: str):
        if archivio.documento(id).stato != "pronto":
            raise HTTPException(400, "Aspetta che il documento sia pronto.")
        pipeline.accoda(id, completa=True)
        return {"ok": True}

    @app.get("/api/documenti/{id}/riepilogo-eliminazione")
    def riepilogo(id: str):
        return archivio.riepilogo_eliminazione(id)

    @app.delete("/api/documenti/{id}")
    def elimina(id: str):
        if id in pipeline.avanzamento:
            raise HTTPException(409, "Il documento è in elaborazione: aspetta che finisca e riprova.")
        archivio.documento(id)
        archivio.elimina(id)
        return {"ok": True}

    @app.get("/api/documenti/{id}/contenuto")
    def contenuto(id: str):
        pagine = [{k: v for k, v in p.items() if k != "parole"} | {
            "incerte": [w for w in p["parole"] if w["confidenza"] < 0.6]} for p in archivio.pagine(id)]
        return {"documento": archivio.documento(id).model_dump(mode="json"), "pagine": pagine,
                "paragrafi": [p.model_dump(mode="json") for p in archivio.paragrafi(id)]}

    @app.get("/api/documenti/{id}/pagine/{numero}.png")
    def immagine_pagina(id: str, numero: int):
        with pymupdf.open(stream=archivio.leggi_pdf(id), filetype="pdf") as pdf:
            if not 1 <= numero <= pdf.page_count:
                raise KeyError(numero)
            return Response(pdf[numero - 1].get_pixmap(dpi=130).tobytes("png"), media_type="image/png")

    @app.patch("/api/paragrafi/{id}")
    def correggi(id: str, dati: Testo):
        pipeline.correggi(id, dati.testo)
        return archivio.paragrafo(id).model_dump(mode="json")

    # --- scadenze ---
    def scheda(s: Scadenza) -> dict:
        calc, oggi = gestore.calcolatore, date.today()
        rinnovo = calc.fine_rinnovo(s)
        confermata = s.stato == StatoScadenza.CONFERMATA
        promemoria = (archivio.promemoria(s.id) if confermata else gestore.crea_promemoria(s) if s.data_calcolata else [])
        prossimi = [p for p in promemoria if p.data_evento == s.data_calcolata]
        serie = gestore.anteprima(s) if s.tipo == TipoScadenza.RICORRENTE else []
        weekend = s.data_calcolata and s.data_calcolata.weekday() >= 5
        return s.model_dump(mode="json") | {
            "documento": archivio.documento(s.documento_id).nome if s.documento_id else "Messaggio in chat",
            "calcolo": calc.spiega(s), "domanda": domanda_ancora(s), "anteprima": [d.isoformat() for d in serie],
            "data_contratto": s.ancora.data.isoformat() if s.tipo == TipoScadenza.RINNOVO_TACITO and s.ancora and s.ancora.data else None,
            "conseguenza": (f"Se non disdici entro il {s.data_calcolata:%d/%m/%Y}, il contratto si rinnova fino al {rinnovo:%d/%m/%Y}."
                            if rinnovo and s.data_calcolata else None),
            "promemoria": [p.istante.isoformat() for p in prossimi],
            "nota_weekend": (f"Cade di {'sabato' if s.data_calcolata.weekday() == 5 else 'domenica'}: riceverai un avviso anche "
                             f"il {calc.lavorativo_precedente(s.data_calcolata):%d/%m/%Y}." if weekend else None),
            "superata": bool(confermata and s.data_calcolata and s.data_calcolata < oggi)}

    @app.get("/api/scadenze")
    def scadenze():
        schede = []
        for s in archivio.scadenze():
            with contextlib.suppress(KeyError):  # il documento è stato eliminato proprio adesso
                schede.append(scheda(s))
        return schede

    @app.get("/api/scadenze/{id}")
    def una_scadenza(id: str):
        return scheda(archivio.scadenza(id))

    @app.post("/api/scadenze/{id}/ancora")
    def ancora(id: str, dati: Giorno):
        return scheda(gestore.fornisci_ancora(id, dati.data))

    @app.post("/api/scadenze/{id}/annulla-fatto")
    def annulla_fatto(id: str, dati: Giorno):
        return scheda(gestore.annulla_fatto(id, dati.data))

    @app.post("/api/scadenze/{id}/{azione}")
    def azione_scadenza(id: str, azione: str):
        azioni = {"conferma": gestore.conferma, "scarta": gestore.scarta, "annulla": gestore.annulla, "completa": gestore.completa}
        if azione not in azioni:
            raise HTTPException(404, "Azione sconosciuta.")
        return scheda(azioni[azione](id))

    @app.patch("/api/scadenze/{id}")
    def modifica(id: str, dati: dict):
        return scheda(gestore.modifica(id, dati))

    # --- chat e ricerca ---
    @app.get("/api/chat")
    def chat_di_ora():
        return archivio.messaggi(conversazione)

    @app.get("/api/chat/cronologia")
    def cronologia():
        return [c for c in archivio.conversazioni() if c["id"] != conversazione]

    @app.get("/api/chat/cronologia/{id}")
    def vecchia_chat(id: str):
        if not (trovati := archivio.messaggi(id)):
            raise KeyError(id)
        return trovati

    fase_chat = {"fase": ""}
    assistente.domande.segnala = lambda fase: fase_chat.update(fase=fase)

    def ultimo_scambio() -> Scambio | None:
        """L'ultima risposta data davvero: se l'ultima era «non trovo», vale quella prima."""
        recenti = archivio.messaggi(conversazione)[-4:]
        for domanda, risposta in reversed(list(zip(recenti, recenti[1:]))):
            if domanda["ruolo"] == "utente" and risposta["ruolo"] == "offload" and (risposta["dati"] or {}).get("trovata"):
                return Scambio(domanda=domanda["testo"], risposta=Risposta.model_validate(risposta["dati"]))
        return None

    @app.get("/api/chat/fase")
    def fase():
        return fase_chat

    @app.post("/api/chat")
    def chat(dati: Testo):
        fase_chat["fase"] = ""
        risposta = assistente.rispondi(dati.testo.strip(), ultimo_scambio())
        for s in risposta.scadenze:
            if s.documento_id is None and s.stato in DA_RIVEDERE:
                archivio.salva_scadenza(s)  # solo una bozza da rivedere, mai un evento
        esito = risposta.model_dump(mode="json")
        archivio.aggiungi_messaggio("utente", dati.testo.strip(), conversazione=conversazione)
        archivio.aggiungi_messaggio("offload", risposta.testo, esito, conversazione)
        return esito

    @app.delete("/api/chat")
    def svuota_chat():
        archivio.svuota_chat()
        return {"ok": True}

    @app.post("/api/ricerca")
    def ricerca(dati: Testo):
        q = dati.testo.lower().strip()
        docs = archivio.documenti()
        nomi = {d.id: d.nome for d in docs}
        estratto = lambda t: t[max(0, t.lower().find(q) - 40):][:140].replace("\n", " ")
        return {"documenti": [{"id": d.id, "nome": d.nome} for d in docs if q in d.nome.lower()][:8],
                "paragrafi": [{"id": p.id, "documento_id": p.documento_id, "documento": nomi[p.documento_id],
                               "pagina": p.numero_pagina, "estratto": estratto(p.testo)}
                              for p in archivio.tutti_i_paragrafi() if q in p.testo.lower()][:12],
                "scadenze": [{"id": s.id, "descrizione": s.descrizione, "stato": s.stato, "data": s.data_calcolata}
                             for s in archivio.scadenze() if q in s.descrizione.lower()][:8],
                "chat": [{"id": m["id"], "estratto": estratto(m["testo"]), "conversazione": m["conversazione"] if m["conversazione"] != conversazione else None}
                         for m in reversed(archivio.messaggi()) if q in m["testo"].lower()][:8]}

    # --- impostazioni, esportazione, cancellazione ---
    @app.get("/api/impostazioni")
    def impostazioni():
        return gestore.impostazioni() | {"avvio_automatico": avvio_automatico.attivo(), "cartella_dati": str(cartella),
                                         "modello": modello.modello,
                                         "notifiche_negate": archivio.registro.leggi_stato("notifiche_autorizzate") == "False",
                                         "portachiavi": portachiavi.leggi() is not None}

    @app.put("/api/impostazioni")
    def salva_impostazioni(valori: dict):
        return gestore.aggiorna_impostazioni(valori)

    @app.post("/api/avvio-automatico")
    def attiva_avvio():
        avvio_automatico.attiva()
        return {"attivo": True}

    @app.delete("/api/avvio-automatico")
    def disattiva_avvio():
        avvio_automatico.disattiva()
        return {"attivo": False}

    @app.post("/api/esporta/ics")
    def esporta_ics(dati: Esportazione):
        return Response(gestore.esporta_ics(dati.titoli_generici), media_type="text/calendar",
                        headers={"Content-Disposition": 'attachment; filename="offload-scadenze.ics"'})

    @app.post("/api/esporta/tutto")
    def esporta_tutto(dati: NuovoAccesso):
        return Response(archivio.esporta_cifrato(dati.passphrase), media_type="application/octet-stream",
                        headers={"Content-Disposition": 'attachment; filename="offload-archivio.offload"'})

    @app.post("/api/cancella-tutto")
    def cancella_tutto(dati: Conferma):
        if dati.conferma != "CANCELLA":
            raise HTTPException(400, "Per confermare scrivi CANCELLA in maiuscolo.")
        if pipeline.occupata:
            raise HTTPException(409, "C'è un documento in elaborazione: aspetta che finisca e riprova.")
        archivio.cancella_tutto()
        portachiavi.cancella()
        sessione.update(token=None, portachiavi=None)
        return {"ok": True}

    @app.get("/")
    def pagina():
        return FileResponse(STATICI / "index.html")

    app.mount("/", StaticFiles(directory=STATICI), name="statici")
    return app
