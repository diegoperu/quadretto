# Quadretto

Cornice e-ink autonoma per Raspberry Pi Zero 2 W e Pimoroni Inky Impression 7,3" (7 colori, 800x480): mostra foto e
altre schermate tramite plugin, con un aggiornamento del pannello solo quando serve e un uso minimo della memoria.

- `src/quadretto/core`: impostazioni, playlist, registro dei plugin, preparazione delle immagini per il pannello.
- `src/quadretto/plugins`: un plugin per cartella (`photos`, `countdown`), ciascuno con il suo `manifest.json`.
- `deploy/`: installazione su Raspberry Pi OS Lite 64 bit (servizio systemd isolato, firewall, aggiornamenti
  automatici). L'utente amministratore personale si configura in `deploy/local/` (esclusa da git).
- `tests/`: `python -m unittest discover -s tests -t .`

## Licenza

[PolyForm Noncommercial 1.0.0](LICENSE.md): uso, modifica e distribuzione liberi per scopi non commerciali. Per
qualunque uso commerciale serve un accordo scritto con l'autore: contattarlo tramite GitHub
([diegoperu](https://github.com/diegoperu)).

Il font Nunito incluso in `src/quadretto/fonts/` ha una licenza propria (SIL Open Font License,
`Nunito-OFL.txt`).
