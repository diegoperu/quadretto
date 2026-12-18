# Quadretto

[![Python 3.13](https://img.shields.io/badge/Python-3.13-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![HTML5 + Jinja](https://img.shields.io/badge/HTML5-Jinja-E34F26?logo=html5&logoColor=white)](https://jinja.palletsprojects.com/)
[![CSS3](https://img.shields.io/badge/CSS3-1572B6?logo=css&logoColor=white)](https://developer.mozilla.org/docs/Web/CSS)
[![JavaScript](https://img.shields.io/badge/JavaScript-F7DF1E?logo=javascript&logoColor=black)](https://developer.mozilla.org/docs/Web/JavaScript)
[![Bash](https://img.shields.io/badge/Bash-4EAA25?logo=gnubash&logoColor=white)](https://www.gnu.org/software/bash/)

**[Italiano](#italiano) · [English](#english)**

<p align="center">
  <img src="docs/screenshots/pannelli.png" alt="Le schermate del pannello: foto, meteo, luna e sole, conto alla rovescia, lavagna, data di oggi, ricorrenze, frase del giorno, calendario" width="900">
</p>

---

## Italiano

Quadretto è una cornice e-ink autonoma per **Raspberry Pi Zero 2 W** con lo schermo **Pimoroni Inky Impression 7,3"**
(7 colori, 800x480). Mostra a turno foto di famiglia, meteo, promemoria e altre schermate, e si comanda dal telefono con
un'interfaccia web pensata per chi non è del mestiere.

Tutti i dati nelle immagini di questa pagina sono di prova: foto generate al computer, nomi ed eventi inventati.

### Cosa mostra

| Modulo | Cosa fa |
|---|---|
| Foto | Le foto caricate dal telefono, in ordine o a caso. Le verticali restano intere con i bordi sfocati. |
| Meteo | Oggi e i tre giorni seguenti, da [Open-Meteo](https://open-meteo.com/). Se la rete manca mostra gli ultimi dati, segnati in rosso. |
| Luna e sole | Alba, tramonto, durata del giorno e fase della luna, calcolati sul quadretto senza rete. |
| Conto alla rovescia | I giorni mancanti a una data. Finita la data si toglie da solo. |
| Lavagna | Un messaggio scritto dalla web, con una scadenza facoltativa. |
| Data di oggi | Quattro grafiche a scelta: foglio di calendario, giorno gigante, mese intero, data per esteso. |
| Ricorrenze | Natale, Capodanno, compleanni e altre date annuali, qualche giorno prima. |
| Frase del giorno | Una frase al giorno da un elenco scritto dalla famiglia. |
| Calendario | L'agenda dei prossimi giorni da Google Calendar, iCloud o Outlook (indirizzo segreto ICS). |

Non c'è un orologio: questo pannello si ridisegna solo per intero e impiega circa 30-40 secondi.

### L'interfaccia web

<p align="center">
  <img src="docs/screenshots/web-index-chiaro.png" alt="Pagina Ora" width="220">
  <img src="docs/screenshots/web-playlist-chiaro.png" alt="Pagina Playlist" width="220">
  <img src="docs/screenshots/web-foto-nuova-chiaro.png" alt="Foto appena caricata con il pulsante Mostrala adesso" width="220">
  <img src="docs/screenshots/web-index-scuro.png" alt="Pagina Ora con il tema scuro" width="220">
</p>

- **Ora**: cosa c'è sul pannello, quando cambia, il programma della giornata (nastro delle 24 ore) e un pulsante che
  dice cosa farà («Passa a: Meteo»).
- **Foto**: caricamento dal telefono; una foto appena caricata si può mostrare subito.
- **Playlist**: i moduli in rotazione con la loro anteprima, durata, ordine, pausa notturna ed elemento da mostrare al
  risveglio. Le impostazioni di ogni modulo sono generate dal suo schema.
- **Sistema**: stato del Pi, regolazioni dei colori del pannello, impronta del certificato, password, tema chiaro o scuro.

Ogni modulo è una «calamita» colorata come sulla porta del frigo: il colore indica la famiglia, il disegno il modulo.

### Ispirazione: InkyPi, e perché ce ne siamo staccati

Il progetto nasce dall'uso di [InkyPi](https://github.com/fatihak/InkyPi) di fatihak, un ottimo progetto open source
per cornici e-ink che ci ha fatto conoscere questo hardware e ha ispirato l'idea di una playlist di plugin. Quadretto
non ne riusa il codice: è una riscrittura, nata da limiti che abbiamo incontrato **sul nostro hardware**:

1. **Memoria.** Il Pi Zero 2 W ha circa 416 MB di RAM utilizzabile. InkyPi disegna molti plugin come pagine HTML
   fotografate da Chromium headless. Sul nostro quadretto quelle fotografie fallivano (crash di Chromium, codice 139)
   e diversi plugin non funzionavano più. La causa più probabile è la poca memoria per un browser completo.
   Quadretto disegna tutto con Pillow, senza browser.
2. **Niente processi sempre accesi per disegnare.** Il renderer di Quadretto parte da un timer systemd, aggiorna il
   pannello ed esce: tra un aggiornamento e l'altro non occupa memoria. Resta accesa solo la piccola interfaccia web
   (circa 40 MB).
3. **Privilegi minimi.** Sul nostro sistema InkyPi girava come root. Qui ogni servizio ha un utente dedicato senza
   privilegi e le protezioni di systemd. Solo il renderer può usare lo schermo, e il renderer può uscire solo verso
   Internet, non verso la rete di casa.
4. **Rispetto del pannello.** Il programma segue le indicazioni del produttore: mai meno di 180 secondi tra due
   aggiornamenti, almeno uno ogni 24 ore, nessun ridisegno se l'immagine non cambia, pausa notturna.
5. **Una web per la famiglia.** In italiano, pensata per il telefono, con anteprime di ogni schermata prima che vada
   sul pannello.

Sono scelte legate al nostro uso e al nostro hardware, non un giudizio su InkyPi: su un Pi con più memoria resta
un'ottima scelta, con molti più plugin.

### Come è fatto

- **Nucleo** (`src/quadretto/core`): impostazioni JSON validate da schemi, playlist e calendario dei cambi, registro
  dei plugin, preparazione dell'immagine (palette a 7 colori; retinatura solo per le foto), rete solo HTTPS verificato.
- **Plugin** (`src/quadretto/plugins/<nome>`): una cartella con `manifest.json` (nome, schema delle impostazioni) e
  `plugin.py`. Aggiungere un modulo non richiede di toccare il nucleo né la web. I plugin si caricano solo dalla
  cartella installata.
- **Web** (`src/quadretto/web`): Flask dietro waitress e nginx (HTTPS con certificato generato sul Pi), accesso con
  password (argon2id, limite ai tentativi), CSRF su ogni modifica, CSP stretta senza script inline né risorse esterne.
- **Installazione** (`deploy/`): script idempotente per Raspberry Pi OS Lite 64 bit con servizi systemd isolati,
  firewall nftables solo LAN e aggiornamenti automatici.

### Installazione

Su una microSD con Raspberry Pi OS Lite 64 bit (Trixie), con SSH attivo:

1. Facoltativo: in `deploy/local/` metti `admin_user` (nome dell'utente amministratore) e `admin.pub` (la sua chiave
   pubblica SSH).
2. Copia sul Pi le cartelle `src/` e `deploy/` e il file `requirements.lock`, poi esegui `sudo bash deploy/install.sh`.
3. Da una **nuova** sessione SSH, entro 3 minuti: `sudo bash deploy/install.sh confirm-firewall`. Se non confermi, il
   firewall torna com'era: così un errore non ti chiude fuori.
4. Imposta la password della web:
   `sudo -u quadretto-web env PYTHONPATH=/opt/quadretto/src /opt/quadretto/venv/bin/python -m quadretto.web --web-dir /var/lib/quadretto-web set-password`
5. Apri `https://<nome-del-pi>.local` e accetta il certificato. Confronta l'impronta con quella mostrata nella pagina Sistema.

### Sviluppo sul PC

Le dipendenze sono bloccate con gli hash in `requirements.lock`. Sul PC al posto del pannello c'è un display finto che
salva PNG.

```
uv venv --python 3.13 .venv
uv pip install --require-hashes -r requirements.lock
.venv/Scripts/python -m unittest discover -s tests -t .        # su Linux: .venv/bin/python
PYTHONPATH=src python -m quadretto --data-dir var preview countdown --out var/conto.png
PYTHONPATH=src python -m quadretto.web --data-dir var --web-dir var/web set-password
PYTHONPATH=src python -m quadretto.web --data-dir var --web-dir var/web serve --dev   # http://127.0.0.1:8081
```

---

## English

Quadretto (Italian for "little picture") is a self-contained e-ink frame for a **Raspberry Pi Zero 2 W** with a
**Pimoroni Inky Impression 7.3"** screen (7 colours, 800x480). It rotates family photos, weather, reminders and other
screens, and is managed from a phone through a web interface built for non-technical people. The interface is in
Italian.

All data in the images on this page is test data: computer-generated photos, made-up names and events.

### What it shows

| Module | What it does |
|---|---|
| Photos | Photos uploaded from a phone, in order or shuffled. Portrait photos are shown whole with blurred borders. |
| Weather | Today plus the next three days, from [Open-Meteo](https://open-meteo.com/). Without a network it shows the last data, marked in red. |
| Sun and moon | Sunrise, sunset, day length and moon phase, computed on the device with no network. |
| Countdown | Days left until a date. It removes itself once the date has passed. |
| Board | A message written from the web interface, with an optional expiry date. |
| Today | Four layouts to choose from: calendar page, giant day, whole month, date in words. |
| Anniversaries | Christmas, New Year, birthdays and other yearly dates, shown a few days ahead. |
| Quote of the day | One quote a day from a list written by the family. |
| Calendar | The agenda of the coming days from Google Calendar, iCloud or Outlook (secret ICS address). |

There is no clock: this panel can only redraw the whole screen, and a redraw takes about 30-40 seconds.

### The web interface

See the screenshots above.
- **Ora** (now): what is on the panel, when it changes, the day's schedule as a 24-hour ribbon, and a button that says
  what it will do ("Passa a: Meteo", switch to weather).
- **Foto** (photos): upload from the phone; a photo that was just uploaded can be shown right away.
- **Playlist**: the modules in rotation with their previews, duration, order, night pause and the item to show on
  waking. Each module's settings form is generated from its schema.
- **Sistema** (system): device status, panel colour tuning, certificate fingerprint, password, light or dark theme.

Each module is a coloured "magnet", as on a fridge door: the colour shows the family, the pictogram shows the module.

### Inspiration: InkyPi, and why we moved away from it

This project started from using [InkyPi](https://github.com/fatihak/InkyPi) by fatihak, an excellent open-source
project for e-ink frames. It introduced us to this hardware and inspired the idea of a playlist of plugins.
Quadretto does not reuse its code: it is a rewrite, prompted by limits we ran into **on our own hardware**:

1. **Memory.** The Pi Zero 2 W has about 416 MB of usable RAM. InkyPi draws many plugins as HTML pages captured by
   headless Chromium. On our frame those captures failed (Chromium crashes, exit code 139) and several plugins stopped
   working. The most likely cause is too little memory for a full browser. Quadretto draws everything with Pillow and
   uses no browser.
2. **No always-on drawing process.** Quadretto's renderer is started by a systemd timer, updates the panel and exits,
   so it uses no memory between updates. Only the small web interface stays running (about 40 MB).
3. **Least privilege.** On our system InkyPi ran as root. Here every service has its own unprivileged user and systemd
   sandboxing. Only the renderer can access the screen, and the renderer can reach only the Internet, not the home
   network.
4. **Panel care.** The scheduler follows the manufacturer's guidance: never less than 180 seconds between refreshes,
   at least one refresh every 24 hours, no redraw when the image is unchanged, and a night pause.
5. **A web interface for the family.** In Italian, designed for phones, with a preview of every screen before it
   reaches the panel.

These choices fit our use and our hardware; they are not a verdict on InkyPi. On a Pi with more memory it remains a
great choice, with many more plugins.

### How it is built

- **Core** (`src/quadretto/core`): JSON settings validated against schemas, playlist and change schedule, plugin
  registry, image preparation (7-colour palette; dithering only for photos), and networking over verified HTTPS only.
- **Plugins** (`src/quadretto/plugins/<name>`): a folder with `manifest.json` (name, settings schema) and `plugin.py`.
  Adding a module does not touch the core or the web interface. Plugins load only from the installed folder.
- **Web** (`src/quadretto/web`): Flask behind waitress and nginx (HTTPS with a certificate generated on the Pi),
  password login (argon2id, attempt limits), CSRF on every change, and a strict CSP with no inline scripts or external
  resources.
- **Deployment** (`deploy/`): an idempotent script for Raspberry Pi OS Lite 64-bit with sandboxed systemd services, a
  LAN-only nftables firewall and automatic updates.

### Installation

On a microSD card with Raspberry Pi OS Lite 64-bit (Trixie) and SSH enabled:

1. Optional: put `admin_user` (the admin user's name) and `admin.pub` (that user's SSH public key) in `deploy/local/`.
2. Copy the `src/` and `deploy/` folders and the `requirements.lock` file to the Pi, then run
   `sudo bash deploy/install.sh`.
3. From a **new** SSH session, within 3 minutes, run `sudo bash deploy/install.sh confirm-firewall`. If you don't
   confirm, the firewall reverts, so a mistake cannot lock you out.
4. Set the web password:
   `sudo -u quadretto-web env PYTHONPATH=/opt/quadretto/src /opt/quadretto/venv/bin/python -m quadretto.web --web-dir /var/lib/quadretto-web set-password`
5. Open `https://<pi-name>.local` and accept the certificate. Compare its fingerprint with the one shown on the Sistema page.

### Development on a PC

Dependencies are pinned with hashes in `requirements.lock`. On a PC a fake display that saves PNG files stands in for
the panel. The commands are the same as in the Italian section above.

---

## Licenza · License

[PolyForm Noncommercial 1.0.0](LICENSE.md): uso, modifica e distribuzione liberi per scopi non commerciali; per
qualunque uso commerciale serve un accordo scritto con l'autore ([diegoperu](https://github.com/diegoperu)).
Free to use, modify and share for non-commercial purposes; any commercial use requires a written agreement with the
author.

Il font Nunito in `src/quadretto/fonts/` ha una licenza propria (SIL Open Font License, `Nunito-OFL.txt`).
The bundled Nunito font has its own licence (SIL Open Font License, `Nunito-OFL.txt`).
