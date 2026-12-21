"""Crea i documenti da caricare a mano per provare l'app: python -m valutazione.genera_prova

Sono inventati e diversi da quelli del dataset. Le attese sono scritte qui prima di provarli nell'app.
"""

from __future__ import annotations

from pathlib import Path

from .genera_dataset import PRIVACY, SPESE, STATO, USO, ass, d, pdf, rel, ric, rin, scansiona

CARTELLA = Path(__file__).parent.parent / "documenti_di_prova"
NOTA = "Documento inventato per provare il programma: persone, aziende e importi non sono reali."


def documenti() -> list[dict]:
    return [
        d("Affitto via dei Tigli", "Contratto di locazione ad uso abitativo", [
            "Tra il signor Aldo Benassi, locatore, e la signora Irene Colli, conduttrice, si conviene quanto segue.",
            ("Art. 1 - Oggetto", "Il locatore concede in locazione l'appartamento di via dei Tigli 18, Modena, terzo piano, composto da due camere, cucina, bagno e cantina."),
            ("Art. 2 - Durata", "Il contratto ha durata di quattro anni, dal 01/09/2025 al 31/08/2029."),
            ("Art. 3 - Rinnovo e disdetta", "Alla scadenza il contratto si rinnova tacitamente per altri quattro anni, salvo disdetta da comunicare con lettera raccomandata almeno sei mesi prima della scadenza."),
            ("Art. 4 - Canone", "Il canone è di euro 720,00 al mese, da pagare con bonifico entro il giorno 5 di ogni mese."),
            ("Art. 5 - Deposito cauzionale", "La conduttrice ha versato euro 2.160,00, pari a tre mensilità. La somma sarà restituita al termine della locazione, dopo la verifica dello stato dell'immobile."),
            USO, STATO, SPESE,
            ("Animali", "È consentito tenere un animale domestico di piccola taglia, nel rispetto del regolamento condominiale."),
            ("Riparazioni", "Le piccole riparazioni sono a carico della conduttrice. Il locatore provvede alla manutenzione straordinaria, compresa la sostituzione della caldaia."),
            ("Trattamento dei dati", PRIVACY)],
          [rin("2029-08-31", 6, "mesi", "2029-02-28", 1, "salvo disdetta"), ric("FREQ=MONTHLY;BYMONTHDAY=5", 1, "ogni mese")],
          [("Quanto è il deposito cauzionale di via dei Tigli?", "2.160,00 euro"), ("Posso tenere un cane nell'appartamento di via dei Tigli?", "Sì, se di piccola taglia"), ("Chi paga la sostituzione della caldaia?", "Il locatore")]),
        d("Bolletta Lume Energia", "Lume Energia S.r.l. - Fornitura di energia elettrica", [
            "Intestataria: Irene Colli. Data di emissione: 11/12/2026. Periodo: ottobre e novembre 2026.",
            [["Voce", "Importo"], ["Energia", "euro 58,10"], ["Trasporto e oneri", "euro 24,30"], ["Imposte", "euro 14,00"]],
            "Totale da pagare: euro 96,40. Il pagamento va effettuato entro il 12/01/2027.",
            "Consumo del periodo: 214 kWh."],
          [ass("2027-01-12", 1, "pagamento")],
          [("Quanto devo pagare a Lume Energia?", "96,40 euro"), ("Quanti kWh ho consumato?", "214 kWh")]),
        d("Polizza moto", "Assicurazione Due Ruote - Condizioni di polizza", [
            "Contraente: Marco Vitali. Veicolo: scooter Aria 125, targa di prova AB00000.",
            ("Durata", "La copertura decorre dal 01/07/2026 e cessa il 30/06/2027. Il contratto non prevede il rinnovo automatico."),
            ("Premio", "Il premio annuo è di euro 296,00, diviso in due rate uguali. La seconda rata di euro 148,00 deve essere pagata entro il 31/12/2026."),
            ("Sinistri", "In caso di incidente l'assicurato deve denunciarlo alla compagnia entro tre giorni lavorativi dall'accaduto."),
            ("Franchigia", "Per il furto resta a carico dell'assicurato una franchigia di euro 200,00.")],
          [ass("2027-06-30", 1, "cessa", "altro"), ass("2026-12-31", 1, "seconda rata"), rel("incidente", 3, "giorni", 1, "incidente", "CONDIZIONATA", lavorativi=True)],
          [("Quanto è la franchigia per il furto della moto?", "200,00 euro"), ("Quanto costa in un anno l'assicurazione dello scooter?", "296,00 euro")]),
        d("Raccomandata lavori tetto", "Studio Amministrazioni Riva", [
            "Raccomandata con ricevuta di ritorno. Modena, 14 dicembre 2026. Gentile signora Colli,",
            "l'assemblea ha approvato il rifacimento del tetto. La quota a Suo carico è di euro 385,00.",
            "La somma va versata entro 45 giorni dal ricevimento della presente lettera, sul conto del condominio.",
            "I lavori saranno eseguiti dalla ditta Coperture Emiliane. Distinti saluti."],
          [rel("ricevimento", 45, "giorni", 1, "quota", categoria="pagamento")],
          [("Quanto devo pagare per il tetto?", "385,00 euro"), ("Quale ditta farà i lavori del tetto?", "Coperture Emiliane")], "media"),
        d("Abbonamento piscina", "Centro Nuoto Delfino - Abbonamento annuale", [
            "Abbonata: Irene Colli. L'abbonamento è valido dal 10/02/2026 al 09/02/2027 e costa euro 410,00.",
            "Alla scadenza l'abbonamento si rinnova automaticamente per dodici mesi, salvo disdetta scritta da inviare almeno 30 giorni prima.",
            "L'abbonamento comprende l'accesso alla vasca grande e due lezioni di prova con l'istruttore."],
          [rin("2027-02-09", 30, "giorni", "2027-01-10", 1, "salvo disdetta")],
          [("Quanto costa l'abbonamento in piscina?", "410,00 euro"), ("Quante lezioni di prova sono comprese in piscina?", "Due")]),
        d("Corso di fotografia", "Scuola d'arte Il Chiostro - Conferma di iscrizione", [
            "Confermiamo l'iscrizione di Marco Vitali al corso di fotografia, tenuto dalla docente Sofia Neri.",
            "Il costo del corso è di euro 360,00. L'acconto di euro 120,00 è stato ricevuto.",
            "Il saldo di euro 240,00 va versato entro il 18/01/2027.",
            "Il modulo per l'attestato deve essere consegnato in segreteria entro il 30 aprile 2027."],
          [ass("2027-01-18", 1, "saldo"), ass("2027-04-30", 1, "modulo", "adempimento")],
          [("Chi insegna fotografia?", "Sofia Neri"), ("Quanto manca da pagare per il corso di fotografia?", "240,00 euro")]),
        d("Garanzia caldaia", "Termica Appennino - Certificato di garanzia", [
            "Caldaia modello Focolare 24, installata il 22/10/2026 in via dei Tigli 18, Modena.",
            "Il primo controllo gratuito deve essere prenotato entro il 20/03/2027.",
            "In caso di guasto il cliente deve segnalarlo entro 60 giorni dalla scoperta.",
            "Assistenza: tutti i giorni feriali, dalle 8 alle 18."],
          [ass("2027-03-20", 1, "controllo", "adempimento"), rel("scoperta", 60, "giorni", 1, "guasto", "CONDIZIONATA")],
          [("Quando è stata installata la caldaia?", "22/10/2026")], "scarsa"),
        d("Istruzioni macchina caffe", "Macchina da caffè Aroma 3 - Istruzioni", [
            "Riempire il serbatoio con acqua fresca. Il serbatoio contiene 1,2 litri.",
            "Accendere e attendere che la spia diventi verde, poi inserire la capsula.",
            "Per una pulizia corretta svuotare il cassetto delle capsule quando è pieno."],
          [], [("Quanti litri contiene il serbatoio della macchina del caffè?", "1,2 litri")]),
    ]


def main() -> None:
    CARTELLA.mkdir(exist_ok=True)
    for n, x in enumerate(documenti()):
        dati = pdf(x["titolo"], x["blocchi"] + [NOTA])
        (CARTELLA / f"{x['nome']}.pdf").write_bytes(scansiona(dati, 500 + n, x["scansione"]) if x["scansione"] else dati)
    print(len(documenti()), "documenti in", CARTELLA.name)


if __name__ == "__main__":
    main()
