"""Cartella dei dati e controlli sul sistema che la ospita."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

PORTA = int(os.environ.get("OFFLOAD_PORTA", "8765"))


def cartella_dati() -> Path:
    if os.environ.get("OFFLOAD_DATI"):
        base = Path(os.environ["OFFLOAD_DATI"])
    elif sys.platform == "darwin":
        base = Path.home() / "Library/Application Support/OffloadAI"
    elif os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "OffloadAI"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")) / "offload-ai"
    base.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        # Su Windows chmod non limita gli altri utenti: servono i permessi NTFS.
        utente = os.environ.get("USERNAME")
        if utente:
            subprocess.run(["icacls", str(base), "/inheritance:r", "/grant:r", f"{utente}:(OI)(CI)F"],
                           capture_output=True, check=False)
    else:
        base.chmod(0o700)
    return base


def cartella_sincronizzata(percorso: Path) -> str | None:
    """Nome del servizio cloud che sincronizza la cartella, se riconosciuto (RS-12.21)."""
    segni = {"Mobile Documents": "iCloud Drive", "Dropbox": "Dropbox", "OneDrive": "OneDrive",
             "Google Drive": "Google Drive", "GoogleDrive": "Google Drive"}
    for parte in percorso.expanduser().resolve().parts:
        for segno, nome in segni.items():
            if segno.lower() in parte.lower():
                return nome
    return None


def disco_cifrato() -> bool | None:
    """True/False se il sistema espone lo stato della cifratura del disco, altrimenti None (RS-12.20)."""
    if sys.platform != "darwin":
        return None
    try:
        uscita = subprocess.run(["fdesetup", "status"], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None
    return True if "is On" in uscita else False if "is Off" in uscita else None
