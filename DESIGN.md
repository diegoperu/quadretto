---
name: Quadretto
description: Interfaccia web di casa per una cornice e-ink a 7 colori, gestita come la porta del frigo.
colors:
  smalto: "#bfdcea"
  pagina: "#fbfaf7"
  superficie: "#ffffff"
  vuoto: "#e6ecef"
  ink: "#1e2a33"
  ink-2: "#4a5862"
  linea: "#d9e2e7"
  linea-forte: "#7c8d99"
  accento: "#2f5fd0"
  accento-smalto: "#2650b8"
  primario-bg: "#1e2a33"
  primario-ink: "#fbfaf7"
  ok: "#1f7a45"
  errore: "#b3321f"
  m-red: "#d9412b"
  m-blue: "#2f5fd0"
  m-yellow: "#f2c230"
  m-green: "#2e9e5b"
  m-orange: "#ee7b2a"
typography:
  brand:
    fontFamily: "Nunito, ui-rounded, Segoe UI, system-ui, sans-serif"
    fontSize: "1.375rem"
    fontWeight: 900
    letterSpacing: "-0.01em"
  display:
    fontFamily: "Nunito, ui-rounded, Segoe UI, system-ui, sans-serif"
    fontSize: "1.75rem"
    fontWeight: 900
    lineHeight: 1.15
    letterSpacing: "-0.01em"
  title:
    fontFamily: "Nunito, ui-rounded, Segoe UI, system-ui, sans-serif"
    fontSize: "1.25rem"
    fontWeight: 900
    lineHeight: 1.15
  section-label:
    fontFamily: "Nunito, ui-rounded, Segoe UI, system-ui, sans-serif"
    fontSize: "0.8125rem"
    fontWeight: 900
    letterSpacing: "0.06em"
  body:
    fontFamily: "Nunito, ui-rounded, Segoe UI, system-ui, sans-serif"
    fontSize: "1rem"
    fontWeight: 400
    lineHeight: 1.45
  body-strong:
    fontFamily: "Nunito, ui-rounded, Segoe UI, system-ui, sans-serif"
    fontSize: "1rem"
    fontWeight: 800
    lineHeight: 1.45
  button:
    fontFamily: "Nunito, ui-rounded, sans-serif"
    fontSize: "1.0625rem"
    fontWeight: 800
    lineHeight: 1
  note:
    fontFamily: "Nunito, ui-rounded, Segoe UI, system-ui, sans-serif"
    fontSize: "0.875rem"
    fontWeight: 400
    lineHeight: 1.45
  nav-label:
    fontFamily: "Nunito, ui-rounded, Segoe UI, system-ui, sans-serif"
    fontSize: "0.75rem"
    fontWeight: 800
rounded:
  pill: "999px"
  band: "28px"
  card: "20px"
  control: "16px"
  frame: "14px"
  field: "12px"
  strip: "10px"
  magnet: "9px"
  tag: "8px"
  box: "6px"
spacing:
  xs: "4px"
  sm: "8px"
  md: "12px"
  lg: "16px"
  xl: "24px"
  section: "28px"
components:
  button-primary:
    backgroundColor: "{colors.primario-bg}"
    textColor: "{colors.primario-ink}"
    typography: "{typography.button}"
    rounded: "{rounded.control}"
    padding: "0 20px"
    height: "48px"
  button-secondary:
    backgroundColor: "{colors.superficie}"
    textColor: "{colors.ink}"
    typography: "{typography.button}"
    rounded: "{rounded.control}"
    padding: "0 20px"
    height: "48px"
  button-danger:
    backgroundColor: "transparent"
    textColor: "{colors.errore}"
    typography: "{typography.button}"
    rounded: "{rounded.control}"
    padding: "0 20px"
    height: "48px"
  button-small:
    backgroundColor: "{colors.superficie}"
    textColor: "{colors.ink}"
    rounded: "{rounded.control}"
    padding: "0 12px"
    height: "44px"
  input:
    backgroundColor: "{colors.superficie}"
    textColor: "{colors.ink}"
    rounded: "{rounded.field}"
    padding: "8px 12px"
    height: "48px"
  band:
    backgroundColor: "{colors.smalto}"
    textColor: "{colors.ink}"
    rounded: "{rounded.band}"
    padding: "8px 16px 22px"
  pill-status:
    backgroundColor: "{colors.pagina}"
    textColor: "{colors.ink}"
    rounded: "{rounded.pill}"
    padding: "6px 12px"
  magnet:
    backgroundColor: "{colors.m-blue}"
    rounded: "{rounded.magnet}"
    size: "28px"
  card:
    backgroundColor: "{colors.superficie}"
    textColor: "{colors.ink}"
    rounded: "{rounded.card}"
    padding: "16px"
  nav-item-active:
    backgroundColor: "{colors.smalto}"
    textColor: "{colors.ink}"
    rounded: "{rounded.frame}"
---

# Design System: Quadretto

## Overview
**Creative North Star: "La porta del frigo"**

The quadretto is managed like the fridge door at home: a pale enamel band across the top, an off-white enamel page below, and every module on the panel shown as a small square magnet in its own panel ink. The interface is for a family on a phone, for a few minutes at a time, so it is soft, heavy-rounded and calm, never a router control panel and never the generic white home-automation app with a blue accent.

The real panel image leads: the Ora page opens with the actual `current.png` in a 5:3 frame inside the enamel band, then what is on, when it changes, and the one big action. Everything else is rows. The signature device is the 24-hour ribbon (nastro): the day drawn as magnet-coloured segments, the night pause hatched, a dark tick for now.

The system is self-contained and works without JavaScript; the stylesheet is the single source of tokens, with light, dark ("smalto nero") and auto themes switched by `data-tema` on `<html>`.

**Key Characteristics:**
- Pastel enamel band (smalto) on an off-white page, deep blue-grey ink.
- Magnets in the 7-colour panel inks identify modules; nothing else is coloured.
- Heavy rounded type (Nunito 800-900) and wide enamel corners.
- Flat: depth comes from tone and borders, not shadows.
- Same four sections everywhere: Ora, Foto, Playlist, Sistema.

## Colors
A cool pastel enamel surface with one dark ink and five saturated magnet inks borrowed from the e-ink panel.

### Primary
- **Smalto azzurro** (#bfdcea; dark #1e2326): the enamel band at the top of each page, the phone header, the desktop sidebar, the active phone tab capsule.
- **Inchiostro** (#1e2a33; dark #eaf1f5): all text and the primary button fill (`primario-bg`), with `primario-ink` (#fbfaf7; dark #121416) on it.

### Neutral
- **Bianco smalto** (#fbfaf7; dark #121416): page background, status pill, phone tab bar, active sidebar item.
- **Superficie** (#ffffff; dark #1a1d20): inputs, secondary buttons, cards (`scheda`).
- **Vuoto** (#e6ecef; dark #26292d): empty frames, thumbnails loading, the ribbon background and night fill.
- **Inchiostro 2** (#4a5862; dark #a9b8c2): secondary text, notes, section labels, idle tabs.
- **Linea** (#d9e2e7; dark #2e3337): row dividers, ribbon border, card border.
- **Linea forte** (#7c8d99; dark #6b7c88): control borders (inputs, secondary/small buttons, checkboxes), neutral magnet fallback, resting status dot.

### Functional
- **Accento** (#2f5fd0; dark #8fb0ff): links, focus ring, checked checkboxes/radios, range and progress accent. On the smalto band links use **Accento smalto** (#2650b8) to stay above 4.5:1.
- **Ok** (#1f7a45; dark #4cc783) and **Errore** (#b3321f; dark #ff8a73): notices, the status dot, destructive buttons and the "Elimina" link.

### Magnets (panel inks)
- **Rosso** #d9412b (dark #ff6b52), **Blu** #2f5fd0 (dark #6e93f5), **Giallo** #f2c230 (same in dark), **Verde** #2e9e5b (dark #4cc783), **Arancio** #ee7b2a (dark #ff9a4d).

### Named Rules
**The Magnet Rule.** A magnet colour means "this family of modules"; the pictogram inside it means "this module". Families are fixed server-side in `MAGNET_FAMILIES` (`web/status.py`): blue Foto (photos), yellow Cielo (weather, sun_moon), red Ricorrenze e conti (countdown, recurrences), orange Calendario e data (today, calendar), green Parole (board, quotes); a module without a family gets a colour from its id. The ribbon legend lists families, not modules. Pictograms (`web/pictograms.py`) are authored 24px stroke drawings at one weight, stroked in `--mi` (white on red/blue/green and ink on yellow/orange in light; dark ink on every magnet in dark), hidden in the 14px legend squares. Never pick a magnet colour by hand in a template and never use magnet inks for chrome, buttons or decoration. The build has exactly two deliberate exceptions, which stay the only ones: the small red magnet square after the "Quadretto" wordmark (the brand's own magnet) and the m-yellow "working" dot in the status pill.

**The Two Themes Rule.** Every token has a light and a dark value; a new colour is added to `:root`, `[data-tema="scuro"]` and the `prefers-color-scheme: dark` block for `[data-tema="auto"]` together, or not at all.

## Typography
**Font:** Nunito variable (weights 200-1000), self-hosted at `/nunito.ttf` from the project's own font folder (OFL), fallback `ui-rounded, "Segoe UI", system-ui, sans-serif`. Monospace only for fingerprints: `ui-monospace, "Cascadia Mono", Consolas, monospace` at 0.875rem.

### Hierarchy
- **Brand** (900, 1.375rem, -0.01em): "Quadretto" in the header, followed by a small red magnet square.
- **Display** (900, 1.75rem, 1.15, -0.01em): the page title in the enamel band.
- **Title** (900, 1.25rem): the "now showing" title next to the large magnet on Ora.
- **Section label** (900, 0.8125rem, 0.06em, uppercase, ink-2): the `h2` of each section ("Oggi", "Dopo"). It is the section's real heading, never a label stacked above another heading.
- **Body** (400, 1rem, 1.45); **Body strong** (800) for row names, form labels, definition values.
- **Button** (800, 1.0625rem, line-height 1).
- **Note** (0.875rem, ink-2): help text under fields, notes under actions.
- **Nav label** (800, 0.75rem on phone; 1.0625rem in the sidebar).

**The Tabular Time Rule.** Times, durations shown as values and slider outputs use `font-variant-numeric: tabular-nums`.

## Layout
Single column, phone first. `main` is centred at 720px max on phone/tablet and 1080px from 900px. Page anatomy: enamel band (`.smalto`, padding 8px 16px 22px, bottom corners 28px) then `.contenuto` (grid, 28px between sections, 16px side padding); inside a section, 12px between children; forms are grids with 18px between groups and 6px label-to-control.

Breakpoints: 560px (definition lists become two columns, 14rem label column) and 900px (desktop).

**The Same Four Doors Rule.** Navigation is always the same four entries, Ora, Foto, Playlist, Sistema, each a stroked SVG icon plus label. Phone: a fixed bottom tab bar (body reserves `84px + safe-area` at the bottom), active tab marked by a smalto capsule. From 900px: a fixed left sidebar 232px wide in smalto, active item on a pagina pill. No function is hidden or moved behind a menu on either layout. The login page (`body.solo`) has no navigation and a 480px column on desktop.

On desktop the Ora page sets the band and the "Oggi/Dopo" column side by side (1.25fr / 1fr, 32px gap); form pages cap their content at 520px (`.modulo-largo`).

## Elevation & Depth
Flat. Layers are separated by tone (smalto over pagina, superficie over pagina) and 1-2px borders. Only two shadows exist:
- **Magnet lip** (`inset 0 -3px 0 rgba(0,0,0,0.18)`): the enamel edge on a magnet square; removed on the small legend swatches.
- **Frame ring** (`0 0 0 3px var(--pagina)`): the white rim around the 5:3 preview frame on the band.

## Shapes
Wide enamel corners, scaled to the object: band 28px, card 20px, buttons and file picker 16px (`--raggio`), preview frame and sidebar items 14px, inputs, notices and thumbnails 12px, ribbon 10px, magnets 9px, state tags 8px, checkboxes and focus ring 6px, status pill 999px. Control borders are 2px; dividers are 1px.

**The 5:3 Frame Rule.** Every picture of the panel (current preview, photo grid thumbnails, upload preview) is shown at 5:3 with `object-fit: cover` and a rounded corner, so what you see matches the 800x480 panel.

## Components
- **Buttons** (soft, chunky, 48px tall): primary is the ink fill; secondary is superficie with a 2px linea-forte border; danger is transparent with an errore border and text; small (`.piccolo`, 44px, min 52px wide) for reorder "Su/Giù". Hover `filter: brightness(1.08)`, active `scale(0.98)` over 120ms, disabled at 50% opacity. In an action row the primary grows (`flex: 1 1 180px`); one primary per form.
- **Inputs**: 48px, 12px radius, 2px linea-forte border, superficie fill, Nunito 600. Checkboxes and radios are drawn (24px, accento when checked, pagina check mark) so they stay visible in dark. Sliders always have an `<output>` value beside the label. File input's button matches the secondary button.
- **Magnet** (`.mag`, signature): a 28px square (36px large, 14px in legends), 9px radius, magnet fill with its enamel lip and the module pictogram; it leads every row that represents a module. Playlist rows always keep the 5:3 thumbnail slot: the preview, or an empty vuoto frame with the pictogram in linea-forte.
- **Ribbon** (`.nastro`, signature): a 34px SVG strip of the day, magnet-coloured segments, night pause hatched over vuoto, a 3px ink tick for now, hours 0/6/12/18/24 below and a legend of magnets.
- **Rows** (`.elenco`): flex rows, 12px vertical padding, 1px linea divider between rows; magnet, name (800) and small duration, optional trailing time or small buttons.
- **Status pill**: pagina pill in the header with a 9px dot: ok (on), m-yellow (working), linea-forte (night pause), errore (problem).
- **Notices** (`.avviso`): 12px radius, 2px border in the tone, fill at 12% tone over superficie, 700 weight; `role="alert"` for errors, `status` otherwise.
- **Card** (`.scheda`): superficie, 1px linea border, 20px radius, 16px padding; used for the certificate fingerprint.
- **Navigation**: see The Same Four Doors Rule. Focus everywhere is a 3px accento outline, 2px offset.

## Do's and Don'ts
### Do:
- **Do** take every value from the custom properties in `quadretto.css`; add new ones to all three theme blocks.
- **Do** colour modules only with the server-assigned `m-<colour>` class (alphabetical position of the plugin id, cycling red, blue, yellow, green, orange).
- **Do** keep every page working with plain HTML forms and full page loads; `quadretto.js` only enhances (live slider values, upload progress, refresh wait).
- **Do** write all UI copy in Italian.
- **Do** keep touch targets at least 44px (controls 48px) and show the panel's real timings (about 50 s per refresh) instead of hiding them.
- **Do** serve every asset from the device itself: stylesheet, script, Nunito and icons as inline SVG in the templates.

### Don't:
- **Don't** load anything from a CDN or another origin (fonts, scripts, styles, images).
- **Don't** use `style=""` attributes, `<style>` blocks or inline `<script>`; the CSP is `'self'` only.
- **Don't** use magnet inks for buttons, links or decoration beyond the wordmark magnet and the "working" dot, or give a module its colour by hand.
- **Don't** hide a function on phone or desktop, or add a fifth navigation entry without placing it in both the tab bar and the sidebar.
- **Don't** add drop shadows or elevation; separate with tone and borders.
- **Don't** show a panel image at any ratio other than 5:3.
