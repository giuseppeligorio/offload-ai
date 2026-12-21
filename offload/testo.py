"""Riconoscimento deterministico di date, numeri e ricorrenze nel testo italiano."""

from __future__ import annotations

import re
from datetime import date

MESI = ("gennaio febbraio marzo aprile maggio giugno luglio agosto settembre ottobre novembre dicembre").split()
_UNITA = ("zero uno due tre quattro cinque sei sette otto nove dieci undici dodici tredici quattordici quindici "
          "sedici diciassette diciotto diciannove").split()
_DECINE = {20: "venti", 30: "trenta", 40: "quaranta", 50: "cinquanta", 60: "sessanta", 70: "settanta",
           80: "ottanta", 90: "novanta"}


def _parole_numero() -> dict[str, int]:
    parole = {p: i for i, p in enumerate(_UNITA)} | {"un": 1, "una": 1}
    for base, nome in _DECINE.items():
        parole[nome] = base
        for i in range(1, 10):
            radice = nome[:-1] if i in (1, 8) else nome
            parole[radice + _UNITA[i]] = base + i
        parole[nome + "tré"] = base + 3
    for n, nome in ((100, "cento"), (120, "centoventi"), (150, "centocinquanta"), (180, "centottanta"),
                    (200, "duecento"), (365, "trecentosessantacinque")):
        parole[nome] = n
    return parole


NUMERI = _parole_numero()
_RE_DATE = re.compile(
    r"\b(?P<g>\d{1,2})\s*[/.\-]\s*(?P<m>\d{1,2})\s*[/.\-]\s*(?P<a>\d{4}|\d{2})\b"
    r"|\b(?P<a2>\d{4})-(?P<m2>\d{2})-(?P<g2>\d{2})\b"
    rf"|\b(?P<g3>\d{{1,2}}|primo)\s*[°º]?\s+(?P<m3>{'|'.join(MESI)})\s+(?P<a3>\d{{4}})\b", re.IGNORECASE)


def date_con_posizione(testo: str) -> list[tuple[date, int, int]]:
    trovate = []
    for m in _RE_DATE.finditer(testo):
        if m["g"]:
            g, me, a = int(m["g"]), int(m["m"]), int(m["a"])
            a += 2000 if a < 100 else 0
        elif m["a2"]:
            g, me, a = int(m["g2"]), int(m["m2"]), int(m["a2"])
        else:
            g = 1 if m["g3"].lower() == "primo" else int(m["g3"])
            me, a = MESI.index(m["m3"].lower()) + 1, int(m["a3"])
        try:
            trovate.append((date(a, me, g), m.start(), m.end()))
        except ValueError:
            continue
    return trovate


def trova_date(testo: str) -> list[date]:
    return [d for d, _, _ in date_con_posizione(testo)]


def trova_numeri(testo: str) -> set[int]:
    """Numeri in cifre o in lettere («tre» = 3)."""
    numeri = {int(n.replace(".", "")) for n in re.findall(r"\d{1,3}(?:\.\d{3})+|\d+", testo) if len(n) < 12}
    numeri |= {NUMERI[p] for p in re.findall(r"[a-zé]+", testo.lower()) if p in NUMERI}
    return numeri


_INTERVALLI = [(r"bimestral|ogni due mesi", "MONTHLY", 2), (r"trimestral|ogni tre mesi", "MONTHLY", 3),
               (r"quadrimestral|ogni quattro mesi", "MONTHLY", 4), (r"semestral|ogni sei mesi", "MONTHLY", 6),
               (r"annual[ei]|ogni anno|di ciascun anno|di ogni anno", "YEARLY", 1),
               (r"settimanal|ogni settimana", "WEEKLY", 1),
               (r"mensil|ogni mese|ciascun mese|al mese", "MONTHLY", 1)]
_RE_GIORNO_MESE = re.compile(
    r"giorno\s+(?P<a>\d{1,2}|[a-z]+)\b(?!\s*[/.]\s*\d)"
    r"|(?P<b>\d{1,2}|primo)\s*[°º]?\s+(?:giorno\s+)?(?:di|del)\s+(?:ogni|ciascun|mese)", re.IGNORECASE)


def regola_da_testo(testo: str) -> str | None:
    """RRULE ricavata da formule note, per esempio «il giorno 5 di ogni mese»."""
    minuscolo = testo.lower()
    for schema, frequenza, intervallo in _INTERVALLI:
        if not re.search(schema, minuscolo):
            continue
        regola = f"FREQ={frequenza}" + (f";INTERVAL={intervallo}" if intervallo > 1 else "")
        if frequenza == "MONTHLY":
            m = _RE_GIORNO_MESE.search(minuscolo)
            if m:
                g = m["a"] or m["b"]
                n = int(g) if g.isdigit() else 1 if g == "primo" else NUMERI.get(g, 0)
                if 1 <= n <= 31:
                    regola += f";BYMONTHDAY={n}"
            elif "ultimo giorno" in minuscolo or "fine mese" in minuscolo:
                regola += ";BYMONTHDAY=-1"
        elif frequenza == "YEARLY":
            m = re.search(rf"(\d{{1,2}}|primo)\s*[°º]?\s+({'|'.join(MESI)})", minuscolo)
            if m:
                g = 1 if m[1] == "primo" else int(m[1])
                regola += f";BYMONTH={MESI.index(m[2]) + 1};BYMONTHDAY={g}"
        return regola
    return None
