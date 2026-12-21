@echo off
cd /d "%~dp0"
set PATH=%PATH%;C:\Program Files\Tesseract-OCR
.venv\Scripts\python -m offload %*
