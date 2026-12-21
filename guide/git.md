# Git per il gruppo

Git tiene la cronologia dei file. GitHub è il sito che la ospita. **GitHub Desktop** permette di fare tutto senza comandi.

## Una volta sola

1. Ognuno crea un account su github.com e installa GitHub Desktop da desktop.github.com.
2. **Una sola persona**, quella che ha la cartella del progetto, la pubblica da GitHub Desktop (non serve creare prima il repository sul sito):
   1. Menu File > Add Local Repository, poi Choose e seleziona la cartella `Claude` dentro `Documenti/Offload_AI`.
   2. Compare l'avviso che la cartella non è un repository Git: clic su **create a repository**.
   3. Lascia nome e percorso come sono, README non selezionato, Git ignore e License su None. Clic su **Create Repository**.
   4. Se a sinistra, in Changes, ci sono dei file: scrivi «Prima versione» in basso e premi **Commit**.
   5. Clic su **Publish repository** in alto. Nome: `offload-ai`. Lascia attivo **Keep this code private**. Conferma.
3. La stessa persona, su github.com, apre il repository e in Settings > Collaborators invita gli altri tre e i docenti.
4. Gli altri accettano l'invito via email e in GitHub Desktop fanno File > Clone Repository.

## Ogni volta che lavori

1. **Fetch / Pull** prima di iniziare: prendi le modifiche degli altri.
2. Modifica i file.
3. In GitHub Desktop leggi le modifiche, scrivi un messaggio breve («Aggiunge le annotazioni delle polizze») e premi **Commit**.
4. **Push**: le mandi agli altri.

Ognuno fa i commit del proprio lavoro dal proprio account. Se due persone modificano lo stesso file GitHub segnala un conflitto: dividetevi i file prima.

**Mai nel repository:** documenti veri, passphrase, la cartella `.venv`.
