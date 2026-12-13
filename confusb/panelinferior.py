# SPDX-License-Identifier: GPL-3.0-or-later
"""El panel de la parte baja de la ventana principal: la tarjeta de la lengüeta elegida («Actividad de los
dispositivos» o «Puertos USB libres») y, debajo, la fila de lengüetas, como las hojas de una hoja de cálculo.

Las lengüetas no se mueven nunca: están siempre en el borde de abajo, una junto a otra, y lo que sube o baja es la
tarjeta. Pulsar la lengüeta de otra tarjeta cambia a ella; pulsar la que está abierta recoge la tarjeta y solo quedan
las lengüetas. Lo elegido se recuerda (ajuste «panel_abajo»). La tarjeta que no se ve no se dibuja, y la de actividad,
entonces, deja de muestrear."""
from __future__ import annotations

from typing import Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Graphene", "1.0")
gi.require_version("Gsk", "4.0")
from gi.repository import Graphene, Gsk, Gtk  # noqa: E402

from .ajustes import AJUSTES  # noqa: E402
from .componentes import pila  # noqa: E402
from .grafica import ALTO_MAX, TarjetaActividad  # noqa: E402
from .i18n import N_, _  # noqa: E402
from .usbinfo import DeviceInfo  # noqa: E402

MARGEN = 20
ALTO_DIBUJO_CON_PUERTOS = 160   # lo que pide el dibujo de actividad si hay puertos: la altura la marca la tarjeta de puertos
FRACCION_PANEL = 0.4  # lo máximo de la altura que puede ocupar el panel de abajo: el resto es para las tarjetas
SOMBRA = 18          # sitio que se deja por encima y a los lados de la tarjeta para que no se corte su sombra

# (clave del ajuste, título de la lengüeta, texto de «recoger», texto de «mostrar»): se traducen al mostrarlos
PAGINAS = [
    ("actividad", N_("Device activity"), N_("Hide the device activity"), N_("Show the device activity")),
    ("puertos", N_("Free USB ports"), N_("Hide the free USB ports"), N_("Show the free USB ports")),
]


class PanelInferior(Gtk.Box):
    def __init__(self, emoji_de: Callable[[DeviceInfo], str]):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.actividad = TarjetaActividad(emoji_de)
        self.caja_puertos = pila(0)              # la tarjeta «Puertos USB libres» (la rehace la ventana al leer los puertos)
        self.hay_puertos = False

        # La sombra de una tarjeta se pinta fuera de ella, y el revelador y el desplazamiento recortan lo que se sale
        # de su sitio: por eso las tarjetas llevan su margen por dentro (como las de la zona de arriba) y no por fuera.
        # Las dos tarjetas miden lo mismo (la más alta de las dos): la de puertos marca la altura y el dibujo de
        # actividad se adapta (ver refrescar y TarjetaActividad.tope_natural).
        self.pila = Gtk.Stack(vhomogeneous=True, hhomogeneous=False)
        for margen in ("start", "end"):
            getattr(self.actividad, f"set_margin_{margen}")(MARGEN)
            getattr(self.caja_puertos, f"set_margin_{margen}")(MARGEN)
        self.actividad.set_margin_top(SOMBRA)
        self.caja_puertos.set_margin_top(SOMBRA)
        for tarjeta in (self.actividad, self.caja_puertos):
            tarjeta.set_margin_bottom(4)          # los mismos márgenes: las dos tarjetas miden exactamente lo mismo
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
        self.actividad.tope_natural(ALTO_DIBUJO_CON_PUERTOS if self._disponible("puertos") else ALTO_MAX)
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


class _RepartoVertical(Gtk.LayoutManager):
    """Reparte la altura entre el primer hijo (las tarjetas, que se desplazan) y el último (el panel de abajo)."""

    def do_measure(self, caja, orientacion, para):
        minimo = natural = 0
        hijo = caja.get_first_child()
        while hijo is not None:
            if hijo.get_visible():
                m, n, _b1, _b2 = hijo.measure(orientacion, para if orientacion == Gtk.Orientation.VERTICAL else -1)
                if orientacion == Gtk.Orientation.VERTICAL:
                    minimo, natural = minimo + m, natural + n
                else:
                    minimo, natural = max(minimo, m), max(natural, n)
            hijo = hijo.get_next_sibling()
        return minimo, natural, -1, -1

    def do_allocate(self, caja, ancho, alto, linea_base):
        arriba, panel = caja.get_first_child(), caja.get_last_child()
        alto_panel = alto_del_panel(arriba, panel, ancho, alto)
        arriba.allocate(ancho, alto - alto_panel, -1, None)
        if panel.get_visible():
            panel.allocate(ancho, alto_panel, -1, Gsk.Transform().translate(Graphene.Point().init(0, alto - alto_panel)))


def alto_del_panel(arriba: Gtk.Widget, panel: Gtk.Widget, ancho: int, alto: int) -> int:
    """La altura que se le da al panel en un cuerpo de ese tamaño (0 si no se ve): lo que necesita, pero sin pasar
    de FRACCION_PANEL de la altura (salvo que ni así quepa lo mínimo de cada uno)."""
    if not panel.get_visible():
        return 0
    minimo, natural, _b1, _b2 = panel.measure(Gtk.Orientation.VERTICAL, ancho)
    arriba_min = arriba.measure(Gtk.Orientation.VERTICAL, ancho)[0] if arriba.get_visible() else 0
    tope = max(minimo, int(alto * FRACCION_PANEL))
    return max(minimo, min(natural, tope, alto - arriba_min))


def reparto(arriba: Gtk.Widget, panel: Gtk.Widget) -> Gtk.Box:
    """Las tarjetas de arriba (que se desplazan) y el panel de abajo (fijo) repartiéndose la altura de la ventana.

    El panel ocupa lo que necesita pero nunca más de FRACCION_PANEL de la altura: si no cabe, es su tarjeta la que se
    desplaza por dentro. Con el reparto normal de GTK el panel (que mide poco) se quedaba con toda su altura y a las
    tarjetas de dispositivos solo les quedaba una franja, cortadas por el panel. La cabecera no está aquí y no se
    mueve: lo único que se desplaza son las tarjetas."""
    caja = Gtk.Box(vexpand=True)
    caja.set_layout_manager(_RepartoVertical())
    caja.append(arriba)
    caja.append(panel)
    return caja
