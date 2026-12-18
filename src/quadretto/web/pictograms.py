"""Pittogrammi delle calamite: dicono il modulo dentro il colore della famiglia (D54).

Disegni a tratto su una griglia 24x24, stesso spessore per tutti (lo dà il CSS). Sono costanti del programma, mai
testo dell'utente: possono andare nella pagina così come sono. Un modulo senza pittogramma mostra solo il colore.
"""

from __future__ import annotations

from markupsafe import Markup

PICTOGRAMS: dict[str, str] = {
    # foto: cornice con monti e sole
    "photos": "M4 5h16v14H4z M4 16l5-5 4 4 2-2 5 5 M15.5 8.5h.01",
    # meteo: nuvola
    "weather": "M7.5 18.5h9a4 4 0 0 0 .4-8 5.5 5.5 0 0 0-10.6 1.6 3.2 3.2 0 0 0 1.2 6.4z",
    # luna e sole: falce di luna
    "sun_moon": "M19 14.5A7.5 7.5 0 1 1 9.5 5a6 6 0 0 0 9.5 9.5z",
    # conto alla rovescia: clessidra
    "countdown": "M7 4h10 M7 20h10 M8 4c0 6 8 6 8 16 M16 4c0 6-8 6-8 16",
    # ricorrenze: pacco regalo
    "recurrences": "M5 11h14v9H5z M4 8h16v3H4z M12 8v12 M12 8c-1.5-4-5.5-4-4.5-1 M12 8c1.5-4 5.5-4 4.5-1",
    # data di oggi: foglio di calendario con il giorno segnato
    "today": "M5 6h14v14H5z M5 10h14 M9 4v4 M15 4v4 M12 15h.01",
    # calendario: agenda a righe
    "calendar": "M5 6h14v14H5z M5 10h14 M9 4v4 M15 4v4 M8 14h8 M8 17h5",
    # lavagna: cavalletto con due righe
    "board": "M4 5h16v10H4z M9 15l-2 5 M15 15l2 5 M8 9h6 M8 12h3",
    # frase del giorno: virgolette
    "quotes": "M10 7c-3 1-4 3-4 6v3h4v-4H6.5 M18 7c-3 1-4 3-4 6v3h4v-4h-3.5",
}


def pictogram(plugin_id: str) -> Markup:
    path = PICTOGRAMS.get(plugin_id)
    if path is None:
        return Markup("")
    return Markup('<svg class="pitto" viewBox="0 0 24 24" aria-hidden="true"><path d="{}"/></svg>').format(path)
