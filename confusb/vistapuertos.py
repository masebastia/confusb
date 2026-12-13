# SPDX-License-Identifier: GPL-3.0-or-later
"""Lo que la ventana principal cuenta de los puertos USB: el bloque «Puerto» de la tarjeta de cada dispositivo (de qué tipo es
el puerto donde está enchufado, a qué velocidad funciona y dónde está), la tarjeta «Puertos USB libres» y «Podrían ir mejor
conectados». Lo que se calcula está en «puertos.py».

Un puerto ocupado se cuenta en la tarjeta de su dispositivo y no en dos sitios; la tarjeta de puertos solo lleva los libres,
y cuando uno se ocupa pasa a la tarjeta del dispositivo que se ha enchufado. Solo se enseñan los puertos que se han visto en
uso (un puerto es físico si ha tenido algo enchufado: se aprende solo, no hay nada que marcar). Cada puerto del equipo lleva
un desplegable «Ubicación» (delante o detrás)."""
from __future__ import annotations

from typing import Callable

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk  # noqa: E402

from . import puertos as pt  # noqa: E402
from .componentes import icono, label, pila, tarjeta  # noqa: E402
from .i18n import _  # noqa: E402


UBICACIONES = ("", *pt.LUGARES_USUARIO)        # lo que se elige en el desplegable: sin indicar, delante, detrás
AlCambiar = Callable[[str, str], None]          # (clave del puerto, ubicación: «», «front» o «back»)


def _ubicacion_de(p: pt.Puerto) -> str:
    """Dónde está, para el desplegable: la palabra «delante» o «detrás» entre las que lleva (la del usuario o la del firmware)."""
    for clave in pt.LUGARES_USUARIO:
        if pt.LUGARES[clave] in p.lugar:
            return clave
    return ""


def _controles(p: pt.Puerto, al_cambiar: AlCambiar) -> Gtk.Widget:
    """El desplegable «Ubicación» de un puerto. Cada cambio se guarda al momento."""
    fila = Gtk.Box(spacing=10, margin_top=4)
    fila.append(label(_("Location"), "dim", wrap=False))
    ubicacion = Gtk.DropDown.new_from_strings([_("Not set"), _("Front"), _("Rear")])
    ubicacion.set_selected(UBICACIONES.index(_ubicacion_de(p)))
    ubicacion.connect("notify::selected", lambda d, *_a, k=p.clave: al_cambiar(k, UBICACIONES[d.get_selected()]))
    fila.append(ubicacion)
    return fila


def _casilla(p: pt.Puerto, al_cambiar: AlCambiar | None = None) -> Gtk.Widget:
    """Un puerto: su tipo y la velocidad que admite, si está libre o a qué velocidad funciona lo que tiene enchufado,
    dónde está (y, si se puede, elegir dónde)."""
    c = pila(2)
    c.add_css_class("puerto")
    c.add_css_class("libre" if p.libre else "ocupado")
    c.add_css_class("usb3" if p.es_usb3 else "usb2")
    cab = Gtk.Box(spacing=8)
    cab.append(label(p.tipo, "puerto-tipo", wrap=False))
    velocidad = label(p.velocidad_texto, "dim", wrap=False, xalign=1.0)
    velocidad.set_hexpand(True)
    cab.append(velocidad)
    c.append(cab)
    if p.libre:
        c.append(label(_("Free"), "puerto-libre", wrap=False))
    elif p.velocidad:
        c.append(label(_("Running at {speed}").format(speed=pt.nombre_velocidad(p.velocidad)), "dim"))
    c.append(label(p.nombre_completo, "dim"))
    if al_cambiar is not None and pt.es_editable(p):
        c.append(_controles(p, al_cambiar))
    # el clic en la casilla (el desplegable y su lista) no es un clic en la tarjeta del dispositivo, que la abriría
    reclamar = Gtk.GestureClick()
    reclamar.connect("pressed", lambda g, *_a: g.set_state(Gtk.EventSequenceState.CLAIMED))
    c.add_controller(reclamar)
    return c


def bloque_puerto(p: pt.Puerto, al_cambiar: AlCambiar | None = None) -> Gtk.Widget:
    """Lo que se cuenta del puerto en la tarjeta del dispositivo enchufado en él: el tipo de puerto, la velocidad a la que
    funciona, dónde está y el desplegable de la ubicación."""
    b = pila(4)
    b.append(label(_("Plugged into"), "section"))
    b.append(_casilla(p, al_cambiar))
    return b


def _lista(ps: list[pt.Puerto], al_cambiar: AlCambiar | None = None) -> Gtk.FlowBox:
    flujo = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, homogeneous=True, column_spacing=8, row_spacing=8,
                        min_children_per_line=2, max_children_per_line=8, valign=Gtk.Align.START)
    for p in ps:
        flujo.append(_casilla(p, al_cambiar))
    for hijo in _hijos(flujo):                 # que la casilla no se pueda enfocar ni elegir: es solo información
        hijo.set_focusable(False)
    return flujo


def _hijos(flujo: Gtk.FlowBox):
    h = flujo.get_first_child()
    while h is not None:
        yield h
        h = h.get_next_sibling()


def tarjeta_puertos(puertos: list[pt.Puerto], al_cambiar: AlCambiar | None = None) -> Gtk.Widget:
    """«Puertos USB libres»: los que no tienen nada enchufado, con su tipo y dónde están. Los del equipo van juntos; los de
    cada hub externo, aparte. Los ocupados no salen: ya están en la tarjeta de su dispositivo. Solo se cuentan y se enseñan
    los que se pueden usar: ni los cableados por dentro (una cámara integrada…) ni los que no se han usado nunca (el equipo
    declara líneas USB que no llevan conector; se ve cuáles son usándolas). De estos últimos se dice cuántos hay, para que
    se sepa por qué faltan."""
    usables = [p for p in puertos if p.usable]
    libres = [p for p in usables if p.libre]
    sin_usar = sum(1 for p in puertos if pt.es_editable(p) and not p.fisico)
    r = pt.resumir(puertos)
    c = tarjeta()
    cab = Gtk.Box(spacing=10)
    titulo = label(_("Free USB ports"), "section")
    titulo.set_hexpand(True)
    cab.append(titulo)
    cuenta = _("{free} free of {total}").format(free=r.libres, total=r.total)
    if r.total_usb3:
        cuenta += " · " + _("USB 3: {free} free of {total}").format(free=r.libres_usb3, total=r.total_usb3)
    cab.append(label(cuenta, "dim", wrap=False))
    c.append(cab)

    if not libres:
        c.append(label(_("Every port is in use.")))
    propios = [p for p in libres if not p.externo]
    if propios:
        c.append(_lista(propios, al_cambiar))
    hubs: dict[str, list[pt.Puerto]] = {}
    for p in libres:
        if p.externo:
            hubs.setdefault(p.hub, []).append(p)
    for ps in hubs.values():
        c.append(label(_("On the hub «{name}»").format(name=ps[0].nombre_hub or ps[0].hub), "section"))
        c.append(_lista(ps))
    c.append(label(_("The type is the speed the port supports. The computer does not report whether the connector "
                     "is A or C."), "dim"))
    if any(pt.es_editable(p) for p in puertos):
        nota = _("A port is shown once something has been plugged into it.")
        if sin_usar:
            nota += " " + _("Ports not used yet: {n}").format(n=sin_usar)
        c.append(label(nota, "dim"))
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
