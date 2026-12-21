"""GestoreArchivio: punto unico di accesso all'archivio cifrato (RS-12.3 - RS-12.17, RS-14)."""

from __future__ import annotations

import base64
import hmac
import io
import json
import os
import shutil
import threading
import time
import zipfile
from datetime import datetime
from pathlib import Path

import numpy as np
import sqlcipher3
from argon2.low_level import Type, hash_secret_raw
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from .modelli import Documento, Paragrafo, Promemoria, Scadenza, StatoDocumento
from .registro import Registro

# I messaggi scritti prima della cronologia non hanno una conversazione: si raccolgono per giorno.
_CONVERSAZIONE = "coalesce(conversazione, 'giorno-' || substr(istante, 1, 10))"

SCHEMA = """
CREATE TABLE IF NOT EXISTS documenti(id TEXT PRIMARY KEY, dati TEXT NOT NULL, chiave BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS pagine(
  documento_id TEXT NOT NULL REFERENCES documenti(id) ON DELETE CASCADE,
  numero INTEGER NOT NULL, scansione INTEGER NOT NULL, ocr_confidenza REAL, parole TEXT,
  PRIMARY KEY(documento_id, numero));
CREATE TABLE IF NOT EXISTS paragrafi(
  id TEXT PRIMARY KEY, documento_id TEXT NOT NULL REFERENCES documenti(id) ON DELETE CASCADE,
  ordine INTEGER NOT NULL, dati TEXT NOT NULL, embedding BLOB);
CREATE INDEX IF NOT EXISTS paragrafi_doc ON paragrafi(documento_id, ordine);
CREATE TABLE IF NOT EXISTS scadenze(
  id TEXT PRIMARY KEY, documento_id TEXT REFERENCES documenti(id) ON DELETE CASCADE,
  stato TEXT NOT NULL, data TEXT, dati TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS promemoria(
  id TEXT PRIMARY KEY, scadenza_id TEXT NOT NULL REFERENCES scadenze(id) ON DELETE CASCADE, dati TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS messaggi(id INTEGER PRIMARY KEY AUTOINCREMENT, ruolo TEXT NOT NULL,
  testo TEXT NOT NULL, dati TEXT, istante TEXT NOT NULL, conversazione TEXT);
CREATE TABLE IF NOT EXISTS impostazioni(chiave TEXT PRIMARY KEY, valore TEXT NOT NULL);
"""

MEMORIA_KIB = 256 * 1024
SECONDI_KDF = 0.6  # RS-12.7 chiede almeno 0,5 s per tentativo


class DocumentoGiaPresente(Exception):
    def __init__(self, documento: Documento):
        super().__init__(f"«{documento.nome}» è già nell'archivio")
        self.documento = documento


class ArchivioBloccato(Exception):
    pass


class PassphraseErrata(Exception):
    pass


class FileManomesso(Exception):
    pass


def _argon(passphrase: str, sale: bytes, giri: int, memoria: int) -> bytes:
    return hash_secret_raw(passphrase.encode(), sale, time_cost=giri, memory_cost=memoria, parallelism=1,
                           hash_len=32, type=Type.ID)


def _calibra_giri(memoria: int) -> int:
    """Numero di passate di Argon2id che costa almeno SECONDI_KDF su questo computer."""
    giri = 2
    while True:
        inizio = time.perf_counter()
        _argon("calibrazione", b"0" * 16, giri, memoria)
        durata = time.perf_counter() - inizio
        if durata >= SECONDI_KDF:
            return giri
        giri = max(giri + 1, int(giri * SECONDI_KDF * 1.15 / durata) + 1)


def _sottochiave(principale: bytes, scopo: str) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=f"offload/{scopo}".encode()).derive(principale)


class GestoreArchivio:
    def __init__(self, cartella: Path):
        self.cartella = cartella
        self.registro = Registro(cartella)
        self._lucchetto = threading.RLock()
        self._db = None
        self._chiave_file: bytes | None = None
        self._ids: list[str] = []
        self._matrice: np.ndarray | None = None

    # --- accesso ---
    @property
    def _kdf(self) -> Path:
        return self.cartella / "kdf.json"

    @property
    def esiste(self) -> bool:
        return self._kdf.exists()

    @property
    def sbloccato(self) -> bool:
        return self._db is not None

    def crea(self, passphrase: str) -> bytes:
        if self.esiste:
            raise FileExistsError("L'archivio esiste già")
        parametri = {"sale": base64.b64encode(os.urandom(16)).decode(), "giri": _calibra_giri(MEMORIA_KIB), "memoria": MEMORIA_KIB}
        chiave = _argon(passphrase, base64.b64decode(parametri["sale"]), parametri["giri"], parametri["memoria"])
        (self.cartella / "file").mkdir(mode=0o700, exist_ok=True)
        self._apri(chiave)
        provvisorio = self._kdf.with_suffix(".tmp")
        provvisorio.write_text(json.dumps(parametri))
        provvisorio.chmod(0o600)
        provvisorio.replace(self._kdf)
        return chiave

    def sblocca(self, passphrase: str) -> bytes:
        p = json.loads(self._kdf.read_text())
        chiave = _argon(passphrase, base64.b64decode(p["sale"]), p["giri"], p["memoria"])
        self._apri(chiave)
        return chiave

    def verifica(self, passphrase: str) -> bool:
        """Controlla la passphrase ad archivio già aperto, senza riaprirlo."""
        p = json.loads(self._kdf.read_text())
        chiave = _argon(passphrase, base64.b64decode(p["sale"]), p["giri"], p["memoria"])
        return self._chiave_file is not None and hmac.compare_digest(_sottochiave(chiave, "file"), self._chiave_file)

    def sblocca_con_chiave(self, chiave: bytes) -> None:
        self._apri(chiave)

    def _apri(self, principale: bytes) -> None:
        with self._lucchetto:
            db = sqlcipher3.connect(str(self.cartella / "archivio.db"), check_same_thread=False, timeout=10)
            try:
                db.execute(f"PRAGMA key=\"x'{_sottochiave(principale, 'database').hex()}'\"")
                db.execute("SELECT count(*) FROM sqlite_master").fetchone()
            except sqlcipher3.DatabaseError as errore:
                db.close()
                raise PassphraseErrata("La password non è corretta") from errore
            db.row_factory = sqlcipher3.Row
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("PRAGMA secure_delete=ON")
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("PRAGMA temp_store=MEMORY")
            db.executescript(SCHEMA)
            if "conversazione" not in {r["name"] for r in db.execute("PRAGMA table_info(messaggi)")}:
                db.execute("ALTER TABLE messaggi ADD COLUMN conversazione TEXT")  # archivi creati prima della cronologia
            db.commit()
            (self.cartella / "archivio.db").chmod(0o600)
            self._db = db
            self._chiave_file = _sottochiave(principale, "file")
            self._carica_indice()

    def blocca(self) -> None:
        with self._lucchetto:
            if self._db is not None:
                self._db.close()
            self._db = None
            self._chiave_file = None
            self._ids, self._matrice = [], None

    def _conn(self):
        if self._db is None:
            raise ArchivioBloccato("L'archivio è bloccato")
        return self._db

    def _leggi(self, sql: str, parametri: tuple = ()) -> list:
        with self._lucchetto:
            return self._conn().execute(sql, parametri).fetchall()

    # --- documenti ---
    def salva_documento(self, pdf: bytes, nome: str) -> Documento:
        with self._lucchetto:
            db = self._conn()
            if uguale := self._doppione(pdf):
                raise DocumentoGiaPresente(uguale)
            doc = Documento(nome=nome)
            chiave = AESGCM.generate_key(256)
            nonce = os.urandom(12)
            involucro = os.urandom(12)
            percorso = self._percorso_file(doc.id)
            provvisorio = percorso.with_suffix(".tmp")
            provvisorio.write_bytes(nonce + AESGCM(chiave).encrypt(nonce, pdf, doc.id.encode()))
            provvisorio.replace(percorso)
            cifrata = involucro + AESGCM(self._chiave_file).encrypt(involucro, chiave, doc.id.encode())
            with db:
                db.execute("INSERT INTO documenti VALUES(?,?,?)", (doc.id, doc.model_dump_json(), cifrata))
            return doc

    def _doppione(self, pdf: bytes) -> Documento | None:
        """Lo stesso file, anche con un altro nome. Si decifrano solo i documenti con la stessa lunghezza."""
        for doc in self.documenti():
            try:
                if self._percorso_file(doc.id).stat().st_size == len(pdf) + 28 and self.leggi_pdf(doc.id) == pdf:  # 12 di nonce, 16 di controllo
                    return doc
            except (FileManomesso, FileNotFoundError):
                continue
        return None

    def _percorso_file(self, documento_id: str) -> Path:
        return self.cartella / "file" / f"{documento_id}.bin"

    def leggi_pdf(self, documento_id: str) -> bytes:
        righe = self._leggi("SELECT chiave FROM documenti WHERE id=?", (documento_id,))
        if not righe:
            raise KeyError(documento_id)
        cifrata = righe[0]["chiave"]
        try:
            dati = self._percorso_file(documento_id).read_bytes()
            chiave = AESGCM(self._chiave_file).decrypt(cifrata[:12], cifrata[12:], documento_id.encode())
            return AESGCM(chiave).decrypt(dati[:12], dati[12:], documento_id.encode())
        except (InvalidTag, FileNotFoundError, ValueError) as errore:
            raise FileManomesso("Il file originale è stato modificato o rimosso fuori da Offload") from errore

    def aggiorna_documento(self, doc: Documento) -> None:
        with self._lucchetto, self._conn() as db:
            db.execute("UPDATE documenti SET dati=? WHERE id=?", (doc.model_dump_json(), doc.id))

    def documento(self, documento_id: str) -> Documento:
        righe = self._leggi("SELECT dati FROM documenti WHERE id=?", (documento_id,))
        if not righe:
            raise KeyError(documento_id)
        return Documento.model_validate_json(righe[0]["dati"])

    def documenti(self) -> list[Documento]:
        docs = [Documento.model_validate_json(r["dati"]) for r in self._leggi("SELECT dati FROM documenti")]
        return sorted(docs, key=lambda d: d.caricato_il, reverse=True)

    def salva_elaborazione(self, doc: Documento, pagine: list[dict], paragrafi: list[Paragrafo],
                           vettori: np.ndarray, scadenze: list[Scadenza]) -> None:
        """Salva in un'unica transazione tutto ciò che nasce dall'elaborazione (RS-1.12)."""
        with self._lucchetto:
            with self._conn() as db:
                self._svuota_elaborazione(db, doc.id)
                db.executemany("INSERT INTO pagine VALUES(?,?,?,?,?)", [
                    (doc.id, p["numero"], int(p["scansione"]), p["ocr_confidenza"], json.dumps(p["parole"]))
                    for p in pagine])
                db.executemany("INSERT INTO paragrafi VALUES(?,?,?,?,?)", [
                    (p.id, doc.id, p.ordine, p.model_dump_json(), v.astype(np.float32).tobytes())
                    for p, v in zip(paragrafi, vettori, strict=True)])
                for s in scadenze:
                    self._scrivi_scadenza(db, s)
                doc.stato, doc.errore = StatoDocumento.PRONTO, None
                db.execute("UPDATE documenti SET dati=? WHERE id=?", (doc.model_dump_json(), doc.id))
            self._carica_indice()

    @staticmethod
    def _svuota_elaborazione(db, documento_id: str) -> None:
        for tabella in ("pagine", "paragrafi", "scadenze"):
            db.execute(f"DELETE FROM {tabella} WHERE documento_id=?", (documento_id,))

    def segna_errore(self, documento_id: str, messaggio: str) -> None:
        with self._lucchetto:
            doc = self.documento(documento_id)
            doc.stato, doc.errore = StatoDocumento.ERRORE, messaggio
            with self._conn() as db:
                self._svuota_elaborazione(db, documento_id)
                db.execute("UPDATE documenti SET dati=? WHERE id=?", (doc.model_dump_json(), documento_id))
            self._carica_indice()

    def pagine(self, documento_id: str) -> list[dict]:
        return [{"numero": r["numero"], "scansione": bool(r["scansione"]), "ocr_confidenza": r["ocr_confidenza"],
                 "parole": json.loads(r["parole"] or "[]")}
                for r in self._leggi("SELECT * FROM pagine WHERE documento_id=? ORDER BY numero", (documento_id,))]

    # --- paragrafi e indice ---
    def paragrafi(self, documento_id: str) -> list[Paragrafo]:
        return [Paragrafo.model_validate_json(r["dati"]) for r in self._leggi(
            "SELECT dati FROM paragrafi WHERE documento_id=? ORDER BY ordine", (documento_id,))]

    def paragrafo(self, paragrafo_id: str) -> Paragrafo:
        righe = self._leggi("SELECT dati FROM paragrafi WHERE id=?", (paragrafo_id,))
        if not righe:
            raise KeyError(paragrafo_id)
        return Paragrafo.model_validate_json(righe[0]["dati"])

    def tutti_i_paragrafi(self) -> list[Paragrafo]:
        return [Paragrafo.model_validate_json(r["dati"]) for r in self._leggi(
            "SELECT dati FROM paragrafi ORDER BY documento_id, ordine")]

    def correggi_paragrafo(self, p: Paragrafo, vettore: np.ndarray) -> None:
        with self._lucchetto:
            with self._conn() as db:
                db.execute("UPDATE paragrafi SET dati=?, embedding=? WHERE id=?",
                           (p.model_dump_json(), vettore.astype(np.float32).tobytes(), p.id))
            self._carica_indice()

    def _carica_indice(self) -> None:
        righe = self._conn().execute("SELECT id, embedding FROM paragrafi WHERE embedding IS NOT NULL").fetchall()
        self._ids = [r["id"] for r in righe]
        if righe:
            m = np.stack([np.frombuffer(r["embedding"], dtype=np.float32) for r in righe])
            self._matrice = m / np.maximum(np.linalg.norm(m, axis=1, keepdims=True), 1e-9)
        else:
            self._matrice = None

    def somiglianze(self, vettore: np.ndarray) -> dict[str, float]:
        """Somiglianza coseno di ogni paragrafo con la domanda."""
        with self._lucchetto:
            self._conn()
            if self._matrice is None:
                return {}
            v = vettore / max(float(np.linalg.norm(vettore)), 1e-9)
            return dict(zip(self._ids, (self._matrice @ v).tolist(), strict=True))

    # --- scadenze e promemoria ---
    @staticmethod
    def _scrivi_scadenza(db, s: Scadenza) -> None:
        giorno = s.data_calcolata.isoformat() if s.data_calcolata else None
        db.execute("INSERT INTO scadenze VALUES(?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET "
                   "stato=excluded.stato, data=excluded.data, dati=excluded.dati",
                   (s.id, s.documento_id, s.stato.value, giorno, s.model_dump_json()))

    def salva_scadenza(self, s: Scadenza) -> None:
        with self._lucchetto, self._conn() as db:
            self._scrivi_scadenza(db, s)

    def scadenza(self, scadenza_id: str) -> Scadenza:
        righe = self._leggi("SELECT dati FROM scadenze WHERE id=?", (scadenza_id,))
        if not righe:
            raise KeyError(scadenza_id)
        return Scadenza.model_validate_json(righe[0]["dati"])

    def scadenze(self, documento_id: str | None = None) -> list[Scadenza]:
        sql, parametri = "SELECT dati FROM scadenze", ()
        if documento_id:
            sql, parametri = sql + " WHERE documento_id=?", (documento_id,)
        return [Scadenza.model_validate_json(r["dati"]) for r in self._leggi(sql + " ORDER BY data IS NULL, data", parametri)]

    def rimuovi_scadenza(self, scadenza_id: str) -> None:
        with self._lucchetto:
            with self._conn() as db:
                db.execute("DELETE FROM scadenze WHERE id=?", (scadenza_id,))
            self.registro.rimuovi(scadenza_id)

    def imposta_promemoria(self, s: Scadenza, promemoria: list[Promemoria]) -> None:
        with self._lucchetto, self._conn() as db:
            db.execute("DELETE FROM promemoria WHERE scadenza_id=?", (s.id,))
            db.executemany("INSERT INTO promemoria VALUES(?,?,?)",
                           [(p.id, s.id, p.model_dump_json()) for p in promemoria])

    def promemoria(self, scadenza_id: str) -> list[Promemoria]:
        trovati = [Promemoria.model_validate_json(r["dati"]) for r in self._leggi(
            "SELECT dati FROM promemoria WHERE scadenza_id=?", (scadenza_id,))]
        return sorted(trovati, key=lambda p: p.istante)

    # --- chat e impostazioni ---
    def aggiungi_messaggio(self, ruolo: str, testo: str, dati: dict | None = None, conversazione: str | None = None) -> None:
        with self._lucchetto, self._conn() as db:
            db.execute("INSERT INTO messaggi(ruolo,testo,dati,istante,conversazione) VALUES(?,?,?,?,?)",
                       (ruolo, testo, json.dumps(dati) if dati else None, datetime.now().isoformat(), conversazione))

    def messaggi(self, conversazione: str | None = None) -> list[dict]:
        """Tutti i messaggi, o solo quelli di una conversazione."""
        dove, valori = (f"WHERE {_CONVERSAZIONE}=?", (conversazione,)) if conversazione else ("", ())
        return [{"id": r["id"], "ruolo": r["ruolo"], "testo": r["testo"], "istante": r["istante"], "conversazione": r["gruppo"],
                 "dati": json.loads(r["dati"]) if r["dati"] else None}
                for r in self._leggi(f"SELECT *, {_CONVERSAZIONE} AS gruppo FROM messaggi {dove} ORDER BY id", valori)]

    def conversazioni(self) -> list[dict]:
        """La cronologia, dalla più recente: quando è iniziata, la prima domanda e quante sono."""
        return [dict(r) for r in self._leggi(
            "SELECT g.id, g.inizio, g.domande, m.testo AS prima FROM "
            f"(SELECT {_CONVERSAZIONE} AS id, min(istante) AS inizio, count(*) AS domande, min(id) AS primo FROM messaggi "
            "WHERE ruolo='utente' GROUP BY 1) g JOIN messaggi m ON m.id=g.primo ORDER BY g.primo DESC")]

    def svuota_chat(self) -> None:
        with self._lucchetto, self._conn() as db:
            db.execute("DELETE FROM messaggi")

    def impostazioni(self) -> dict:
        return {r["chiave"]: json.loads(r["valore"]) for r in self._leggi("SELECT * FROM impostazioni")}

    def salva_impostazioni(self, valori: dict) -> None:
        with self._lucchetto, self._conn() as db:
            db.executemany("INSERT INTO impostazioni VALUES(?,?) ON CONFLICT(chiave) DO UPDATE SET valore=excluded.valore",
                           [(k, json.dumps(v)) for k, v in valori.items()])

    # --- ciclo di vita dei dati ---
    def riepilogo_eliminazione(self, documento_id: str) -> dict:
        doc = self.documento(documento_id)
        conta = lambda t: self._leggi(f"SELECT count(*) n FROM {t} WHERE documento_id=?", (documento_id,))[0]["n"]
        paragrafi = conta("paragrafi")
        return {"nome": doc.nome, "file": 1, "paragrafi": paragrafi, "vettori": paragrafi, "scadenze": conta("scadenze")}

    def elimina(self, documento_id: str) -> None:
        with self._lucchetto:
            ids = [s.id for s in self.scadenze(documento_id)]
            with self._conn() as db:
                db.execute("DELETE FROM documenti WHERE id=?", (documento_id,))
            self._percorso_file(documento_id).unlink(missing_ok=True)
            for i in ids:
                self.registro.rimuovi(i)
            self._conn().execute("PRAGMA wal_checkpoint(TRUNCATE)")
            self._carica_indice()

    def cancella_tutto(self) -> None:
        """Rimuove solo i file creati da Offload, non l'intera cartella."""
        with self._lucchetto:
            self._conn()
            self.blocca()
            for nome in ("archivio.db", "archivio.db-wal", "archivio.db-shm", "kdf.json"):
                (self.cartella / nome).unlink(missing_ok=True)
            shutil.rmtree(self.cartella / "file", ignore_errors=True)
            self.registro.svuota()

    def esporta_cifrato(self, passphrase: str) -> bytes:
        memoria = io.BytesIO()
        with zipfile.ZipFile(memoria, "w", zipfile.ZIP_DEFLATED) as z:
            indice = []
            for doc in self.documenti():
                z.writestr(f"documenti/{doc.id}.pdf", self.leggi_pdf(doc.id))
                indice.append({"documento": doc.model_dump(mode="json"),
                               "paragrafi": [p.model_dump(mode="json") for p in self.paragrafi(doc.id)]})
            contenuto = {"documenti": indice, "scadenze": [s.model_dump(mode="json") for s in self.scadenze()],
                         "chat": self.messaggi(), "impostazioni": self.impostazioni()}
            z.writestr("dati.json", json.dumps(contenuto, ensure_ascii=False, indent=2))
        sale, nonce, giri = os.urandom(16), os.urandom(12), _calibra_giri(MEMORIA_KIB)
        testata = b"OFFLOAD1" + giri.to_bytes(4, "big") + MEMORIA_KIB.to_bytes(4, "big") + sale + nonce
        return testata + AESGCM(_argon(passphrase, sale, giri, MEMORIA_KIB)).encrypt(nonce, memoria.getvalue(), testata)


def apri_esportazione(dati: bytes, passphrase: str) -> bytes:
    """Restituisce lo zip in chiaro contenuto in un'esportazione cifrata."""
    if dati[:8] != b"OFFLOAD1":
        raise ValueError("Il file non è un'esportazione di Offload")
    giri, memoria = int.from_bytes(dati[8:12], "big"), int.from_bytes(dati[12:16], "big")
    try:
        return AESGCM(_argon(passphrase, dati[16:32], giri, memoria)).decrypt(dati[32:44], dati[44:], dati[:44])
    except InvalidTag as errore:
        raise PassphraseErrata("Password errata o file modificato") from errore
