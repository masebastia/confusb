# SPDX-License-Identifier: GPL-3.0-or-later
"""Fondo de las ventanas, como el de Contabilizando: azul azabache con degradado radial y el logotipo de
la marca como marca de agua. Detrás, motivos de hardware: pistas de circuito impreso, chips y conectores
USB. Se genera como SVG (una paleta clara y otra oscura) y se muestra a pantalla completa."""
from __future__ import annotations

import os

import gi

gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, GLib  # noqa: E402

from .fondosvg import H, W, svg  # noqa: E402,F401
from .paleta import CLARO, OSCURO, RES  # noqa: E402

_cache: dict[bool, Gdk.Texture | None] = {}


def textura_svg(nombre: str, px: int, oscuro: bool) -> Gdk.Texture | None:
    """Un SVG de marca (logo.svg, icono.svg) con el color de marca y de texto del tema activo."""
    p = OSCURO if oscuro else CLARO
    with open(os.path.join(RES, nombre), encoding="utf-8") as f:
        svg_ = f.read().replace("#3fb950", p["brand"]).replace("#e6edf3", p["text"])
    svg_ = svg_.replace('width="400" height="400"', f'width="{px}" height="{px}"', 1)
    try:
        return Gdk.Texture.new_from_bytes(GLib.Bytes.new(svg_.encode()))
    except GLib.Error:
        return None


def textura(oscuro: bool) -> Gdk.Texture | None:
    if oscuro not in _cache:
        try:
            _cache[oscuro] = Gdk.Texture.new_from_bytes(GLib.Bytes.new(svg(oscuro).encode()))
        except GLib.Error:
            _cache[oscuro] = None   # sin cargador de SVG: la ventana se queda con el color liso
    return _cache[oscuro]
