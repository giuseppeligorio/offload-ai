"""Avvio di Offload: python -m offload"""

from __future__ import annotations

import argparse
import logging
import os
import shutil
import socket
import subprocess
import threading
import time
import webbrowser

import uvicorn

from .percorsi import PORTA
from .rete import attiva_blocco


def _in_ascolto(porta: int) -> bool:
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", porta)) == 0


def avvia_modello() -> subprocess.Popen | None:
    """Avvia Ollama solo su questo computer, se è installato e non è già in esecuzione."""
    eseguibile = shutil.which("ollama") or next((p for p in ("/opt/homebrew/bin/ollama", "/usr/local/bin/ollama")
                                                 if os.path.exists(p)), None)
    if _in_ascolto(11434) or eseguibile is None:
        return None
    ambiente = os.environ | {"OLLAMA_HOST": "127.0.0.1:11434", "OLLAMA_NO_CLOUD": "1", "OLLAMA_KEEP_ALIVE": "5m"}
    return subprocess.Popen([eseguibile, "serve"], env=ambiente, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def main() -> None:
    argomenti = argparse.ArgumentParser(prog="offload", description="Offload AI: documenti e scadenze, tutto in locale")
    argomenti.add_argument("--apri", default=f"http://127.0.0.1:{PORTA}/", help=argparse.SUPPRESS)
    argomenti.add_argument("--senza-browser", action="store_true", help="non aprire il browser")
    scelte = argomenti.parse_args()
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")
    if _in_ascolto(PORTA):
        webbrowser.open(scelte.apri)
        return
    modello = avvia_modello()
    attiva_blocco()
    from .app import crea_app
    if not scelte.senza_browser:
        def apri_quando_pronto() -> None:
            for _ in range(100):
                if _in_ascolto(PORTA):
                    webbrowser.open(scelte.apri)
                    return
                time.sleep(0.2)
        threading.Thread(target=apri_quando_pronto, daemon=True).start()
    print(f"Offload è pronto su http://127.0.0.1:{PORTA}  (premi Ctrl+C per chiudere)")
    try:
        # Nessun registro degli accessi: gli indirizzi non devono lasciare tracce dei documenti (RS-12.10).
        uvicorn.run(crea_app(), host="127.0.0.1", port=PORTA, access_log=False, log_level="warning")
    finally:
        if modello:
            modello.terminate()


if __name__ == "__main__":
    main()
