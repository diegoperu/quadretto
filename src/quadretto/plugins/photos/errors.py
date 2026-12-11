"""Errori delle foto. I messaggi sono mostrabili all'utente: niente percorsi né dettagli interni."""

from quadretto.core.errors import QuadrettoError


class PhotoRejected(QuadrettoError):
    """Il file non può essere accettato."""


class PhotoNotFound(QuadrettoError):
    """La foto richiesta non esiste."""
