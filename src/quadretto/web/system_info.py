"""Informazioni per la pagina Sistema. Su un PC (sviluppo) molti valori mancano: si mostrano come non disponibili."""

from __future__ import annotations

import hashlib
import shutil
import ssl
import socket
from dataclasses import dataclass
from pathlib import Path

_MAX_READ = 64 * 1024


@dataclass(frozen=True)
class SystemInfo:
    hostname: str
    uptime_seconds: int | None
    temperature_c: float | None
    memory_available_mb: int | None
    memory_total_mb: int | None
    disk_free_mb: int | None
    disk_total_mb: int | None
    certificate_sha256: str | None


def _read_text(path: Path) -> str | None:
    try:
        with path.open("rb") as handle:
            return handle.read(_MAX_READ).decode("ascii", errors="replace")
    except OSError:
        return None


def _uptime() -> int | None:
    text = _read_text(Path("/proc/uptime"))
    try:
        return int(float(text.split()[0])) if text else None
    except (ValueError, IndexError):
        return None


def _temperature() -> float | None:
    text = _read_text(Path("/sys/class/thermal/thermal_zone0/temp"))
    try:
        return round(int(text.strip()) / 1000, 1) if text else None
    except ValueError:
        return None


def _memory() -> tuple[int | None, int | None]:
    text = _read_text(Path("/proc/meminfo"))
    if not text:
        return None, None
    values = {}
    for line in text.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[0] in ("MemTotal:", "MemAvailable:") and parts[1].isdigit():
            values[parts[0]] = int(parts[1]) // 1024
    return values.get("MemAvailable:"), values.get("MemTotal:")


def _disk(path: Path) -> tuple[int | None, int | None]:
    try:
        usage = shutil.disk_usage(path)
    except OSError:
        return None, None
    return usage.free // (1024 * 1024), usage.total // (1024 * 1024)


def certificate_fingerprint(cert: Path | None) -> str | None:
    """Impronta SHA-256 del certificato HTTPS, da confrontare con quella che mostra il telefono."""
    if cert is None:
        return None
    text = _read_text(cert)
    if not text:
        return None
    try:
        der = ssl.PEM_cert_to_DER_cert(text)
    except ValueError:
        return None
    digest = hashlib.sha256(der).hexdigest().upper()
    return ":".join(digest[n:n + 2] for n in range(0, len(digest), 2))


def collect(data_dir: Path, cert: Path | None) -> SystemInfo:
    available, total = _memory()
    free, disk_total = _disk(data_dir)
    return SystemInfo(
        hostname=socket.gethostname(),
        uptime_seconds=_uptime(),
        temperature_c=_temperature(),
        memory_available_mb=available,
        memory_total_mb=total,
        disk_free_mb=free,
        disk_total_mb=disk_total,
        certificate_sha256=certificate_fingerprint(cert),
    )
