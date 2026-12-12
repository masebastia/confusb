# SPDX-License-Identifier: GPL-3.0-or-later
"""El panel de la parte baja de la ventana principal: la tarjeta de la lengüeta elegida («Actividad de los
dispositivos» o «Puertos USB») y, debajo, la fila de lengüetas, como las hojas de una hoja de cálculo.

Las lengüetas no se mueven nunca: están siempre en el borde de abajo, una junto a otra, y lo que sube o baja es la
tarjeta. Pulsar la lengüeta de otra tarjeta cambia a ella; pulsar la que está abierta recoge la tarjeta y solo quedan
las lengüetas. Lo elegido se recuerda (ajuste «panel_abajo»). La tarjeta que no se ve no se dibuja, y la de actividad,
entonces, deja de muestrear."""
from __future__ import annotations

from typing import Callable

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk  # noqa: E402

from .ajustes import AJUSTES  # noqa: E402
from .componentes import pila  # noqa: E402
from .grafica import ALTO_MAX, TarjetaActividad  # noqa: E402
from .i18n import N_, _  # noqa: E402
from .usbinfo import DeviceInfo  # noqa: E402

MARGEN = 20
SOMBRA = 18          # sitio que se deja por encima y a los lados de la tarjeta para que no se corte su sombra

# (clave del ajuste, título de la lengüeta, texto de «recoger», texto de «mostrar»): se traducen al mostrarlos
PAGINAS = [
    ("actividad", N_("Device activity"), N_("Hide the device activity"), N_("Show the device activity")),
    ("puertos", N_("USB ports"), N_("Hide the USB ports"), N_("Show the USB ports")),
]


class PanelInferior(Gtk.Box):
    def __init__(self, emoji_de: Callable[[DeviceInfo], str]):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.actividad = TarjetaActividad(emoji_de)
        self.caja_puertos = pila(0)              # la tarjeta «Puertos USB» (la rehace la ventana al leer los puertos)
        self.hay_puertos = False

        # La sombra de una tarjeta se pinta fuera de ella, y el revelador y el desplazamiento recortan lo que se sale
        # de su sitio: por eso las tarjetas llevan su margen por dentro (como las de la zona de arriba) y no por fuera.
        self.pila = Gtk.Stack(vhomogeneous=False, hhomogeneous=False)
        for margen in ("start", "end"):
            getattr(self.actividad, f"set_margin_{margen}")(MARGEN)
            getattr(self.caja_puertos, f"set_margin_{margen}")(MARGEN)
        self.actividad.set_margin_top(SOMBRA)
        self.caja_puertos.set_margin_top(SOMBRA)
        self.caja_puertos.set_margin_bottom(4)
        desplazable = Gtk.ScrolledWindow(child=self.caja_puertos, hscrollbar_policy=Gtk.PolicyType.NEVER,
                                         propagate_natural_height=True, max_content_height=ALTO_MAX + 40 + SOMBRA)
        self.pila.add_named(self.actividad, "actividad")
        self.pila.add_named(desplazable, "puertos")
        # debajo de la tarjeta queda un hueco tan alto como las lengüetas: ahí cae la sombra y las lengüetas, que van
        # encima (Overlay), la tapan, sin que la tarjeta pierda su sombra por abajo
        self.espacio = Gtk.Box()
        contenido = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        contenido.append(self.pila)
        contenido.append(self.espacio)
        self.revelador = Gtk.Revealer(transition_type=Gtk.RevealerTransitionType.SLIDE_UP, transition_duration=220,
                                      child=contenido)

        # las lengüetas, una junto a otra (sin hueco entre ellas), pegadas a la tarjeta por debajo
        self.lenguetas = Gtk.Box(halign=Gtk.Align.START, valign=Gtk.Align.END, margin_start=MARGEN, margin_bottom=8)
        self.igualar = Gtk.SizeGroup(mode=Gtk.SizeGroupMode.VERTICAL)
        self.igualar.add_widget(self.lenguetas)
        self.igualar.add_widget(self.espacio)
        self.botones: dict[str, Gtk.Button] = {}
        for clave, *_resto in PAGINAS:
            b = Gtk.Button(has_frame=False)
            b.add_css_class("lengueta")
            b.set_cursor_from_name("pointer")
            b.connect("clicked", lambda _b, k=clave: self._pulsar(k))
            self.botones[clave] = b
            self.lenguetas.append(b)
        encima = Gtk.Overlay(child=self.revelador)
        encima.add_overlay(self.lenguetas)
        encima.set_measure_overlay(self.lenguetas, True)       # sin tarjeta, el panel mide lo que las lengüetas
        self.append(encima)
        self.set_visible(False)
        self.refrescar()

    # ------------------------------------------------------------ lo que usa la ventana
    @property
    def hay(self) -> bool:
        """¿Hay algo que mostrar en el panel? (alguna lengüeta visible)"""
        return any(self._disponible(k) for k, *_r in PAGINAS)

    def poner(self, infos: list[DeviceInfo]):
        """Los dispositivos conectados, para la tarjeta de actividad."""
        self.actividad.poner(infos)
        self.refrescar()

    def poner_puertos(self, tarjeta: Gtk.Widget | None):
        """La tarjeta de los puertos (o None si no hay ninguno que enseñar)."""
        while (hijo := self.caja_puertos.get_first_child()) is not None:
            self.caja_puertos.remove(hijo)
        self.hay_puertos = tarjeta is not None
        if tarjeta is not None:
            self.caja_puertos.append(tarjeta)
        self.refrescar()

    def refrescar(self):
        """Cambió un ajuste, los dispositivos o los puertos: se ponen al día las lengüetas y qué se ve."""
        self.actividad.refrescar()
        visibles = [k for k, *_r in PAGINAS if self._disponible(k)]
        elegida = self.elegida
        for clave, titulo, ocultar, mostrar in PAGINAS:
            b = self.botones[clave]
            b.set_visible(clave in visibles)
            abierta = clave == elegida
            b.set_label(_(titulo))
            b.set_tooltip_text(_(ocultar) if abierta else _(mostrar))
            (b.add_css_class if abierta else b.remove_css_class)("activa")
        if elegida is not None:
            self.pila.set_visible_child_name(elegida)
        self.revelador.set_reveal_child(elegida is not None)
        self.set_visible(bool(visibles))

    # --------------------------------------------------------------------- interno
    def _disponible(self, clave: str) -> bool:
        if clave == "actividad":
            return bool(AJUSTES.actividad) and self.actividad.hay
        return bool(AJUSTES.puertos) and self.hay_puertos

    @property
    def elegida(self) -> str | None:
        """La tarjeta abierta: la del ajuste si se puede mostrar y, si no, ninguna (el ajuste no se toca)."""
        clave = AJUSTES.panel_abajo
        return clave if clave != "ninguno" and self._disponible(clave) else None

    def _pulsar(self, clave: str):
        AJUSTES.cambiar(panel_abajo="ninguno" if self.elegida == clave else clave)
        self.refrescar()
