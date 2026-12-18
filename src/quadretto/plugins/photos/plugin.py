"""Mostra una foto alla volta."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

from PIL import Image

from quadretto.core.errors import NothingToShow, PluginError
from quadretto.core.plugin import Plugin, RenderContext

from .errors import PhotoNotFound
from .library import PhotoLibrary
from .rotation import upcoming

log = logging.getLogger(__name__)


class PhotosPlugin(Plugin):
    def render(self, context: RenderContext, settings: Mapping[str, Any]) -> Image.Image:
        library = PhotoLibrary(context.data_dir)
        ids = library.ids()
        if not ids:
            raise NothingToShow("nessuna foto caricata")
        if context.requested in ids:
            # «Mostrala adesso» dalla web: questa foto, senza toccare la memoria (la rotazione riprende da dov'era).
            try:
                return library.load_frame(context.requested)
            except (PhotoNotFound, OSError, ValueError, SyntaxError) as error:
                log.warning("foto richiesta non leggibile (%s): si prosegue con la rotazione", type(error).__name__)
        for photo_id, memory in upcoming(ids, settings["order"], context.state, context.rng):
            try:
                frame = library.load_frame(photo_id)
            except (PhotoNotFound, OSError, ValueError, SyntaxError) as error:
                # Eliminata nel frattempo o file guasto: si passa alla successiva.
                log.warning("foto %s non leggibile (%s)", photo_id, type(error).__name__)
                continue
            context.state.clear()
            context.state.update(memory)
            return frame
        raise PluginError("nessuna foto leggibile")


def create_plugin() -> Plugin:
    return PhotosPlugin()
