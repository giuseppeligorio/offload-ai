# Scaletta del video dimostrativo (circa 5 minuti)

Registrazione su Mac: Cmd+Maiusc+5, «Registra porzione selezionata». Zoom del browser al 125%.

## Prima di registrare

- Archivio di prova: `OFFLOAD_DATI=~/offload-demo ./avvia.sh`. Così non si vedono dati vostri.
- Aprite Offload e fate una domanda qualsiasi: il primo uso carica il modello ed è più lento.
- Documenti da `valutazione/dataset/documenti`: Contratto affitto via Manzoni, Polizza casa, Raccomandata condominio (è una scansione).
- Fate una prova intera. Se tagliate le attese nel montaggio, scrivetelo sullo schermo.

## Scene

| Tempo | Cosa mostrare | Cosa dire |
|---|---|---|
| 0:00 | Wi-Fi spento, poi Offload: aprire il menu in alto a destra, dove si legge «Tutto in locale» | Il problema: le scadenze nascoste nei documenti. Qui niente esce dal computer. |
| 0:30 | Trascinare i tre PDF | Legge anche le scansioni, con OCR locale. |
| 1:10 | «Da rivedere» in basso a destra, con le frecce fino alla disdetta dell'affitto: 28 agosto 2028. Aprire «Da dove viene questa data» | Il modello interpreta il testo, il codice calcola la data. |
| 1:50 | Raccomandata: rispondere 12/11/2026, compare 12/12/2026 | Se manca un'informazione la chiede, non la inventa. |
| 2:20 | Conferma (la scheda vola sul suo giorno nel calendario), Annulla, poi di nuovo Conferma | Nulla entra nel calendario senza conferma. |
| 2:45 | Chat: «Quanto è il deposito cauzionale dell'affitto di via Manzoni?», poi clic sulla fonte | 1.650 euro, con documento e pagina. |
| 3:15 | Chat: «Qual è il numero del mio passaporto?» | Dice di non trovarlo. |
| 3:35 | Chat: «Ricordami di pagare la rata il 5 marzo 2027» | Stesso campo di testo, il router sceglie il percorso. |
| 4:00 | Notifica ad app chiusa (vedi sotto) | La sentinella funziona anche ad archivio bloccato. |
| 4:15 | Chat: «Spese del mese» | Date e somme le calcola il codice, non il modello. |
| 4:30 | Esportazione nel calendario, poi Blocca dal menu in alto a destra | Dati cifrati. |

## Mostrare una notifica vera

1. In Impostazioni attivate gli avvisi ad app chiusa e autorizzate le notifiche quando il Mac lo chiede.
2. Impostate l'ora dei promemoria alla prossima ora intera, poi confermate un promemoria per domani o per oggi.
3. Chiudete Offload e registrate quando scatta l'ora.

Provatela il giorno prima: è il passaggio che dipende di più dal computer usato.
