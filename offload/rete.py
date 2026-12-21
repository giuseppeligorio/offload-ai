"""Blocco esplicito delle connessioni verso l'esterno (RS-12.1).

`attiva_blocco` sostituisce la connessione dei socket Python: ogni indirizzo che non
sia il computer locale viene rifiutato, qualunque libreria faccia la richiesta.
"""

from __future__ import annotations

import ipaddress
import os
import socket

import psutil


class ConnessioneEsternaBloccata(OSError):
    pass


def e_locale(host: str) -> bool:
    if host in ("localhost", ""):
        return True
    try:
        return ipaddress.ip_address(host.split("%")[0]).is_loopback
    except ValueError:
        return False


def _controlla(sock: socket.socket, indirizzo) -> None:
    if sock.family in (socket.AF_INET, socket.AF_INET6) and not e_locale(str(indirizzo[0])):
        raise ConnessioneEsternaBloccata("Offload non apre connessioni verso l'esterno")


def attiva_blocco() -> None:
    if getattr(socket.socket, "_offload_bloccato", False):
        return
    connetti, connetti_ex, invia = socket.socket.connect, socket.socket.connect_ex, socket.socket.sendto
    risolvi = socket.getaddrinfo

    def connect(self, indirizzo):
        _controlla(self, indirizzo)
        return connetti(self, indirizzo)

    def connect_ex(self, indirizzo):
        _controlla(self, indirizzo)
        return connetti_ex(self, indirizzo)

    def sendto(self, dati, *resto):
        _controlla(self, resto[-1])
        return invia(self, dati, *resto)

    def getaddrinfo(host, *a, **k):
        # Anche la sola ricerca DNS farebbe uscire un'informazione.
        nome = host.decode() if isinstance(host, bytes) else host
        if nome is not None and not e_locale(nome):
            raise ConnessioneEsternaBloccata("Offload non apre connessioni verso l'esterno")
        return risolvi(host, *a, **k)

    socket.socket.connect, socket.socket.connect_ex, socket.socket.sendto = connect, connect_ex, sendto
    socket.getaddrinfo = getaddrinfo
    socket.socket._offload_bloccato = True


def connessioni_esterne() -> list[str]:
    """Connessioni o ascolti non locali del processo: vuota significa «Tutto in locale» (RS-12.22)."""
    esterne = []
    for c in psutil.Process(os.getpid()).net_connections(kind="inet"):
        if c.raddr and not e_locale(c.raddr.ip):
            esterne.append(f"{c.raddr.ip}:{c.raddr.port}")
        elif c.status == psutil.CONN_LISTEN and not e_locale(c.laddr.ip):
            esterne.append(f"ascolto su {c.laddr.ip}:{c.laddr.port}")
    return esterne
