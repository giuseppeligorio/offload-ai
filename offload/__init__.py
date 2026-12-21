"""Offload AI: assistente personale locale per documenti e scadenze."""

import os
import sys

__version__ = "1.0.0"

# PyMuPDF installa ONNX Runtime per una funzione facoltativa di analisi della pagina. All'avvio quella
# libreria apre una connessione di telemetria da codice nativo, che il blocco in rete.py non può
# intercettare. Offload non ne ha bisogno: qui se ne impedisce il caricamento (RS-12.1).
for _modulo in ("onnxruntime", "pymupdf.layout"):
    sys.modules.setdefault(_modulo, None)

# LangGraph porta con sé un client di tracciamento remoto, spento salvo richiesta: lo si spegne in modo esplicito.
for _nome in ("LANGSMITH_TRACING", "LANGCHAIN_TRACING_V2"):
    os.environ[_nome] = "false"
