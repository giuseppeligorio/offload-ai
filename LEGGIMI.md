# Offload AI

Assistente personale che legge i tuoi PDF, risponde alle domande citando la fonte e ti ricorda le scadenze.
Tutto avviene sul tuo computer: nessun documento viene inviato a servizi esterni.

Progetto di Ingegneria del Software, gruppo 57.

## Installazione

Servono circa 10 GB liberi e 16 GB di RAM. Internet serve solo durante l'installazione.

- **macOS e Linux:** `./installa.sh`, poi `./avvia.sh`
- **Windows:** tasto destro su `installa.ps1` > Esegui con PowerShell, poi doppio clic su `avvia.bat`

Si apre il browser su `http://127.0.0.1:8765`. Al primo avvio scegli una password: **se la dimentichi i dati non si recuperano**.

## Uso

1. Trascina uno o più PDF nella colonna di sinistra. Vanno bene anche scansioni e foto salvate in PDF.
2. Apri **Da rivedere**, in basso a destra: le scadenze trovate si vedono una alla volta, con data, calcolo e testo di origine. Confermala, modificala o scartala.
3. Nella **Chat** fai domande sui documenti, oppure scrivi «Ricordami di pagare la rata il 5 marzo 2027».
4. In **Impostazioni**, nel menu in alto a destra, attiva gli avvisi ad app chiusa. macOS chiede di autorizzare le notifiche: compaiono a nome di Python.

**Limite da conoscere:** se il computer non viene mai acceso, nessuna notifica può essere mostrata. Per questo puoi esportare le scadenze nel calendario del telefono.

Offload segnala ciò che il testo dice e calcola le date. Non fornisce interpretazione legale.

## Com'è fatto

| File | Classe nel diagramma UML | Compito |
|---|---|---|
| `offload/modelli.py` | classi del dominio | unico punto in cui è definito lo schema della scadenza |
| `offload/pipeline.py`, `ocr.py` | PipelineIngestione | PDF, OCR, paragrafi, vettori |
| `offload/router.py` | Router | regole, poi classificatore; grafo della chat |
| `offload/domande.py` | SottoGrafoDomande | ricerca e risposta con fonti, sola lettura |
| `offload/scadenze.py` | SottoGrafoScadenze | interpretazione con il modello, verifiche, confidenza; solo bozze |
| `offload/calcolatore_date.py` | CalcolatoreDate | calcolo delle date, senza modello |
| `offload/gestore_scadenze.py` | GestoreScadenze | conferma, promemoria, bollette periodiche, `.ics` |
| `offload/archivio.py` | GestoreArchivio | SQLCipher, AES-256-GCM, Argon2id |
| `offload/registro.py` | VoceRegistro | dati minimi leggibili ad archivio bloccato |
| `offload/sentinella.py` | ServizioSentinella | notifiche ad app chiusa |
| `offload/app.py`, `static/` | Interfaccia web | server locale e pagine |
| `offload/rete.py` | | blocco delle connessioni verso l'esterno |

I tre processi sono l'app (`python -m offload`), il modello (Ollama) e la sentinella (`python -m offload.sentinella`).

## Test e misure

```
.venv/bin/python -m pytest                          # test automatici, senza modello
.venv/bin/python -m valutazione.genera_dataset      # rigenera i documenti inventati
.venv/bin/python -m valutazione.valuta prepara      # lettura e OCR
.venv/bin/python -m valutazione.valuta scadenze     # richiamo e precisione
.venv/bin/python -m valutazione.valuta chat         # recupero, citazioni, astensione, tempi
.venv/bin/python -m valutazione.valuta confronto    # variante A contro variante B
```

I risultati finiscono in `valutazione/risultati`, con ogni errore elencato.

## Configurazione

Variabili d'ambiente: `OFFLOAD_MODELLO` (modello diverso, senza toccare il codice), `OFFLOAD_DATI` (cartella dei dati), `OFFLOAD_PORTA`.

Per leggere un'esportazione cifrata: `python -m offload.apri_esportazione file.offload uscita.zip`
