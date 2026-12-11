# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

Le persone di una casa che ha un quadretto: una cornice e-ink da 7,3" a 7 colori appesa o appoggiata in casa.
Un solo account con password (condivisa in famiglia). Chi amministra il sistema è tecnico; gli altri membri della
famiglia non lo sono e usano l'interfaccia per caricare foto, cambiare cosa si vede e "aggiornare ora".
Situazione tipica: dal divano o in piedi davanti al quadretto, con lo smartphone, per pochi minuti. Meno spesso dal PC.

## Product Purpose

Gestire cosa mostra il quadretto: caricare e togliere foto, decidere la rotazione dei moduli (foto, conto alla
rovescia, in futuro meteo e altri) con durata e ordine, impostare la pausa notturna, chiedere un aggiornamento
immediato, vedere cosa c'è ora sul pannello e quando cambierà. Le informazioni di sistema stanno in una pagina
separata. Successo: qualunque persona di casa carica una foto e la vede sul quadretto senza chiedere aiuto.

## Positioning

Funziona tutto dentro casa, sul dispositivo: nessun cloud, nessun account esterno, le foto non lasciano la rete
locale. L'interfaccia rispetta i tempi del pannello (un aggiornamento completo dura circa 50 secondi, minimo 3 minuti
tra due aggiornamenti, rotazione minima 15 minuti) invece di nasconderli.

## Operating Context

- Servita dal Raspberry Pi Zero 2 W della cornice, solo in LAN, HTTPS con certificato autofirmato.
- Usata soprattutto da smartphone, anche da PC: nessuna funzione nascosta in nessuno dei due casi.
- Il pannello mostra 7 colori con retinatura: l'anteprima nell'interfaccia è l'immagine reale inviata al pannello
  (`current.png`), non la foto originale.

## Capabilities and Constraints

- Foto: JPEG, PNG, WebP fino a 25 MB; si conserva solo un JPEG 800x480 già adattato (verticali e quadrate intere con
  bordi sfocati, orizzontali ritagliate al centro). Nessun originale conservato. Ordine casuale o sequenziale.
- Playlist: fino a 32 elementi, ognuno con plugin, attivo/disattivo, durata 15 min - 24 h; ordine sequenziale o
  casuale; pausa notturna (predefinita 23:00-07:00).
- Moduli generati dallo schema dei manifest dei plugin (testo, data, ora, scelta, numero, sì/no): aggiungere un plugin
  non richiede di toccare l'interfaccia.
- "Aggiorna ora": mai prima di 180 s dall'ultimo aggiornamento; il pannello impiega circa 50 s.
- Regolazioni del pannello: saturazione, contrasto, luminosità, nitidezza, cornice capovolta.
- Sicurezza: nessuna risorsa da CDN, Content Security Policy stretta, nessuno script inline, server leggero
  (Flask + waitress) con poca RAM a disposizione (circa 250 MB liberi in tutto).
- Lingua: solo italiano.

## Brand Commitments

Nome: Quadretto. Font del pannello: Nunito (incluso nel progetto).

## Evidence on Hand

Foto di prova personali in `foto-prova/`: mai nel repository né in materiali pubblicati. Per i mockup usare
immagini sintetiche dichiarate come tali.

## Product Principles

1. Prima di tutto si vede cosa c'è ora sul quadretto e cosa succederà.
2. Ogni funzione è raggiungibile da telefono e da PC; niente nascosto dietro menu solo per risparmiare spazio.
3. Le parole sono quelle di casa, non quelle del sistema: i dettagli tecnici stanno nella pagina di sistema.
4. I tempi lenti del pannello si mostrano con onestà (in coda, in aggiornamento, prossimo cambio).

## Accessibility & Inclusion

Utenti non tecnici e di età diverse: testo leggibile, aree di tocco ampie, contrasto WCAG AA in entrambi i temi
(chiaro e scuro).
