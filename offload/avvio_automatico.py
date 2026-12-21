"""Avvio della sentinella al login su macOS, Windows e Linux (RS-9.2). Si attiva solo su richiesta dell'utente."""

from __future__ import annotations

import os
import plistlib
import subprocess
import sys
from pathlib import Path

NOME = "it.offload.sentinella"
RADICE = Path(__file__).resolve().parent.parent


def _percorso(casa: Path | None = None) -> Path:
    casa = casa or Path.home()
    if sys.platform == "darwin":
        return casa / "Library/LaunchAgents" / f"{NOME}.plist"
    if os.name == "nt":
        return casa / "AppData/Roaming/Microsoft/Windows/Start Menu/Programs/Startup/OffloadSentinella.vbs"
    return casa / ".config/autostart/offload-sentinella.desktop"


def contenuto() -> bytes:
    if sys.platform == "darwin":
        ambiente = {k: os.environ[k] for k in ("OFFLOAD_DATI", "OFFLOAD_PORTA") if k in os.environ}
        return plistlib.dumps({
            "Label": NOME, "ProgramArguments": [sys.executable, "-m", "offload.sentinella"],
            "WorkingDirectory": str(RADICE), "RunAtLoad": True, "KeepAlive": {"SuccessfulExit": False},
            "ProcessType": "Background", "EnvironmentVariables": ambiente})
    if os.name == "nt":
        python = Path(sys.executable).with_name("pythonw.exe")
        return (f'Set s = CreateObject("WScript.Shell")\r\ns.CurrentDirectory = "{RADICE}"\r\n'
                f's.Run """{python}"" -m offload.sentinella", 0, False\r\n').encode("utf-16")
    return (f"[Desktop Entry]\nType=Application\nName=Offload sentinella\nPath={RADICE}\n"
            f'Exec="{sys.executable}" -m offload.sentinella\nX-GNOME-Autostart-enabled=true\n').encode()


def attivo(casa: Path | None = None) -> bool:
    return _percorso(casa).exists()


def attiva(casa: Path | None = None, avvia: bool = True) -> Path:
    percorso = _percorso(casa)
    percorso.parent.mkdir(parents=True, exist_ok=True)
    percorso.write_bytes(contenuto())
    if avvia:
        if sys.platform == "darwin":
            subprocess.run(["launchctl", "bootstrap", f"gui/{os.getuid()}", str(percorso)], capture_output=True, check=False)
        elif os.name == "nt":
            subprocess.Popen(["wscript", str(percorso)])
        else:
            subprocess.Popen([sys.executable, "-m", "offload.sentinella"], cwd=RADICE, start_new_session=True)
    return percorso


def disattiva(casa: Path | None = None, ferma: bool = True) -> None:
    if ferma and sys.platform == "darwin":
        subprocess.run(["launchctl", "bootout", f"gui/{os.getuid()}/{NOME}"], capture_output=True, check=False)
    _percorso(casa).unlink(missing_ok=True)
