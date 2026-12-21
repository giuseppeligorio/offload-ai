"""Confronto sperimentale della Sezione 5.5.

Variante A: un solo agente in stile ReAct con due strumenti (cerca_documenti, proponi_scadenza) e un unico prompt.
Variante B: router più due sotto-grafi, cioè l'applicazione.
"""

from __future__ import annotations

import json
import statistics
import time

from pydantic import ValidationError

from offload.domande import SottoGrafoDomande
from offload.llm import ModelloLocale, ModelloNonDisponibile
from offload.modelli import Interpretazione
from offload.router import Assistente, Router
from offload.scadenze import SottoGrafoScadenze

# messaggio, intento atteso, controllo sul risultato (data finale o regola; None se basta l'intento)
RICHIESTE_SCADENZA = [
    ("Ricordami di pagare la rata della macchina il 5 marzo 2027", "2027-03-05"),
    ("Aggiungi al calendario la visita dal dentista del 14/04/2027", "2027-04-14"),
    ("Mi serve un promemoria per rinnovare il passaporto entro il 30 giugno 2027", "2027-06-30"),
    ("Devo consegnare la tesi entro il 12/02/2027, segnalo", "2027-02-12"),
    ("Crea un promemoria: affitto ogni mese il giorno 3", "BYMONTHDAY=3"),
    ("Avvisami per il pagamento della TARI del 16/05/2027", "2027-05-16"),
    ("Non farmi dimenticare la revisione dell'auto del 20 settembre 2027", "2027-09-20"),
    ("Imposta una scadenza per la disdetta della palestra il 15/12/2027", "2027-12-15"),
]
ALTRO = ["Ciao!", "Grazie mille", "Raccontami una barzelletta", "Buongiorno, come va?"]

def _schema_piano(modello) -> dict:
    """Risolve i riferimenti $ref: il formato degli strumenti li perde, e l'agente non vedrebbe i valori ammessi."""
    schema = modello.model_json_schema()
    definizioni = schema.pop("$defs", {})

    def risolvi(x):
        if isinstance(x, list):
            return [risolvi(v) for v in x]
        if not isinstance(x, dict):
            return x
        if "$ref" in x:
            return risolvi(definizioni[x["$ref"].split("/")[-1]] | {k: v for k, v in x.items() if k != "$ref"})
        if "anyOf" in x:  # campo facoltativo: resta il solo tipo utile
            utili = [v for v in x["anyOf"] if v.get("type") != "null"]
            if len(utili) == 1:
                return risolvi(utili[0] | {k: v for k, v in x.items() if k not in ("anyOf", "default")})
        return {k: risolvi(v) for k, v in x.items()}

    return risolvi(schema)


STRUMENTI = [
    {"type": "function", "function": {"name": "cerca_documenti", "description": "Cerca paragrafi nei documenti dell'utente",
     "parameters": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}}},
    {"type": "function", "function": {"name": "proponi_scadenza", "description": "Propone una scadenza o un promemoria all'utente",
     "parameters": _schema_piano(Interpretazione)}},
]
PROMPT_A = """Sei l'assistente personale di un utente per i suoi documenti. Hai due strumenti:
- cerca_documenti: per rispondere a domande sui documenti. Usalo sempre prima di rispondere e cita documento e pagina. Se non trovi l'informazione scrivi esattamente "Non trovo questa informazione".
- proponi_scadenza: quando l'utente vuole un promemoria. tipo ASSOLUTA con data AAAA-MM-GG, oppure RICORRENTE con regola RRULE.
Per saluti o richieste non pertinenti rispondi brevemente senza strumenti. Rispondi in italiano."""


class VarianteA:
    def __init__(self, modello: ModelloLocale, domande: SottoGrafoDomande):
        self.modello, self.domande = modello, domande
        self.nomi = {d.id: d.nome for d in domande.archivio.documenti()}

    def rispondi(self, messaggio: str) -> dict:
        messaggi = [{"role": "system", "content": PROMPT_A}, {"role": "user", "content": messaggio}]
        esito = {"strumenti": [], "proposta": None, "validi": 0, "strutturati": 0, "testo": ""}
        for _ in range(4):
            r = self.modello.grezzo(messaggi, tools=STRUMENTI)
            messaggi.append(r)
            if not r.get("tool_calls"):
                esito["testo"] = r["content"]
                break
            for chiamata in r["tool_calls"]:
                nome, argomenti = chiamata["function"]["name"], chiamata["function"]["arguments"]
                esito["strumenti"].append(nome)
                if nome == "cerca_documenti":
                    trovati = self.domande.recupera_paragrafi(str(argomenti.get("query") or messaggio))
                    uscita = "\n\n".join(f"({self.nomi[p.documento_id]}, pagina {p.numero_pagina})\n{p.testo[:1500]}" for p, _ in trovati)
                else:
                    esito["strutturati"] += 1
                    try:
                        esito["proposta"] = Interpretazione.model_validate(argomenti)
                        esito["validi"] += 1
                        uscita = "Bozza creata, in attesa di conferma."
                    except ValidationError as errore:
                        uscita = "Argomenti non validi: " + "; ".join(
                            f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in errore.errors())
                messaggi.append({"role": "tool", "tool_name": nome, "content": uscita})
        esito["intento"] = ("scadenza" if "proponi_scadenza" in esito["strumenti"] else
                            "domanda" if "cerca_documenti" in esito["strumenti"] else "altro")
        return esito


def _giusta(proposta, atteso: str) -> bool:
    return bool(proposta) and (str(proposta.data) == atteso or atteso in (proposta.regola_ricorrenza or ""))


def confronta(nome_modello: str, campione: int | None) -> None:
    from .valuta import ArchivioDiProva, DATI, campiona, contiene, leggi_cache, p95, quota, salva
    letti = leggi_cache()
    domande = json.loads((DATI / "domande.json").read_text())
    n = campione or 24
    con = campiona([q for q in domande if q["tipo"] != "senza_risposta"], round(n * 0.75))
    senza = campiona([q for q in domande if q["tipo"] == "senza_risposta"], n - round(n * 0.75))
    prove = [(q["domanda"], "domanda", q["attesa"]) for q in con + senza]
    prove += [(m, "scadenza", a) for m, a in RICHIESTE_SCADENZA] + [(m, "altro", None) for m in ALTRO]
    metriche, dettagli = {}, {}
    for variante in ("A", "B"):
        m, archivio = ModelloLocale(nome_modello), ArchivioDiProva(letti)
        percorso_domande, percorso_scadenze = SottoGrafoDomande(archivio, m), SottoGrafoScadenze(m)
        sistema = (VarianteA(m, percorso_domande) if variante == "A" else
                   Assistente(Router(m), percorso_domande, percorso_scadenze, archivio))
        sistema.rispondi("Quanto pago di affitto?")  # carica il modello prima di misurare
        m.chiamate, tempi, righe = 0, [], []
        instradati = giuste = astenute = proposte = strutturati = validi = 0
        for testo, intento, attesa in prove:
            inizio = time.perf_counter()
            try:
                r = sistema.rispondi(testo)
            except ModelloNonDisponibile as errore:  # per esempio un modello senza chiamata di strumenti
                raise SystemExit(f"Variante {variante}: {errore}") from errore
            tempi.append(time.perf_counter() - inizio)
            if variante == "A":
                avuto, uscita, trovata = r["intento"], r["testo"], "non trovo" not in r["testo"].lower()
                proposta, strutturati, validi = r["proposta"], strutturati + r["strutturati"], validi + r["validi"]
            else:
                avuto, uscita, trovata = r.intento, r.testo, r.trovata
                proposta = r.scadenze[0] if r.scadenze else None
                strutturati, validi = strutturati + len(r.scadenze), validi + len(r.scadenze)
            instradati += avuto == intento
            ok = None
            if intento == "domanda" and attesa:
                ok = trovata and contiene(attesa, uscita)
                giuste += ok
            elif intento == "domanda":
                ok = not trovata
                astenute += ok
            elif intento == "scadenza":
                ok = _giusta(proposta, attesa)
                proposte += ok
            righe.append({"messaggio": testo, "atteso": intento, "avuto": avuto, "risposta": uscita, "ok": ok, "secondi": round(tempi[-1], 2)})
        metriche[variante] = {
            "instradamento": quota(instradati, len(prove)), "risposte_corrette": quota(giuste, len(con)),
            "astensione": quota(astenute, len(senza)), "promemoria_corretti": quota(proposte, len(RICHIESTE_SCADENZA)),
            "output_strutturati_validi": quota(validi, strutturati), "chiamate_al_modello_per_messaggio": round(m.chiamate / len(prove), 2),
            "secondi": {"mediana": round(statistics.median(tempi), 2), "p95": p95(tempi)}}
        dettagli[variante] = righe
    salva("confronto_A_B", nome_modello, {"metriche": metriche, "dettagli": dettagli})
