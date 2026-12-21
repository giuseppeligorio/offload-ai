"""Nessuna connessione in uscita, comprese quelle aperte da librerie native (RS-12.1)."""

import subprocess
import sys
import textwrap

SCENARIO = """
import socket, sys, tempfile, threading, time
from pathlib import Path
import psutil
from offload.rete import attiva_blocco, e_locale
attiva_blocco()
from offload import archivio as m
m.MEMORIA_KIB = 1024; m._calibra_giri = lambda memoria=1024: 1
from fastapi.testclient import TestClient
from offload.app import crea_app
from tests.test_app import BOLLETTA, ModelloFinto, PortachiaviFinto, carica, pdf

esterne, fine = set(), threading.Event()
def osserva():
    while not fine.is_set():
        for c in psutil.Process().net_connections("inet"):
            if c.raddr and not e_locale(c.raddr.ip):
                esterne.add(f"{c.raddr.ip}:{c.raddr.port}")
        time.sleep(0.05)
threading.Thread(target=osserva, daemon=True).start()
app = crea_app(Path(tempfile.mkdtemp()), ModelloFinto(), PortachiaviFinto())
with TestClient(app, base_url="http://127.0.0.1:8765") as c:
    c.post("/api/crea", json={"passphrase": "passphrase di prova"})
    carica(c, app, "Luce.pdf", pdf(BOLLETTA))
    s = c.get("/api/scadenze").json()[0]
    c.post(f"/api/scadenze/{s['id']}/conferma")
    c.post("/api/chat", json={"testo": "Quanto devo pagare?"})
    assert c.post("/api/esporta/ics", json={}).content.startswith(b"BEGIN:VCALENDAR")
    time.sleep(4)  # la telemetria di una libreria può partire in ritardo
    assert c.get("/api/stato").json()["tutto_in_locale"]
fine.set()
caricati = [n for n in ("onnxruntime", "langsmith.client") if sys.modules.get(n) is not None]
print("ESITO", sorted(esterne), caricati)
"""


def test_scenario_senza_connessioni_esterne():
    r = subprocess.run([sys.executable, "-c", textwrap.dedent(SCENARIO)], capture_output=True, text=True, timeout=90)
    assert "ESITO [] " in r.stdout, r.stdout + r.stderr[-2000:]
