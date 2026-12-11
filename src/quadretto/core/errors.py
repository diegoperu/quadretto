"""Eccezioni del progetto. I messaggi sono mostrabili all'utente: non includere mai dati sensibili."""


class QuadrettoError(Exception):
    """Errore previsto, con un messaggio sicuro da mostrare."""


class SettingsError(QuadrettoError):
    """Impostazioni o manifest non validi."""


class PluginError(QuadrettoError):
    """Plugin assente o che non rispetta il contratto."""


class NothingToShow(QuadrettoError):
    """Il plugin non ha contenuto in questo momento: si passa al successivo senza segnalare un guasto."""


class AlreadyRunning(QuadrettoError):
    """Un altro aggiornamento del pannello è in corso."""
