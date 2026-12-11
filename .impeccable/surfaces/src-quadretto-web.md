---
version: 1
slug: "src-quadretto-web"
primary_target: "src/quadretto/web"
related_targets: []
---

## Scope
Interfaccia web del quadretto (step 4): Ora, Foto, Playlist (con impostazioni dei moduli, durata, ordine, pausa notturna, regolazioni del pannello), Sistema (pagina separata), Accesso. Temi chiaro e scuro. Mode: Operate.

## Audience and job
Famiglia, da smartphone (anche PC): vedere cosa c'è ora, caricare foto, cambiare la rotazione, aggiornare ora. Nessuna funzione nascosta su nessun dispositivo.

## Constraints
Nessuna risorsa da CDN, CSP stretta, nessuno script inline, JS minimo e progressivo (tutto funziona con moduli HTML), Nunito servito localmente, poca RAM sul Pi.

## Direction contract
- THESIS: Il quadretto si gestisce come la porta del frigo di casa: ogni modulo è una calamita nel suo inchiostro del pannello. Rifiuta l'app domotica bianca con accento blu e il pannello da router.
- OWN-WORLD: Smalto azzurro pastello (#BFDCEA) come fascia superiore, bianco smalto (#FBFAF7) come fondo, inchiostro #1E2A33; calamite nei colori del pannello (blu foto, rosso conto alla rovescia, giallo, verde, arancio) solo come identità dei moduli; angoli smaltati ampi, Nunito pesante. Tema scuro: smalto nero con le stesse calamite.
- STORY: Chi apre vede subito l'immagine reale sul pannello, quando cambierà e cosa viene dopo; preme "Aggiorna ora" o carica una foto; nelle altre schede cambia la rotazione senza mai cercare una funzione.
- FIRST VIEWPORT: Telefono: fascia smalto con nome e stato, anteprima 5:3, calamita + titolo + "dalle/cambia alle", "Aggiorna ora" a tutta larghezza con "+" carica foto, nota sui 50 s; sotto il nastro delle 24 ore e la lista "Dopo"; barra in basso Ora, Foto, Playlist, Sistema. PC: colonna sinistra con le stesse voci, anteprima e "Dopo" affiancati. Mossa distintiva: il nastro delle 24 ore colorato per calamita, con pausa notturna a righe e segno dell'ora attuale. Rialzi: scala fissa di gerarchia (ora grande, dopo medio, resto righe); l'anteprima domina e nulla è scritto due volte; ogni immagine nella stessa cornice 5:3; ogni cursore con valore numerico accanto.
- FORM: direzione assegnata, candidato 7 di 7 (Porta del frigo), seed:f0a301981216e0be.
- FINISH: "unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance"

## Open decisions
Struttura delle pagine Foto, Playlist e Sistema; testo dello stato "Acceso" (temperatura CPU o altro) da definire con i dati reali.
