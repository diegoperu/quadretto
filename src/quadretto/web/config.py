"""Configurazione del servizio web: dove stanno i dati e come si comportano i cookie."""

from __future__ import annotations

import os
import socket
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_WEB_DIR = "/var/lib/quadretto-web"
WEB_DIR_VARIABLE = "QUADRETTO_WEB_DIR"
DEFAULT_TLS_CERT = "/etc/quadretto-web/tls/cert.pem"


def default_web_dir() -> Path:
    return Path(os.environ.get(WEB_DIR_VARIABLE, DEFAULT_WEB_DIR))


def default_host_names() -> tuple[str, ...]:
    return (f"{socket.gethostname().lower()}.local", "localhost")


@dataclass(frozen=True)
class WebConfig:
    # Dati condivisi con il renderer (impostazioni, stato, foto).
    data_dir: Path
    # Dati solo del web (hash della password, sessioni, chiave dei moduli, miniature). Mai leggibili dal renderer.
    web_dir: Path
    # Falso solo in sviluppo sul PC, in HTTP su 127.0.0.1: i cookie Secure non verrebbero mai inviati.
    secure_cookies: bool = True
    # Nomi accettati nell'header Host, oltre agli indirizzi IP (difesa dal DNS rebinding).
    host_names: tuple[str, ...] = field(default_factory=default_host_names)
    tls_cert: Path | None = None
