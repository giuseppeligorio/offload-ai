"""ServizioSentinella: notifiche in background senza modello linguistico (RS-9, RS-10).

Importa solo la libreria standard e, all'avvio, la libreria di notifica del sistema:
deve restare sotto i 50 MB di memoria (RS-9.14).
"""

from __future__ import annotations

import asyncio
import os
import socket
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from pathlib import Path

INTERVALLO = 30  # secondi: garantisce la puntualità entro 60 s (RS-9.16)
PAUSA_LUNGA = timedelta(minutes=10)  # oltre, il computer era spento o sospeso


@dataclass
class Notifica:
    titolo: str
    testo: str
    scadenza_id: str | None = None
    promemoria_id: str | None = None
    data_evento: str | None = None
    ids: list[str] = field(default_factory=list)


def quando(evento: date, oggi: date) -> str:
    giorni = (evento - oggi).days
    if giorni < 0:
        return f"scaduta il {evento:%d/%m/%Y}"
    return {0: "scade oggi", 1: "scade domani"}.get(giorni, f"scade tra {giorni} giorni, il {evento:%d/%m/%Y}")


class ServizioSentinella:
    def __init__(self, registro, mostra: Callable[[Notifica], None], orologio: Callable[[], datetime] = datetime.now):
        self.registro, self.mostra_notifica, self.orologio = registro, mostra, orologio

    @property
    def ultimo_controllo(self) -> datetime | None:
        valore = self.registro.leggi_stato("ultimo_controllo")
        return datetime.fromisoformat(valore) if valore else None

    def in_silenzio(self, adesso: datetime) -> bool:
        if self.registro.leggi_stato("silenzio_attivo") != "True":
            return False
        inizio = time.fromisoformat(self.registro.leggi_stato("silenzio_inizio", "22:00"))
        fine = time.fromisoformat(self.registro.leggi_stato("silenzio_fine", "08:00"))
        ora = adesso.time()
        return inizio <= ora < fine if inizio <= fine else ora >= inizio or ora < fine

    def controlla_promemoria(self) -> list[Notifica]:
        """Un giro di controllo. Restituisce le notifiche mostrate."""
        adesso, ultimo = self.orologio(), self.ultimo_controllo
        spento = ultimo is not None and adesso - ultimo > PAUSA_LUNGA
        if spento:
            self.registro.scrivi_stato("recupero", ultimo.isoformat())
        self.registro.scrivi_stato("ultimo_controllo", adesso.isoformat())
        if self.in_silenzio(adesso):
            return []  # restano «dovuti» e si mostrano al termine della fascia (RS-9.9)
        mostrate = self.recupera_dopo_spegnimento(adesso) if self.registro.leggi_stato("recupero") else []
        for p in self.registro.dovuti(adesso):
            n = Notifica(p["titolo"], quando(date.fromisoformat(p["data_evento"]), adesso.date()).capitalize() + ".",
                         p["scadenza_id"], p["id"], p["data_evento"], [p["id"]])
            self._mostra(n)
            mostrate.append(n)
        return mostrate + self._riepilogo_mattutino(adesso)

    def recupera_dopo_spegnimento(self, adesso: datetime) -> list[Notifica]:
        """Una sola notifica per tutto ciò che era dovuto a computer spento (RS-10.2)."""
        self.registro.scrivi_stato("recupero", "")
        dovuti = self.registro.dovuti(adesso)
        if not dovuti:
            return []
        oggi = adesso.date()
        eventi = {(p["scadenza_id"], p["data_evento"]): p["titolo"] for p in dovuti}
        for e in self.registro.eventi_tra(oggi, oggi + timedelta(days=7)):
            eventi[(e["scadenza_id"], e["data_evento"])] = e["titolo"]
        ordinati = sorted(((date.fromisoformat(d), t) for (_, d), t in eventi.items()))
        passate = sum(d < oggi for d, _ in ordinati)
        prossime = len(ordinati) - passate
        parti = []
        if passate:
            parti.append(f"{passate} scadenz{'a superata' if passate == 1 else 'e superate'}")
        if prossime:
            parti.append(f"{prossime} in arrivo")
        righe = [f"{t}: {quando(d, oggi)}" for d, t in ordinati[:4]]
        if len(ordinati) > 4:
            righe.append(f"e altre {len(ordinati) - 4}")
        n = Notifica("Mentre il computer era spento: " + ", ".join(parti), "\n".join(righe), ids=[p["id"] for p in dovuti])
        self._mostra(n)
        return [n]

    def _riepilogo_mattutino(self, adesso: datetime) -> list[Notifica]:
        ora = int(self.registro.leggi_stato("ora_promemoria", "9"))
        oggi = adesso.date()
        if (self.registro.leggi_stato("riepilogo_mattutino") != "True" or not ora <= adesso.hour < 12
                or self.registro.leggi_stato("ultimo_riepilogo") == oggi.isoformat()):
            return []
        self.registro.scrivi_stato("ultimo_riepilogo", oggi.isoformat())
        eventi = self.registro.eventi_tra(oggi, oggi + timedelta(days=7))
        if not eventi:
            return []
        n = Notifica("Le scadenze dei prossimi 7 giorni", "\n".join(
            f"{e['titolo']}: {quando(date.fromisoformat(e['data_evento']), oggi)}" for e in eventi[:5]))
        self._mostra(n)
        return [n]

    def _mostra(self, n: Notifica) -> None:
        # Prima si segna, poi si mostra: un'interruzione non può produrre doppioni (RS-10.3).
        self.registro.segna(n.ids, "mostrato")
        self.mostra_notifica(n)

    # --- azioni rapide (RS-9.6) ---
    def fatto(self, n: Notifica) -> None:
        self.registro.completa(n.scadenza_id, n.data_evento, self.orologio())

    def ricordamelo_domani(self, n: Notifica) -> None:
        self.registro.posticipa(n.promemoria_id, self.orologio() + timedelta(days=1))


def apri(scadenza_id: str | None) -> None:
    """Apre l'app sulla scadenza, avviandola se è chiusa (RS-9.7)."""
    from .percorsi import PORTA
    base = f"http://127.0.0.1:{PORTA}"
    destinazione = f"{base}/#scadenza={scadenza_id}" if scadenza_id else f"{base}/#scadenze"
    try:
        socket.create_connection(("127.0.0.1", PORTA), timeout=1).close()
        import webbrowser  # caricato solo al clic, per tenere bassa la memoria
        webbrowser.open(destinazione)
    except OSError:
        subprocess.Popen([sys.executable, "-m", "offload", "--apri", destinazione], start_new_session=True,
                         cwd=Path(__file__).resolve().parent.parent, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def avviso_semplice(n: Notifica) -> None:
    """macOS, se le notifiche di Python non sono autorizzate: avviso senza pulsanti, ma non si perde la scadenza."""
    copione = "on run a\ndisplay notification (item 2 of a) with title (item 1 of a)\nend run"
    subprocess.Popen(["osascript", "-e", copione, n.titolo, n.testo], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


async def esegui() -> None:
    from desktop_notifier import Button, DesktopNotifier

    from .percorsi import cartella_dati
    from .registro import Registro

    ciclo = asyncio.get_running_loop()
    notificatore = DesktopNotifier(app_name="Offload AI")
    in_corso: set[asyncio.Task] = set()

    # La richiesta resta in attesa finché l'utente non risponde: non deve fermare i controlli.
    autorizzazione = ciclo.create_task(notificatore.request_authorisation())

    async def invia(n: Notifica) -> None:
        concessa = await autorizzazione
        if not concessa and sys.platform == "darwin":
            return avviso_semplice(n)
        apri_qui = lambda: apri(n.scadenza_id)
        bottoni = [Button("Apri", on_pressed=apri_qui)]
        if n.promemoria_id:
            bottoni = [Button("Fatto", on_pressed=lambda: sentinella.fatto(n)),
                       Button("Ricordamelo domani", on_pressed=lambda: sentinella.ricordamelo_domani(n)), *bottoni]
        await notificatore.send(title=n.titolo, message=n.testo, buttons=bottoni, on_clicked=apri_qui)

    def annota(compito: asyncio.Task) -> None:
        if not compito.cancelled() and compito.exception() is None:
            registro.scrivi_stato("notifiche_autorizzate", str(bool(compito.result())))

    autorizzazione.add_done_callback(annota)

    def mostra(n: Notifica) -> None:
        compito = ciclo.create_task(invia(n))
        in_corso.add(compito)
        compito.add_done_callback(in_corso.discard)

    cartella = cartella_dati()
    registro = Registro(cartella)
    sentinella = ServizioSentinella(registro, mostra)
    (cartella / "sentinella.pid").write_text(str(os.getpid()))
    while True:
        sentinella.controlla_promemoria()
        await asyncio.sleep(INTERVALLO)


def _ciclo_eventi():
    """Su macOS i clic sui pulsanti arrivano solo se asyncio gira dentro il ciclo di eventi del sistema."""
    if sys.platform != "darwin":
        return None
    from rubicon.objc.eventloop import RubiconEventLoop
    return RubiconEventLoop


if __name__ == "__main__":
    with asyncio.Runner(loop_factory=_ciclo_eventi()) as esecutore:
        esecutore.run(esegui())
