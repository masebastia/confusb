# SPDX-License-Identifier: GPL-3.0-or-later
"""Las tarjetas de la ventana principal sobre los puertos USB: «Puertos USB» (libres y ocupados, y de qué tipo) y
«Podrían ir mejor conectados». Lo que se calcula está en «puertos.py».

Cada casilla de un puerto del equipo lleva dos controles: «Puerto físico» (se marca sola al verlo en uso; el usuario puede
quitarla en uno que no sea para él, y entonces se esconde) y «Ubicación» (delante o detrás)."""
from __future__ import annotations

from typing import Callable

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk  # noqa: E402

from . import puertos as pt  # noqa: E402
from .componentes import icono, label, pila, tarjeta  # noqa: E402
from .i18n import _  # noqa: E402


UBICACIONES = ("", *pt.LUGARES_USUARIO)        # lo que se elige en el desplegable: sin indicar, delante, detrás
AlCambiar = Callable[..., None]                 # (clave, fisico=None, lugar=None)


def _ubicacion_de(p: pt.Puerto) -> str:
    """Dónde está, para el desplegable: la palabra «delante» o «detrás» entre las que lleva (la del usuario o la del firmware)."""
    for clave in pt.LUGARES_USUARIO:
        if pt.LUGARES[clave] in p.lugar:
            return clave
    return ""


def _controles(p: pt.Puerto, al_cambiar: AlCambiar) -> Gtk.Widget:
    """La casilla «Puerto físico» y el desplegable «Ubicación» de un puerto. Cada cambio se guarda al momento."""
    fila = Gtk.Box(spacing=10, margin_top=4)
    fisico = Gtk.CheckButton(label=_("Physical port"), active=p.fisico)
    fisico.connect("toggled", lambda w, k=p.clave: al_cambiar(k, fisico=w.get_active()))
    fila.append(fisico)
    fila.append(Gtk.Box(hexpand=True))
    donde = label(_("Location"), "dim", wrap=False)
    donde.set_sensitive(p.fisico)
    fila.append(donde)
    ubicacion = Gtk.DropDown.new_from_strings([_("Not set"), _("Front"), _("Rear")])
    ubicacion.set_selected(UBICACIONES.index(_ubicacion_de(p)))
    ubicacion.set_sensitive(p.fisico)                    # un puerto que no existe no está en ningún sitio
    ubicacion.connect("notify::selected", lambda d, *_a, k=p.clave: al_cambiar(k, lugar=UBICACIONES[d.get_selected()]))
    fila.append(ubicacion)
    return fila


def _casilla(p: pt.Puerto, titulos: dict[str, str], al_cambiar: AlCambiar | None = None) -> Gtk.Widget:
    """Un puerto: su tipo, si está libre o qué hay enchufado y dónde está (y, si se puede, si es físico y dónde)."""
    c = pila(2)
    c.add_css_class("puerto")
    if not p.usable and pt.es_editable(p):
        c.add_css_class("no-fisico")
    c.add_css_class("libre" if p.libre else "ocupado")
    c.add_css_class("usb3" if p.es_usb3 else "usb2")
    cab = Gtk.Box(spacing=8)
    cab.append(label(p.tipo, "puerto-tipo", wrap=False))
    velocidad = label(p.velocidad_texto, "dim", wrap=False, xalign=1.0)
    velocidad.set_hexpand(True)
    cab.append(velocidad)
    c.append(cab)
    if not p.ocupante:
        c.append(label(_("Free"), "puerto-libre" if p.libre else "dim", wrap=False))
    else:
        c.append(label(titulos.get(p.ocupante) or p.producto or p.ocupante, "mod-name"))
        if p.velocidad:
            c.append(label(_("Running at {speed}").format(speed=pt.nombre_velocidad(p.velocidad)), "dim"))
    c.append(label(p.nombre_completo, "dim"))
    if al_cambiar is not None and pt.es_editable(p):
        c.append(_controles(p, al_cambiar))
    return c


def _lista(ps: list[pt.Puerto], titulos: dict[str, str], al_cambiar: AlCambiar | None = None) -> Gtk.FlowBox:
    flujo = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, homogeneous=True, column_spacing=8, row_spacing=8,
                        min_children_per_line=2, max_children_per_line=8, valign=Gtk.Align.START)
    for p in ps:
        flujo.append(_casilla(p, titulos, al_cambiar))
    for hijo in _hijos(flujo):                 # que la casilla no se pueda enfocar ni elegir: es solo información
        hijo.set_focusable(False)
    return flujo


def _hijos(flujo: Gtk.FlowBox):
    h = flujo.get_first_child()
    while h is not None:
        yield h
        h = h.get_next_sibling()


def tarjeta_puertos(puertos: list[pt.Puerto], titulos: dict[str, str], al_cambiar: AlCambiar | None = None,
                    ocultos_a_la_vista: bool = False,
                    al_alternar: Callable[[], None] | None = None) -> Gtk.Widget:
    """«Puertos USB»: cuántos hay libres y, de cada uno, su tipo y lo que tiene enchufado. Los del equipo van juntos; los
    de cada hub externo, aparte. Solo se enseñan los que se pueden usar: ni los cableados por dentro (una cámara
    integrada…), ni los que no se han usado nunca, ni los que el usuario ha quitado como «Puerto físico», aunque algo
    les llegue por dentro. Un botón de la cabecera dice cuántos son y los enseña (atenuados, para poder marcarlos otra vez)."""
    usables = [p for p in puertos if p.usable]
    ocultos = [p for p in puertos if pt.es_editable(p) and not p.fisico]
    r = pt.resumir(puertos)
    c = tarjeta()
    cab = Gtk.Box(spacing=10)
    titulo = label(_("USB ports"), "section")
    titulo.set_hexpand(True)
    cab.append(titulo)
    cuenta = _("{free} free of {total}").format(free=r.libres, total=r.total)
    if r.total_usb3:
        cuenta += " · " + _("USB 3: {free} free of {total}").format(free=r.libres_usb3, total=r.total_usb3)
    cab.append(label(cuenta, "dim", wrap=False))
    if ocultos:                  # arriba, a la vista: la tarjeta se desplaza y abajo no se encontraría
        texto = (_("Hide the hidden and unused ports") if ocultos_a_la_vista
                 else _("Show the hidden and unused ports ({n})").format(n=len(ocultos)))
        b = Gtk.Button(label=texto, valign=Gtk.Align.CENTER)
        b.add_css_class("flat")
        b.connect("clicked", lambda *_a: al_alternar and al_alternar())
        cab.append(b)
    c.append(cab)

    propios = [p for p in usables if not p.externo]
    if propios:
        c.append(_lista(propios, titulos, al_cambiar))
    hubs: dict[str, list[pt.Puerto]] = {}
    for p in usables:
        if p.externo:
            hubs.setdefault(p.hub, []).append(p)
    for ps in hubs.values():
        c.append(label(_("On the hub «{name}»").format(name=ps[0].nombre_hub or ps[0].hub), "section"))
        c.append(_lista(ps, titulos))
    if ocultos and ocultos_a_la_vista:
        c.append(_lista(ocultos, titulos, al_cambiar))
    c.append(label(_("The type is the speed the port supports. The computer does not report whether the connector "
                     "is A or C."), "dim"))
    if any(pt.es_editable(p) for p in puertos):
        c.append(label(_("A port is shown once something has been plugged into it. Untick «Physical port» on the ones "
                         "you cannot use and they stay hidden, even if something inside the computer talks to them."),
                       "dim"))
    return c


def tarjeta_mejoras(mejoras: list[pt.Mejora]) -> Gtk.Widget:
    """«Podrían ir mejor conectados»: los dispositivos que funcionan por debajo de lo que podrían, y qué probar."""
    c = tarjeta(_("Could be better connected"),
                _("These devices may work faster or more reliably with another port or another cable."))
    for m in mejoras:
        fila = Gtk.Box(spacing=10)
        fila.append(icono("💡"))
        txt = pila(2)
        txt.set_hexpand(True)
        txt.append(label(m.titulo, "mod-name"))
        txt.append(label(m.texto))
        fila.append(txt)
        c.append(fila)
    return c
