# Annotazione del dataset

Le annotazioni in `valutazione/dataset/gold` sono una proposta. Il documento di progetto prevede **due persone che annotano senza parlarsi**: il numero di accordo vale solo se lo fate davvero così.

1. Ogni annotatore apre i 43 PDF in `valutazione/dataset/documenti`, **senza guardare la cartella `gold`**.
2. Per ogni scadenza scrive una riga in un foglio: documento, tipo, ancora, offset, data finale, pagina.
3. Confrontate i due fogli. Accordo = scadenze uguali in entrambi / scadenze indicate da almeno uno. Annotate il numero **prima** di discutere.
4. Discutete le differenze, decidete, e correggete i file `gold` dove sbagliano.
5. Rieseguite `valuta scadenze`: i risultati cambiano se cambiano le annotazioni.

## Come scegliere il tipo

| Tipo | Quando |
|---|---|
| ASSOLUTA | la data è scritta per intero |
| RELATIVA | intervallo da un evento che accadrà di sicuro o è già accaduto (ricezione, notifica) |
| CONDIZIONATA | vale solo se succede qualcosa (sinistro, smarrimento) |
| RICORRENTE | si ripete |
| RINNOVO_TACITO | rinnovo automatico salvo disdetta: contano la fine del contratto e il preavviso |

Date di nascita, firma, emissione e periodi di consumo non sono scadenze.

## Documenti reali

Mettete 5-10 PDF anonimizzati in `valutazione/dataset/reali`: Git li ignora. Coprire il testo con un rettangolo non basta, perché sotto resta leggibile: stampate, cancellate e scansionate di nuovo. Sono i più importanti, perché il sistema è stato messo a punto sui documenti inventati.

## Risposte della chat

In `valutazione/risultati/chat_*.json` riempite `voto_manuale_0_1_2` per ogni domanda: 0 errata, 1 parziale, 2 corretta. Il campo `esito_automatico` è solo un aiuto.
