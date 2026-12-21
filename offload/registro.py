"""Registro minimo della sentinella (RS-12.13).

È l'unico file leggibile ad archivio bloccato: contiene date, titoli brevi e
identificativi, mai il testo dei documenti. Usa solo la libreria standard, così la
sentinella resta leggera.
"""

from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import date, datetime
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS voci(scadenza_id TEXT PRIMARY KEY, data TEXT NOT NULL, titolo TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS promemoria(
  id TEXT PRIMARY KEY, scadenza_id TEXT NOT NULL REFERENCES voci(scadenza_id) ON DELETE CASCADE,
  istante TEXT NOT NULL, data_evento TEXT NOT NULL, categoria TEXT NOT NULL, stato TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS azioni(
  id INTEGER PRIMARY KEY AUTOINCREMENT, scadenza_id TEXT NOT NULL, azione TEXT NOT NULL,
  data_evento TEXT NOT NULL, istante TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS stato(chiave TEXT PRIMARY KEY, valore TEXT NOT NULL);
"""


class Registro:
    def __init__(self, cartella: Path):
        self.percorso = cartella / "registro.sqlite"
        with closing(self._apri()) as c, c:
            c.executescript(SCHEMA)
        if self.percorso.exists():
            self.percorso.chmod(0o600)

    def _apri(self) -> sqlite3.Connection:
        c = sqlite3.connect(self.percorso, timeout=10)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA foreign_keys=ON")
        c.execute("PRAGMA secure_delete=ON")
        return c

    def _scrivi(self, sql: str, parametri: tuple = ()) -> None:
        with closing(self._apri()) as c, c:
            c.execute(sql, parametri)

    def _leggi(self, sql: str, parametri: tuple = ()) -> list[sqlite3.Row]:
        with closing(self._apri()) as c:
            return c.execute(sql, parametri).fetchall()

    # --- lato applicazione ---
    def imposta(self, scadenza_id: str, data: date, titolo: str, promemoria: list) -> None:
        with closing(self._apri()) as c, c:
            c.execute("DELETE FROM voci WHERE scadenza_id=?", (scadenza_id,))
            c.execute("INSERT INTO voci VALUES(?,?,?)", (scadenza_id, data.isoformat(), titolo))
            c.executemany(
                "INSERT INTO promemoria VALUES(?,?,?,?,?,?)",
                [(p.id, scadenza_id, p.istante.isoformat(), p.data_evento.isoformat(), p.categoria.value, p.stato.value)
                 for p in promemoria])

    def in_attesa(self, scadenza_id: str) -> list[dict]:
        return [dict(r) for r in self._leggi("SELECT * FROM promemoria WHERE scadenza_id=? AND stato='dovuto'", (scadenza_id,))]

    def rimuovi(self, scadenza_id: str) -> None:
        with closing(self._apri()) as c, c:
            c.execute("DELETE FROM voci WHERE scadenza_id=?", (scadenza_id,))
            c.execute("DELETE FROM azioni WHERE scadenza_id=?", (scadenza_id,))

    def svuota(self) -> None:
        with closing(self._apri()) as c, c:
            for tabella in ("promemoria", "voci", "azioni", "stato"):
                c.execute(f"DELETE FROM {tabella}")

    def preleva_azioni(self) -> list[dict]:
        """Azioni rapide scelte dalle notifiche, da applicare all'archivio allo sblocco."""
        with closing(self._apri()) as c, c:
            righe = [dict(r) for r in c.execute("SELECT * FROM azioni ORDER BY id")]
            c.execute("DELETE FROM azioni")
        return righe

    # --- lato sentinella ---
    def dovuti(self, adesso: datetime) -> list[dict]:
        return [dict(r) for r in self._leggi(
            "SELECT p.*, v.titolo FROM promemoria p JOIN voci v USING(scadenza_id) "
            "WHERE p.stato='dovuto' AND p.istante<=? ORDER BY p.data_evento, p.istante", (adesso.isoformat(),))]

    def eventi_tra(self, da: date, a: date) -> list[dict]:
        return [dict(r) for r in self._leggi(
            "SELECT DISTINCT p.scadenza_id, p.data_evento, v.titolo FROM promemoria p JOIN voci v USING(scadenza_id) "
            "WHERE p.stato<>'completato' AND p.data_evento BETWEEN ? AND ? ORDER BY p.data_evento",
            (da.isoformat(), a.isoformat()))]

    def segna(self, ids: list[str], stato: str) -> None:
        with closing(self._apri()) as c, c:
            c.executemany("UPDATE promemoria SET stato=? WHERE id=?", [(stato, i) for i in ids])

    def completa(self, scadenza_id: str, data_evento: str, adesso: datetime) -> None:
        with closing(self._apri()) as c, c:
            c.execute("UPDATE promemoria SET stato='completato' WHERE scadenza_id=? AND data_evento=?",
                      (scadenza_id, data_evento))
            c.execute("INSERT INTO azioni(scadenza_id,azione,data_evento,istante) VALUES(?,?,?,?)",
                      (scadenza_id, "fatto", data_evento, adesso.isoformat()))

    def posticipa(self, promemoria_id: str, istante: datetime) -> None:
        self._scrivi("UPDATE promemoria SET stato='dovuto', istante=? WHERE id=?", (istante.isoformat(), promemoria_id))

    def leggi_stato(self, chiave: str, predefinito: str | None = None) -> str | None:
        righe = self._leggi("SELECT valore FROM stato WHERE chiave=?", (chiave,))
        return righe[0]["valore"] if righe else predefinito

    def scrivi_stato(self, chiave: str, valore: str) -> None:
        self._scrivi("INSERT INTO stato VALUES(?,?) ON CONFLICT(chiave) DO UPDATE SET valore=excluded.valore",
                     (chiave, valore))
