"""Prova `deploy/create_user.sh` con comandi di sistema finti: nessun utente viene creato davvero.

Richiede bash e ssh-keygen (Linux o Git per Windows); altrimenti i test vengono saltati.
"""

import base64
import os
import shutil
import struct
import subprocess
import unittest
from pathlib import Path

from .support import TempDirTestCase

SCRIPT = Path(__file__).resolve().parent.parent / "deploy" / "create_user.sh"

# Su Windows `bash` nel PATH può essere quello di WSL: si cerca quello di Git.
_GIT_BASH = Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "Git" / "bin" / "bash.exe"
BASH = str(_GIT_BASH) if os.name == "nt" and _GIT_BASH.is_file() else (None if os.name == "nt" else shutil.which("bash"))

STUBS = {
    # `id -u` senza nome: chi esegue; con nome: l'utente esiste solo se è stato "creato".
    "id": 'if [ $# -eq 1 ]; then echo "${FAKE_UID:-0}"; elif [ -f "$STATE/user" ]; then cat "$STATE/user"; else exit 1; fi',
    "sshd": 'echo "pubkeyacceptedalgorithms ${FAKE_ACCEPTED:-ssh-ed25519,sk-ssh-ed25519@openssh.com,rsa-sha2-512}"',
    "useradd": 'echo "useradd $*" >> "$STATE/calls"; echo 1001 > "$STATE/user"; mkdir -p "$STATE/home"',
    "usermod": 'echo "usermod $*" >> "$STATE/calls"',
    "getent": 'echo "$2:x:1001:1001::$STATE/home:/bin/bash"',
    "runuser": 'echo "runuser $2" >> "$STATE/calls"; shift 3; exec "$@"',
    "passwd": 'echo "$2 L 2026-12-11 0 99999 7 -1"',
}


def _public_key(kind: str, *parts: bytes) -> str:
    """Una riga di chiave pubblica ben formata (senza chiave privata: serve solo alla validazione)."""
    blob = b"".join(struct.pack(">I", len(part)) + part for part in (kind.encode(), *parts))
    return f"{kind} {base64.b64encode(blob).decode()} commento di prova"


def ed25519_public_key(seed: int) -> str:
    return _public_key("ssh-ed25519", bytes([seed]) * 32)


def rsa_public_key(bits: int) -> str:
    def integer(value: int) -> bytes:
        return value.to_bytes(value.bit_length() // 8 + 1, "big")

    return _public_key("ssh-rsa", integer(65537), integer((1 << (bits - 1)) | 1))


@unittest.skipUnless(BASH, "serve bash")
class CreateUserScriptTest(TempDirTestCase):
    def setUp(self):
        super().setUp()
        self.stubs = self.tmp / "bin"
        self.state = self.tmp / "state"
        self.stubs.mkdir()
        self.state.mkdir()
        for name, body in STUBS.items():
            stub = self.stubs / name
            stub.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8", newline="\n")
            stub.chmod(0o755)

    def run_script(self, name="alice", key=None, **env):
        keyfile = self.tmp / "key.pub"
        keyfile.write_text((ed25519_public_key(1) if key is None else key) + "\n", encoding="utf-8")
        # cygpath esiste solo in Git Bash; su Linux i percorsi restano come sono.
        launcher = (
            'u() { command -v cygpath >/dev/null && cygpath -u "$1" || printf %s "$1"; }; '
            'export STATE="$(u "$1")"; PATH="$(u "$2"):$PATH"; bash "$(u "$3")" "$4" "$(u "$5")"'
        )
        return subprocess.run(
            [BASH, "-c", launcher, "test", str(self.state), str(self.stubs), str(SCRIPT), name, str(keyfile)],
            capture_output=True, text=True, encoding="utf-8", timeout=60, env={**os.environ, **env},
        )

    def calls(self):
        log = self.state / "calls"
        return log.read_text(encoding="utf-8").splitlines() if log.exists() else []

    def authorized(self):
        return (self.state / "home" / ".ssh" / "authorized_keys").read_text(encoding="utf-8").splitlines()

    def test_creates_the_user_and_installs_the_key_once(self):
        for _ in range(2):
            result = self.run_script()
            self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(sum(call.startswith("useradd") for call in self.calls()), 1)
        self.assertIn("usermod --append --groups sudo alice", self.calls())
        self.assertIn("runuser alice", self.calls())
        expected = ed25519_public_key(1).split()[1]
        self.assertEqual(self.authorized(), [f"ssh-ed25519 {expected} alice"])
        self.assertIn("sudo passwd alice", result.stdout)

    def test_accepts_a_long_rsa_key(self):
        result = self.run_script(key=rsa_public_key(8192))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.authorized(), [f"ssh-rsa {rsa_public_key(8192).split()[1]} alice"])

    def test_refuses_without_changing_anything(self):
        good = ed25519_public_key(1)
        cases = {
            "nome con spazi": {"name": "a b"},
            "nome con comando": {"name": "x;reboot"},
            "root": {"name": "root"},
            "non root": {"FAKE_UID": "1000"},
            "file vuoto": {"key": ""},
            "due chiavi": {"key": good + "\n" + ed25519_public_key(2)},
            "opzioni davanti": {"key": 'command="id" ' + good},
            "dsa": {"key": "ssh-dss AAAAB3NzaC1kc3M= x"},
            "rsa troncata": {"key": "ssh-rsa AAAAB3NzaC1yc2E= x"},
            "rsa corta": {"key": rsa_public_key(2048)},
            "rsa con server solo SHA-1": {"key": rsa_public_key(8192), "FAKE_ACCEPTED": "ssh-rsa,ssh-ed25519"},
            "chiave troncata": {"key": "ssh-ed25519 AAAAC3Nz x"},
            "caratteri estranei": {"key": "ssh-ed25519 $(reboot) x"},
            "tipo non accettato dal server": {"key": good.replace("ssh-ed25519 ", "ssh-mldsa44-ed25519 ")},
        }
        for label, arguments in cases.items():
            with self.subTest(label):
                result = self.run_script(**arguments)
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertIn("errore:", result.stderr)
                self.assertEqual(self.calls(), [])

    def test_refuses_a_system_account(self):
        (self.state / "user").write_text("33\n", encoding="utf-8")
        result = self.run_script(name="www-data")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.calls(), [])


if __name__ == "__main__":
    unittest.main()
