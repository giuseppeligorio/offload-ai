"""Client del modello locale (Ollama). È l'unico punto che parla con il runtime."""

from __future__ import annotations

import json
import os
from collections.abc import Iterator
from typing import TypeVar
from urllib.parse import urlparse

import httpx
import numpy as np
from pydantic import BaseModel, ValidationError

from .rete import e_locale

T = TypeVar("T", bound=BaseModel)

MODELLO = os.environ.get("OFFLOAD_MODELLO", "qwen2.5:7b")
MODELLO_EMBEDDING = os.environ.get("OFFLOAD_EMBEDDING", "bge-m3")
INATTIVITA = "5m"  # RS-15.1: dopo 5 minuti senza richieste Ollama scarica il modello


class ModelloNonDisponibile(Exception):
    pass


class ModelloLocale:
    def __init__(self, modello: str = MODELLO, embedding: str = MODELLO_EMBEDDING,
                 indirizzo: str = os.environ.get("OFFLOAD_OLLAMA", "http://127.0.0.1:11434"), solo_cpu: bool = False):
        if not e_locale(urlparse(indirizzo).hostname or ""):
            raise ValueError("Il runtime del modello deve trovarsi su questo computer")
        self.modello, self.embedding = modello, embedding
        self.opzioni = {"num_gpu": 0} if solo_cpu else {}
        self.chiamate = 0
        self._http = httpx.Client(base_url=indirizzo, timeout=300, trust_env=False)

    def _post(self, percorso: str, corpo: dict) -> dict:
        try:
            r = self._http.post(percorso, json=corpo)
            r.raise_for_status()
            return r.json()
        except httpx.HTTPStatusError as errore:
            if errore.response.status_code == 404:
                raise ModelloNonDisponibile(f"Il modello {corpo.get('model')} non è installato") from errore
            raise ModelloNonDisponibile("Il modello locale ha risposto con un errore") from errore
        except httpx.HTTPError as errore:
            raise ModelloNonDisponibile("Il modello locale non è in esecuzione: avvia Ollama e riprova") from errore

    def _corpo(self, messaggi: list[dict], temperatura: float, contesto: int, **altro) -> dict:
        return {"model": self.modello, "messages": messaggi, "keep_alive": INATTIVITA,
                "options": {"temperature": temperatura, "num_ctx": contesto, "seed": 7, **self.opzioni}, **altro}

    def strutturato(self, classe: type[T], messaggi: list[dict], temperatura: float = 0.0, contesto: int = 4096) -> T:
        """Risposta vincolata allo schema JSON ricavato dalla classe (decodifica vincolata)."""
        self.chiamate += 1
        schema = classe.model_json_schema()
        r = self._post("/api/chat", self._corpo(messaggi, temperatura, contesto, stream=False, format=schema))
        try:
            return classe.model_validate_json(r["message"]["content"])
        except ValidationError as errore:
            raise RispostaNonValida(r["message"]["content"]) from errore

    def flusso(self, messaggi: list[dict], temperatura: float = 0.0, contesto: int = 4096) -> Iterator[str]:
        self.chiamate += 1
        try:
            with self._http.stream("POST", "/api/chat", json=self._corpo(messaggi, temperatura, contesto, stream=True)) as r:
                if r.status_code != 200:
                    raise ModelloNonDisponibile(f"Il modello {self.modello} non è disponibile")
                for riga in r.iter_lines():
                    if riga:
                        yield json.loads(riga)["message"]["content"]
        except httpx.HTTPError as errore:
            raise ModelloNonDisponibile("Il modello locale non è in esecuzione: avvia Ollama e riprova") from errore

    def grezzo(self, messaggi: list[dict], **altro) -> dict:
        """Chiamata libera, usata dalla variante A del confronto sperimentale."""
        self.chiamate += 1
        return self._post("/api/chat", self._corpo(messaggi, 0.0, 4096, stream=False, **altro))["message"]

    def vettori(self, testi: list[str]) -> np.ndarray:
        parti = []
        for i in range(0, len(testi), 32):
            r = self._post("/api/embed", {"model": self.embedding, "input": testi[i:i + 32],
                                          "keep_alive": INATTIVITA, "options": self.opzioni})
            parti.extend(r["embeddings"])
        return np.array(parti, dtype=np.float32).reshape(len(testi), -1)

    def in_memoria(self) -> list[str]:
        try:
            return [m["name"] for m in self._http.get("/api/ps", timeout=2).json().get("models", [])]
        except httpx.HTTPError:
            return []

    def stato(self) -> dict:
        try:
            nomi = {m["name"] for m in self._http.get("/api/tags", timeout=2).json()["models"]}
        except (httpx.HTTPError, KeyError):
            return {"attivo": False, "mancanti": [self.modello, self.embedding]}
        completi = nomi | {n.removesuffix(":latest") for n in nomi}
        return {"attivo": True, "mancanti": [m for m in (self.modello, self.embedding) if m not in completi]}


class RispostaNonValida(Exception):
    """Il testo generato non rispetta lo schema (per esempio perché troncato)."""
