# SPDX-License-Identifier: GPL-3.0-or-later
"""El diálogo «Describir los puertos» de «Configuración»: la lista de todos los puertos que lee confusb, y de cada
uno si es un puerto físico (un conector de verdad que el usuario puede usar) y dónde está (delante o detrás).

El equipo no sabe qué líneas USB llevan conector en la placa (el controlador declara todas y el firmware las marca
todas como enchufables, y algunas son solo para uso interno), así que lo dice el usuario. Lo que se desmarca como
«Puerto físico» no se enseña en la ventana principal, ni se cuenta como libre, ni sale en los consejos, aunque algo
le llegue por dentro: no es para que el usuario interactúe con él. Aquí sí salen todos, para poder volver a marcarlos.
Mientras el diálogo está abierto se lee lo que hay enchufado en cada puerto, para identificarlos probando (enchufas
algo y ves qué fila se ocupa), y el botón «Identificar un puerto» lo hace solo: espera a que se enchufe o se
desenchufe algo y marca la fila del puerto donde ha pasado."""
from __future__ import annotations

from typing import Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Pango", "1.0")
from gi.repository import GLib, Gtk, Pango  # noqa: E402

from . import puertos as pt  # noqa: E402
from .ajustes import AJUSTES  # noqa: E402
from .componentes import CristalDialogo, boton, label, pila  # noqa: E402
from .i18n import _  # noqa: E402

PERIODO_MS = 400        # cada cuánto se mira qué hay enchufado en cada puerto (leerlos cuesta unos 4 ms)
LUGARES = ("", *pt.LUGARES_USUARIO)         # lo que se elige en el desplegable: sin indicar, delante, detrás


def nombre(p: pt.Puerto) -> str:
    """«USB 3.1 · Bus 1, port 4»: cómo se llama un puerto en la lista."""
    return f"{p.tipo} · {p.bus_y_numero}"


class PuertosDialogo(CristalDialogo):
    """Una fila por puerto: su nombre y lo que tiene enchufado, la casilla «Puerto físico» y la ubicación. Cada cambio
    se guarda al momento (y la ventana de atrás lo refleja). `leer` es lo que lee los puertos (se cambia en las
    pruebas) y `al_terminar` lo que se hace al cerrar (volver a «Configuración»)."""

    def __init__(self, anfitrion, al_cerrar, al_terminar: Callable[[], None] | None = None,
                 leer: Callable[[], list[pt.Puerto]] = pt.leer_puertos):
        super().__init__(anfitrion, "🔌  " + _("USB ports"), al_cerrar, derecha=True)
        self.cuerpo.set_size_request(380, -1)
        self.al_terminar = al_terminar or al_cerrar
        self.leer = leer
        self._ignorar = False
        self._temporizador = 0
        self.filas: dict[str, dict] = {}              # clave del puerto → sus controles
        self.buscando = False                         # ¿esperando a que se enchufe o desenchufe algo?
        self._antes: dict[str, tuple[str, str]] = {}  # qué había en cada puerto al empezar a buscar
        self.encontrado = ""                          # la clave del puerto que se acaba de identificar
        c = self.cuerpo
        c.append(label(_("The computer lists every USB line its chips have, even those with no connector on the board "
                         "or that are only used inside the computer. Untick «Physical port» for the ones you cannot "
                         "plug anything into: they will not be shown. Plug a device in to see which port it is."),
                       "dim"))
        self.identificar = boton(_("Identify a port"))
        self.identificar.set_halign(Gtk.Align.START)
        self.identificar.connect("clicked", lambda *_a: self._alternar_busqueda())
        c.append(self.identificar)
        self.estado = label("", "mod-pie")             # qué hacer mientras espera, o qué puerto ha encontrado
        self.estado.set_visible(False)
        c.append(self.estado)
        for p in pt.editables(self._leer()):
            self.filas[p.clave] = self._fila(p, c)
        self._pintar()
        self.anadir_botones([(_("Reset"), self._restablecer), (_("Close"), self._salir)])
        self._temporizador = GLib.timeout_add(PERIODO_MS, self._sondear)

    # ----------------------------------------------------------------- lectura
    def _leer(self) -> list[pt.Puerto]:
        try:
            return self.leer()
        except Exception:                     # los puertos son un añadido: si algo falla, se sigue sin ellos
            return []

    def _fila(self, p: pt.Puerto, destino: Gtk.Box) -> dict:
        caja = pila(2)
        caja.add_css_class("fila-puerto")
        cab = Gtk.Box(spacing=8)
        titulo = label(nombre(p), "mod-name", wrap=False)
        cab.append(titulo)
        lo_que_hay = label("", "dim", wrap=False, xalign=1.0)
        lo_que_hay.set_hexpand(True)
        lo_que_hay.set_ellipsize(Pango.EllipsizeMode.END)       # un nombre largo no ensancha el diálogo
        cab.append(lo_que_hay)
        caja.append(cab)
        controles = Gtk.Box(spacing=12)
        fisico = Gtk.CheckButton(label=_("Physical port"))
        fisico.connect("toggled", lambda w, k=p.clave: not self._ignorar and self._cambiar(k, fisico=w.get_active()))
        controles.append(fisico)
        controles.append(Gtk.Box(hexpand=True))
        controles.append(label(_("Location"), "dim", wrap=False))
        ubicacion = Gtk.DropDown.new_from_strings([_("Not set"), _("Front"), _("Rear")])
        ubicacion.connect("notify::selected", lambda d, *_a, k=p.clave: not self._ignorar and
                          self._cambiar(k, lugar=LUGARES[d.get_selected()]))
        controles.append(ubicacion)
        caja.append(controles)
        destino.append(caja)
        return {"puerto": p, "hay": lo_que_hay, "fisico": fisico, "ubicacion": ubicacion, "caja": caja}

    def _pintar(self):
        """Pone los controles como están los ajustes."""
        datos = AJUSTES.puertos_usuario
        self._ignorar = True
        for clave, f in self.filas.items():
            d = datos.get(clave, {})
            f["fisico"].set_active(d.get("fisico", True))
            lugar = d.get("lugar", "")
            f["ubicacion"].set_selected(LUGARES.index(lugar) if lugar in LUGARES else 0)
            f["ubicacion"].set_sensitive(f["fisico"].get_active())       # un puerto que no existe no está en ningún sitio
            self._poner_lo_que_hay(f, f["puerto"])
        self._ignorar = False

    @staticmethod
    def _poner_lo_que_hay(f: dict, p: pt.Puerto):
        f["hay"].set_label(p.producto or p.ocupante or _("Free"))

    def _cambiar(self, clave: str, fisico: bool | None = None, lugar: str | None = None):
        AJUSTES.cambiar(puertos_usuario=pt.anotar(dict(AJUSTES.puertos_usuario), clave, fisico, lugar))
        if fisico is not None:
            self.filas[clave]["ubicacion"].set_sensitive(fisico)

    def _restablecer(self):
        AJUSTES.cambiar(puertos_usuario={})
        self._pintar()

    # ---------------------------------------------------------------- en vivo
    def _sondear(self) -> bool:
        if self.get_root() is None:            # el diálogo ya no está en la ventana: se acabó
            self._temporizador = 0
            return False
        puertos = self._leer()
        for p in puertos:
            f = self.filas.get(p.clave)
            if f is not None:
                f["puerto"] = p
                self._poner_lo_que_hay(f, p)
        if self.buscando:
            self._buscar_cambio(puertos)
        return True

    # ------------------------------------------------------------ identificar
    @staticmethod
    def _huella(p: pt.Puerto) -> tuple[str, str]:
        return (p.ocupante, p.producto)

    def _alternar_busqueda(self):
        """«Identificar un puerto»: espera a que se enchufe o se desenchufe algo y marca la fila de ese puerto."""
        if self.buscando:
            self._terminar_busqueda()
            return
        self._quitar_marca()
        self._antes = {p.clave: self._huella(p) for p in pt.editables(self._leer())}
        self.buscando = True
        self.identificar.set_label(_("Cancel"))
        self.estado.set_label(_("Plug a device into the port you want to identify, or unplug one: its row will be "
                                "highlighted."))
        self.estado.set_visible(True)

    def _terminar_busqueda(self):
        self.buscando = False
        self._antes = {}
        self.identificar.set_label(_("Identify a port"))
        self.estado.set_visible(False)

    def _buscar_cambio(self, puertos: list[pt.Puerto]):
        """Si a un puerto de los que había al empezar le ha cambiado lo que tiene enchufado, es ese."""
        for p in puertos:
            if p.clave in self._antes and self._huella(p) != self._antes[p.clave]:
                self._terminar_busqueda()
                self._marcar(p)
                return

    def _marcar(self, p: pt.Puerto):
        f = self.filas[p.clave]
        self.encontrado = p.clave
        f["caja"].add_css_class("encontrada")
        self.estado.set_label(_("That port is {name}.").format(name=nombre(p)))
        self.estado.set_visible(True)
        GLib.idle_add(self._mostrar, f["caja"])

    def _quitar_marca(self):
        if self.encontrado in self.filas:
            self.filas[self.encontrado]["caja"].remove_css_class("encontrada")
        self.encontrado = ""
        self.estado.set_visible(False)

    def _mostrar(self, caja: Gtk.Widget) -> bool:
        """Desplaza la lista hasta que la fila marcada se vea entera."""
        ok, caja_en_cuerpo = caja.compute_bounds(self.cuerpo)
        if ok:
            arriba = caja_en_cuerpo.get_y()
            self.desplazable.get_vadjustment().clamp_page(arriba, arriba + caja_en_cuerpo.get_height())
        return GLib.SOURCE_REMOVE

    def _salir(self):
        if self._temporizador:
            GLib.source_remove(self._temporizador)
            self._temporizador = 0
        self.al_terminar()
