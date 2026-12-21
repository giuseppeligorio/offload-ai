# Installazione di Offload su Windows. Internet serve solo qui: dopo, l'app lavora tutta in locale.
# Avvio: tasto destro sul file > Esegui con PowerShell
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
function Manca($nome) { -not (Get-Command $nome -ErrorAction SilentlyContinue) }

if (Manca "py") { Write-Host "Installa Python 3.13 da https://www.python.org/downloads/ e ripeti."; exit 1 }
if (Manca "ollama") { Write-Host "Installa Ollama da https://ollama.com/download e ripeti."; exit 1 }
$env:Path += ";C:\Program Files\Tesseract-OCR"
if (Manca "tesseract") { Write-Host "Installa Tesseract da https://github.com/UB-Mannheim/tesseract/wiki selezionando la lingua italiana, poi ripeti."; exit 1 }
if (-not ((tesseract --list-langs) -contains "ita")) { Write-Host "Manca la lingua italiana di Tesseract: ripeti la sua installazione e selezionala."; exit 1 }

if (-not (Test-Path .venv)) { py -3 -m venv .venv }
# uvloop non esiste per Windows e non serve.
Get-Content requirements.txt | Where-Object { $_ -notmatch "^(uvloop|rubicon-objc)" } | Set-Content "$env:TEMP\offload-req.txt"
.\.venv\Scripts\pip install --quiet -r "$env:TEMP\offload-req.txt"
ollama pull qwen2.5:7b
ollama pull bge-m3
Write-Host "Fatto. Per avviare Offload fai doppio clic su avvia.bat"
