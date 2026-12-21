#!/bin/sh
# Installazione di Offload su macOS e Linux. Internet serve solo qui: dopo, l'app lavora tutta in locale.
set -e
cd "$(dirname "$0")"

if [ "$(uname)" = "Darwin" ]; then
  command -v brew >/dev/null || { echo "Installa prima Homebrew da https://brew.sh, poi ripeti."; exit 1; }
  command -v tesseract >/dev/null || brew install tesseract tesseract-lang
  command -v ollama >/dev/null || brew install ollama
else
  command -v tesseract >/dev/null || { echo "Installa Tesseract con l'italiano, per esempio: sudo apt install tesseract-ocr tesseract-ocr-ita"; exit 1; }
  command -v ollama >/dev/null || { echo "Installa Ollama da https://ollama.com/download, poi ripeti."; exit 1; }
fi
tesseract --list-langs | grep -qx ita || { echo "Manca la lingua italiana di Tesseract."; exit 1; }
python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' || { echo "Serve Python 3.11 o successivo."; exit 1; }

[ -d .venv ] || python3 -m venv .venv
if [ "$(uname)" = "Darwin" ]; then
  .venv/bin/pip install --quiet -r requirements.txt
else
  grep -v '^rubicon-objc' requirements.txt > /tmp/offload-req.txt && .venv/bin/pip install --quiet -r /tmp/offload-req.txt
fi

AVVIATO=""
if ! curl -s http://127.0.0.1:11434/api/version >/dev/null; then
  OLLAMA_HOST=127.0.0.1:11434 ollama serve >/dev/null 2>&1 & AVVIATO=$!
  sleep 3
fi
# «ollama pull» verifica l'impronta SHA-256 di ogni file scaricato.
ollama pull "${OFFLOAD_MODELLO:-qwen2.5:7b}"
ollama pull bge-m3
[ -z "$AVVIATO" ] || kill "$AVVIATO"
echo "Fatto. Per avviare Offload: ./avvia.sh"
