# SPDX-License-Identifier: GPL-3.0-or-later
"""El árbol de un hub en las ventanas: lo que hay enchufado en él (con sus ramas) y lo que ofrece por dentro (Ethernet,
salidas de vídeo…). Lo que se calcula está en «jerarquia.py» y «funciones.py»."""
from __future__ import annotations

from typing import Callable

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk, Pango  # noqa: E402

from . import jerarquia  # noqa: E402
from .componentes import estado, label, pila  # noqa: E402
from .i18n import N_, _  # noqa: E402
from .usbinfo import DeviceInfo  # noqa: E402


INTEGRADO = N_("Built into the hub")       # el texto del distintivo (estado() lo traduce al mostrarlo)


def _fila(nodo: jerarquia.Nodo, emoji: Callable[[DeviceInfo], str], al_pulsar: Callable[[str], None],
          con_funciones: bool) -> Gtk.Widget:
    """Un dispositivo del árbol: su icono, su nombre y, debajo, lo que ofrece. Se pulsa para abrir su detalle."""
    info = nodo.info
    fila = Gtk.Box(spacing=8)
    fila.add_css_class("arbol-fila")
    icono = Gtk.Label(label=emoji(info), valign=Gtk.Align.START)
    icono.add_css_class("arbol-icono")
    fila.append(icono)
    texto = pila(1)
    texto.set_hexpand(True)
    arriba = Gtk.Box(spacing=8)
    arriba.append(label(info.title, "arbol-nombre"))
    if nodo.integrado:
        arriba.append(estado(INTEGRADO))
    texto.append(arriba)
    texto.append(label(f"{info.vendor or _('Unknown manufacturer')} · {info.usb_id}", "dim"))
    if con_funciones or not nodo.integrado:
        for f in info.funciones:
            texto.append(label(f"{f.titulo} · {f.resumen}", "dim"))
    fila.append(texto)

    clic = Gtk.GestureClick()
    # la tarjeta que contiene el árbol también es pulsable (abre el hub): el clic en una fila es solo de la fila
    clic.connect("pressed", lambda g, *_a: g.set_state(Gtk.EventSequenceState.CLAIMED))
    clic.connect("released", lambda *_a, ruta=info.syspath: al_pulsar(ruta))
    fila.add_controller(clic)
    fila.set_cursor_from_name("pointer")
    return fila


def _hijos(nodo: jerarquia.Nodo, emoji, al_pulsar, con_funciones: bool, sangrar: bool) -> Gtk.Widget:
    caja = pila(2)
    caja.add_css_class("arbol-hijos" if sangrar else "arbol")
    for h in nodo.hijos:
        caja.append(_fila(h, emoji, al_pulsar, con_funciones))
        if h.hijos:
            caja.append(_hijos(h, emoji, al_pulsar, con_funciones, True))
    return caja


def arbol(nodo: jerarquia.Nodo, emoji: Callable[[DeviceInfo], str], al_pulsar: Callable[[str], None],
          con_funciones: bool = True) -> Gtk.Widget:
    """Todo lo que cuelga del nodo, como un árbol: lo que hay enchufado en un hub, con sangría y una línea guía a su
    izquierda. ``con_funciones=False`` omite lo que ofrece lo que va dentro del hub (se cuenta aparte)."""
    return _hijos(nodo, emoji, al_pulsar, con_funciones, False)


def cuenta(nodo: jerarquia.Nodo, puertos_hub: int) -> str:
    """«2 of 4 ports in use»: los puertos del hub que tienen algo enchufado (los de lo que cuelga de otros hubs, no)."""
    return _("{used} of {total} ports in use").format(used=len(nodo.hijos), total=puertos_hub)


def _dato(clave: str, valor: str) -> Gtk.Widget:
    """Una fila «etiqueta … valor». El valor no se parte en varias líneas (si no cabe, se recorta con «…»): así la caja
    mide lo mismo a cualquier ancho."""
    fila = Gtk.Box(spacing=12)
    fila.append(label(clave, "datos-etiqueta", wrap=False))
    v = label(valor, "datos-valor", selectable=True, xalign=1.0, wrap=False)
    v.set_ellipsize(Pango.EllipsizeMode.END)
    v.set_hexpand(True)
    v.set_halign(Gtk.Align.END)
    fila.append(v)
    return fila


def funciones(lista: list, nota: str = "") -> Gtk.Widget:
    """Lo que ofrece un hub por dentro, una caja por cosa: su nombre, su estado y sus datos."""
    caja = pila(8)
    for f in lista:
        c = pila(4)
        c.add_css_class("caja")
        arriba = Gtk.Box(spacing=8)
        titulo = label(f.titulo, "mod-name")
        titulo.set_hexpand(True)
        arriba.append(titulo)
        if f.estado:
            arriba.append(estado(f.estado))
        c.append(arriba)
        c.append(label(f.resumen, "dim"))
        for clave, valor in f.filas:
            c.append(_dato(clave, valor))
        caja.append(c)
    if nota:
        caja.append(label(nota, "dim"))
    return caja
