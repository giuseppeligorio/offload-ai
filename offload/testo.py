"""Riconoscimento deterministico di date, numeri e ricorrenze nel testo italiano."""

from __future__ import annotations

import re
from calendar import monthrange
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


def date_impossibili(testo: str) -> list[str]:
    """Date scritte bene ma che non esistono, come 30/02/2027. I numeri che somigliano a una data non contano."""
    trovate = []
    for m in _RE_DATE.finditer(testo):
        g, me, a = m["g"] or m["g2"] or m["g3"], m["m"] or m["m2"], m["a"] or m["a2"] or m["a3"]
        mese = int(me) if me else MESI.index(m["m3"].lower()) + 1
        if len(a) == 4 and g.isdigit() and 29 <= int(g) <= 31 and 1 <= mese <= 12 and int(a) and int(g) > monthrange(int(a), mese)[1]:
            trovate.append(m[0])
    return list(dict.fromkeys(trovate))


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
            if re.search(r"ultimo\s+giorno|fine\s+(?:del\s+)?mese|fine\s+di\s+ogni\s+mese", minuscolo):
                regola += ";BYMONTHDAY=-1"
            elif m:
                g = m["a"] or m["b"]
                n = int(g) if g.isdigit() else 1 if g == "primo" else NUMERI.get(g, 0)
                if 1 <= n <= 31:
                    regola += f";BYMONTHDAY={n}"
        elif frequenza == "YEARLY":
            m = re.search(rf"(\d{{1,2}}|primo)\s*[°º]?\s+({'|'.join(MESI)})", minuscolo)
            if m:
                g = 1 if m[1] == "primo" else int(m[1])
                regola += f";BYMONTH={MESI.index(m[2]) + 1};BYMONTHDAY={g}"
        return regola
    return None


_PERIODICO = re.compile(r"\bogni\b|\bciascun|mensil|bimestr|trimestr|quadrimestr|semestr|\bannu|settiman|periodic"
                        r"|\bal mese\b|\ball['’]anno\b|\brate\b", re.IGNORECASE)
_VARIAZIONE = re.compile(r"\bpass(?:a|erà|ano|eranno)\s+da\b|\baument\w+\s+(?:da|a|di)\b", re.IGNORECASE)


def parla_di_ripetizione(testo: str) -> bool:
    """Vero se il testo dice che qualcosa si ripete, e non solo che un prezzo cambia."""
    return bool(_PERIODICO.search(testo)) and not _VARIAZIONE.search(testo)


def senza_giorno(regola: str | None) -> bool:
    """«Ogni mese» non basta per sapere quando: manca il giorno."""
    return not re.search(r"BYMONTHDAY|BYDAY|BYYEARDAY", regola or "")


_CIFRA = r"(\d{1,3}(?:\.\d{3})+|\d+)(?:,(\d{2}))?(?!\d)"
_IMPORTO = re.compile(rf"(?:euro|€)\s*{_CIFRA}|(?<![\d.,]){_CIFRA}\s*(?:euro\b|€)", re.IGNORECASE)
_RATA = re.compile(rf"\brat[ae]\b[^.;\d]{{0,30}}?(?:euro|€)\s*{_CIFRA}", re.IGNORECASE)
_NON_SPESA = re.compile(r"\bmora\b|penal|sanzion|interess|cauzion|franchigi|massimal|acconto", re.IGNORECASE)


def _centesimi(m: re.Match) -> int:
    intero, decimali = [g for g in m.groups() if g is not None][0], next((g for g in m.groups()[1::2] if g), "00")
    return int(intero.replace(".", "")) * 100 + int(decimali)


def importo_della_scadenza(testo: str, giorno: date | None) -> int | None:
    """Importo in centesimi scritto nella frase della scadenza. Se non è uno solo non si indovina: None."""
    frasi = [f for f in re.split(r"(?<=[.;])\s+(?=[A-ZÈÀ])", re.sub(r"\s+", " ", testo)) if not _NON_SPESA.search(f)]
    sue = [f for f in frasi if (giorno and giorno in trova_date(f)) or (not giorno and regola_da_testo(f))]
    for gruppo in (sue, frasi):  # prima la frase con la data, poi tutto il paragrafo
        for schema in (_RATA, _IMPORTO):
            valori = {_centesimi(m) for f in gruppo for m in schema.finditer(f)}
            if len(valori) == 1:
                return valori.pop()
            if len(valori) > 1 and schema is _IMPORTO:
                return None
    return None


def in_euro(centesimi: int) -> str:
    return f"{centesimi / 100:,.2f}".replace(",", " ").replace(".", ",").replace(" ", ".")
