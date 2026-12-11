"""Password, limite ai tentativi e sessioni dell'interfaccia web.

- Password: un solo account (D4), hash argon2id in un file leggibile solo dal servizio web.
- Tentativi (D26): 5 errori per indirizzo in 15 minuti, poi attesa crescente; tetto globale di 30 errori all'ora.
  Tenuti in memoria: un riavvio li azzera, e il riavvio non si comanda dal web.
- Sessioni (D25): token casuale nel cookie, sul disco solo la sua impronta SHA-256; 30 giorni rinnovati a ogni uso.
"""

from __future__ import annotations

import hashlib
import logging
import re
import secrets
import threading
import time
from collections import OrderedDict, deque
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from ..core.errors import QuadrettoError
from ..core.jsonfile import read_json, write_atomic, write_json

SECRET_MODE = 0o600
MIN_PASSWORD_LENGTH = 10
MAX_PASSWORD_LENGTH = 128
MAX_HASH_BYTES = 1024

log = logging.getLogger(__name__)


class PasswordError(QuadrettoError):
    """Password nuova non accettabile (messaggio mostrabile)."""


def default_hasher() -> PasswordHasher:
    # Profilo OWASP per argon2id (19 MiB, 2 passaggi, 1 thread): adatto alla poca RAM del Pi Zero.
    return PasswordHasher(time_cost=2, memory_cost=19 * 1024, parallelism=1)


def check_new_password(password: str) -> None:
    if not MIN_PASSWORD_LENGTH <= len(password) <= MAX_PASSWORD_LENGTH:
        raise PasswordError(
            f"la password deve avere da {MIN_PASSWORD_LENGTH} a {MAX_PASSWORD_LENGTH} caratteri"
        )
    if password != password.strip():
        raise PasswordError("la password non può iniziare o finire con spazi")


class PasswordStore:
    def __init__(self, path: Path, hasher: PasswordHasher | None = None) -> None:
        self._path = path
        self._hasher = hasher or default_hasher()
        # Una verifica alla volta: ognuna occupa decine di MB.
        self._lock = threading.Lock()

    def is_set(self) -> bool:
        return self._path.is_file()

    def set(self, password: str) -> None:
        check_new_password(password)
        encoded = self._hasher.hash(password).encode("ascii")
        write_atomic(self._path, lambda handle: handle.write(encoded), SECRET_MODE)

    def verify(self, password: str) -> bool:
        if not 0 < len(password) <= MAX_PASSWORD_LENGTH:
            return False
        with self._lock:
            stored = self._read()
            if stored is None:
                return False
            try:
                self._hasher.verify(stored, password)
            except VerifyMismatchError:
                return False
            except (InvalidHashError, VerificationError):
                log.error("hash della password illeggibile: reimpostarla con set-password")
                return False
            if self._hasher.check_needs_rehash(stored):
                encoded = self._hasher.hash(password).encode("ascii")
                write_atomic(self._path, lambda handle: handle.write(encoded), SECRET_MODE)
            return True

    def _read(self) -> str | None:
        try:
            with self._path.open("rb") as handle:
                raw = handle.read(MAX_HASH_BYTES + 1)
        except FileNotFoundError:
            return None
        if len(raw) > MAX_HASH_BYTES:
            log.error("file della password troppo grande")
            return None
        try:
            return raw.decode("ascii").strip()
        except UnicodeDecodeError:
            log.error("hash della password illeggibile: reimpostarla con set-password")
            return None


class LoginThrottle:
    FREE_FAILURES = 5
    WINDOW = 15 * 60
    BASE_DELAY = 60
    MAX_DELAY = 15 * 60
    GLOBAL_LIMIT = 30
    GLOBAL_WINDOW = 60 * 60
    MAX_ADDRESSES = 1024

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._by_address: OrderedDict[str, deque[float]] = OrderedDict()
        self._all: deque[float] = deque()

    def retry_after(self, address: str) -> int:
        """Secondi da attendere prima di poter provare (0 = si può provare)."""
        now = self._clock()
        with self._lock:
            self._expire(now)
            wait = 0.0
            failures = self._by_address.get(address)
            if failures and len(failures) >= self.FREE_FAILURES:
                delay = min(self.BASE_DELAY * 2 ** (len(failures) - self.FREE_FAILURES), self.MAX_DELAY)
                wait = failures[-1] + delay - now
            if len(self._all) >= self.GLOBAL_LIMIT:
                wait = max(wait, self._all[0] + self.GLOBAL_WINDOW - now)
            return max(0, int(wait + 0.999))

    def failure(self, address: str) -> None:
        now = self._clock()
        with self._lock:
            self._expire(now)
            failures = self._by_address.pop(address, deque())
            failures.append(now)
            self._by_address[address] = failures
            while len(self._by_address) > self.MAX_ADDRESSES:
                self._by_address.popitem(last=False)
            self._all.append(now)

    def success(self, address: str) -> None:
        with self._lock:
            self._by_address.pop(address, None)

    def _expire(self, now: float) -> None:
        while self._all and self._all[0] <= now - self.GLOBAL_WINDOW:
            self._all.popleft()
        for address in list(self._by_address):
            failures = self._by_address[address]
            while failures and failures[0] <= now - self.WINDOW:
                failures.popleft()
            if not failures:
                del self._by_address[address]


@dataclass
class _Session:
    created: int
    touched: int


TOKEN_PATTERN = re.compile(r"[A-Za-z0-9_-]{43}")


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode("ascii")).hexdigest()


class SessionStore:
    LIFETIME = 30 * 24 * 3600
    # Il rinnovo si salva al massimo una volta l'ora: niente scritture sulla SD a ogni pagina.
    TOUCH_EVERY = 3600
    MAX_SESSIONS = 50
    MAX_FILE_BYTES = 64 * 1024

    def __init__(self, path: Path, clock: Callable[[], float] = time.time) -> None:
        self._path = path
        self._clock = clock
        self._lock = threading.Lock()
        self._stamp: tuple[int, int] | None = None
        self._sessions = self._load()

    def create(self) -> str:
        token = secrets.token_urlsafe(32)
        now = int(self._clock())
        with self._lock:
            self._reload_if_changed()
            self._drop_expired(now)
            while len(self._sessions) >= self.MAX_SESSIONS:
                oldest = min(self._sessions, key=lambda key: self._sessions[key].touched)
                del self._sessions[oldest]
            self._sessions[_digest(token)] = _Session(created=now, touched=now)
            self._save()
        return token

    def check(self, token: str | None) -> tuple[bool, bool]:
        """(valida, rinnovata): se rinnovata, il cookie va reinviato con la nuova scadenza."""
        if not token or not TOKEN_PATTERN.fullmatch(token):
            return False, False
        key = _digest(token)
        now = int(self._clock())
        with self._lock:
            self._reload_if_changed()
            session = self._sessions.get(key)
            if session is None:
                return False, False
            if now - session.touched >= self.LIFETIME:
                del self._sessions[key]
                self._save()
                return False, False
            if now - session.touched < self.TOUCH_EVERY:
                return True, False
            session.touched = now
            self._save()
            return True, True

    def revoke(self, token: str | None) -> None:
        if not token or not TOKEN_PATTERN.fullmatch(token):
            return
        with self._lock:
            self._reload_if_changed()
            if self._sessions.pop(_digest(token), None) is not None:
                self._save()

    def revoke_all(self) -> None:
        with self._lock:
            self._sessions.clear()
            self._save()

    def count(self) -> int:
        with self._lock:
            self._reload_if_changed()
            self._drop_expired(int(self._clock()))
            return len(self._sessions)

    def _drop_expired(self, now: int) -> None:
        for key in [key for key, value in self._sessions.items() if now - value.touched >= self.LIFETIME]:
            del self._sessions[key]

    def _save(self) -> None:
        data = {key: {"created": value.created, "touched": value.touched} for key, value in self._sessions.items()}
        write_json(self._path, data, SECRET_MODE)
        self._stamp = self._file_stamp()

    def _file_stamp(self) -> tuple[int, int] | None:
        try:
            info = self._path.stat()
        except FileNotFoundError:
            return None
        return info.st_mtime_ns, info.st_size

    def _reload_if_changed(self) -> None:
        # Anche `set-password` (un altro processo) chiude le sessioni: il servizio deve accorgersene.
        if self._file_stamp() != self._stamp:
            self._sessions = self._load()

    def _load(self) -> dict[str, _Session]:
        self._stamp = self._file_stamp()
        try:
            raw = read_json(self._path, self.MAX_FILE_BYTES)
            sessions = {}
            for key, value in raw.items():
                created, touched = value["created"], value["touched"]
                if not re.fullmatch(r"[0-9a-f]{64}", key) or type(created) is not int or type(touched) is not int:
                    raise ValueError("sessione non valida")
                sessions[key] = _Session(created=created, touched=touched)
            return dict(list(sessions.items())[: self.MAX_SESSIONS])
        except FileNotFoundError:
            return {}
        except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError) as error:
            # Si riparte senza sessioni: tutti rifanno l'accesso, nessuno entra senza password.
            log.warning("sessioni illeggibili (%s): azzerate", type(error).__name__)
            return {}


def load_or_create_secret(path: Path) -> bytes:
    """Chiave per firmare il cookie dei moduli (CSRF). Creata una volta, leggibile solo dal servizio."""
    try:
        with path.open("rb") as handle:
            raw = handle.read(256)
        key = bytes.fromhex(raw.decode("ascii").strip())
        if len(key) >= 32:
            return key
        log.warning("chiave dei moduli troppo corta: rigenerata")
    except FileNotFoundError:
        pass
    except (OSError, ValueError) as error:
        log.warning("chiave dei moduli illeggibile (%s): rigenerata", type(error).__name__)
    key = secrets.token_bytes(32)
    encoded = key.hex().encode("ascii")
    write_atomic(path, lambda handle: handle.write(encoded), SECRET_MODE)
    return key
