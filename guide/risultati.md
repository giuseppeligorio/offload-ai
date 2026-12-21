# Risultati delle misure (21 dicembre 2026)

Modello `qwen2.5:7b`, Mac con M3 Pro e 18 GB. 43 documenti inventati (12 scansioni), 59 scadenze, 87 domande.
Dettagli ed errori, uno per uno, in `valutazione/risultati`.

| Misura | Obiettivo | Prima misura | Misura finale | Raggiunto |
|---|---|---|---|---|
| Richiamo, assolute e rinnovi, digitali | ≥ 90% | 27/28 | 28/28 | sì |
| Richiamo complessivo | ≥ 75% | 57/59 | 57/59 (97%) | sì |
| Precisione delle proposte | > 70% | 57/70 (81%) | 57/67 (85%) | sì |
| Errori di calcolo delle date | 0% | 0 | 0 | sì |
| Recall@5 | ≥ 85% | 70/71 | 70/71 (99%) | sì |
| Astensione corretta | ≥ 80% | 15/16 | 15/16 (94%) | sì |
| Correttezza delle citazioni | ≥ 90% | 78/86 | 78/86 (91%) | **da confermare a mano** |
| Risposte in meno di 5 s | 95% | 87/87 | 87/87 | sì, sul Mac di prova |

Risposte in chat corrette secondo il controllo automatico: 64/71 (90%).

## Da dichiarare insieme ai numeri

1. **I documenti sono inventati**, da chi ha scritto anche il programma. I risultati su documenti reali saranno probabilmente più bassi.
2. **La misura finale non è indipendente**: alcune regole sono state corrette dopo aver visto gli errori della prima.
   Escludendo i documenti e le domande usati nel confronto tra modelli e nella messa a punto iniziale, la prima misura dà: scadenze 33/34, precisione 33/42, chat 36/42, astensione 9/9.
   Neanche questi casi sono del tutto nuovi: la lettura delle date di fine contratto era stata controllata prima su tutti i rinnovi.
3. **Le annotazioni sono una proposta**: vanno rifatte da due persone (vedi `annotazione.md`), poi si ripetono le misure.
4. **Le citazioni** sono controllate solo sul documento. L'obiettivo chiede che pagina e paragrafo sostengano la risposta: serve il voto manuale. 91% è vicinissimo alla soglia.
5. Le misure sono fatte su un solo computer. Il profilo di riferimento va verificato sul PC Windows.

## Router e due percorsi (B) contro agente unico (A)

36 messaggi, stesso modello.

| | A | B |
|---|---|---|
| Instradamento corretto | 20/36 | 36/36 |
| Risposte corrette | 7/18 | 17/18 |
| Astensione corretta | 6/6 | 5/6 |
| Promemoria corretti | 7/8 | 8/8 |
| Tempo, mediana e 95% | 2,2 s e 8,6 s | 1,4 s e 2,4 s |

Limiti: pochi messaggi, e B è stata messa a punto molto più di A. Due regole di B sono state aggiunte dopo aver visto suoi errori su questi stessi messaggi (prima: instradamento 35/36, promemoria 6/8).
Un primo confronto è stato scartato, perché A riceveva uno schema incompleto.

## Errori noti

- Promemoria inutili: «lettura del contatore consigliata» nelle bollette del gas, periodi di copertura, impegni dell'azienda verso il cliente.
- Scansioni: 12 scadenze trovate su 14.
- Chat: a volte dice «non trovo» anche se l'informazione c'è, oppure risponde a una sola di due richieste.
- Chat: due risposte sbagliate con sicurezza: l'importo di un'altra bolletta e una parola senza senso («oscurato»).

## Servizio di notifica (macOS)

Processore 0,04%. Memoria 29 MB come footprint di macOS, 53 MB come RSS, che include le librerie condivise. L'obiettivo di 50 MB non dice quale misura usare.
Pulsanti «Fatto», «Ricordamelo domani» e «Apri» verificati con notifiche vere su Mac. Windows e Linux ancora da provare.

## Controllo su 8 documenti nuovi (`documenti_di_prova`)

Scritti dopo la misura finale, con le attese fissate prima di provarli. Al primo tentativo: scadenze 11/12, proposte corrette 11/15, chat 14/15, astensione 2/2.
L'errore («valido dal ... al ...» non riconosciuto come fine del contratto) è stato poi corretto: 12/12, proposte corrette 12/14.
La misura completa sui 43 documenti è precedente a questa correzione. Dopo la correzione sono state ricontrollate solo le date di fine contratto dei 9 rinnovi, tutte giuste.
