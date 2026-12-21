"""Apre un file creato con «Esporta tutto»: python -m offload.apri_esportazione file.offload uscita.zip"""

import getpass
import sys
from pathlib import Path

from .archivio import PassphraseErrata, apri_esportazione

if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    if Path(sys.argv[2]).exists():
        sys.exit(f"{sys.argv[2]} esiste già: scegli un altro nome.")
    try:
        Path(sys.argv[2]).write_bytes(apri_esportazione(Path(sys.argv[1]).read_bytes(), getpass.getpass("Passphrase: ")))
    except (PassphraseErrata, ValueError) as errore:
        sys.exit(str(errore))
    print("Fatto. Attenzione: il file .zip non è cifrato.")
