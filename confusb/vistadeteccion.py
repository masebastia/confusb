# SPDX-License-Identifier: GPL-3.0-or-later
"""El asistente de «Configuración» que averigua qué puertos USB no existen como conector (ver conectores.py).

Tres pasos en el mismo diálogo de cristal: elegir el método (probar los conectores uno a uno o llenar todos los libres
a la vez), la prueba (la lista de puertos se va marcando según aparece algo enchufado en cada uno) y el resultado
(los que se quedaron sin nada, que solo se ocultan si el usuario lo confirma). Mientras dura, la ventana principal sigue
al lado enseñando los puertos en vivo."""
from __future__ import annotations

from typing import Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Pango", "1.0")
from gi.repository import GLib, Gtk, Pango  # noqa: E402

from . import conectores, puertos as pt  # noqa: E402
from .ajustes import AJUSTES  # noqa: E402
from .componentes import CristalDialogo, boton, label, pila  # noqa: E402
from .i18n import _  # noqa: E402

PERIODO_MS = 800        # cada cuánto se miran los puertos mientras se prueba
HECHO, FALTA = "✅", "⬜"


def nombre(p: pt.Puerto) -> str:
    """«USB 3.1 · Bus 1, port 4»: lo que se enseña de cada puerto en las listas del asistente."""
    return f"{p.tipo} · {p.nombre_completo}"


class DeteccionDialogo(CristalDialogo):
    """Los tres pasos del asistente. `leer` es lo que lee los puertos (se cambia en las pruebas) y `al_terminar` lo que se
    hace al acabar o abandonar (volver a «Configuración»)."""

    def __init__(self, anfitrion, al_cerrar, al_terminar: Callable[[], None] | None = None,
                 leer: Callable[[], list[pt.Puerto]] = pt.leer_puertos):
        super().__init__(anfitrion, "🔌  " + _("Detect the real USB ports"), al_cerrar, derecha=True)
        self.cuerpo.set_size_request(380, -1)
        self.al_terminar = al_terminar or al_cerrar
        self.leer = leer
        self.modo = conectores.UNO_A_UNO
        self.deteccion: conectores.Deteccion | None = None
        self.fila_botones: Gtk.Box | None = None
        self.filas: dict[str, tuple[Gtk.Label, Gtk.Label]] = {}      # clave del puerto → (marca, estado)
        self.progreso = self.reciente = None
        self._temporizador = 0
        self._paso_elegir()

    # ---------------------------------------------------------------- común
    def _vaciar(self):
        self._parar()
        while (hijo := self.cuerpo.get_first_child()) is not None:
            self.cuerpo.remove(hijo)
        if self.fila_botones is not None:
            self.panel.remove(self.fila_botones)
            self.fila_botones = None
        self.filas = {}
        self.progreso = self.reciente = None

    def _leer(self) -> list[pt.Puerto]:
        try:
            return self.leer()
        except Exception:                     # los puertos son un añadido: si algo falla, se sigue sin ellos
            return []

    def _parar(self):
        if self._temporizador:
            GLib.source_remove(self._temporizador)
            self._temporizador = 0

    def _salir(self):
        self._parar()
        self.al_terminar()

    # ----------------------------------------------------------- 1: método
    def _paso_elegir(self):
        self._vaciar()
        c = self.cuerpo
        c.append(label(_("Plug devices into the connectors of your computer. The ports where nothing can be plugged "
                         "in are not real: confusb will hide them."), "dim"))
        primero = None
        for modo, titulo, texto in (
                (conectores.UNO_A_UNO, _("Test the ports one by one"),
                 _("Plug a device into a connector, wait until it is recognised, unplug it and go on with the next "
                   "connector.")),
                (conectores.TODOS, _("Fill all the free ports"),
                 _("Plug a device into every free connector at once. The ports that stay free are the ones that do "
                   "not exist."))):
            radio = Gtk.CheckButton(label=titulo)
            if primero is None:
                primero = radio
            else:
                radio.set_group(primero)
            radio.set_active(modo == self.modo)
            radio.connect("toggled", lambda w, m=modo: w.get_active() and setattr(self, "modo", m))
            c.append(radio)
            descripcion = label(texto, "dim")
            descripcion.set_margin_start(28)
            c.append(descripcion)
        self.fila_botones = self.anadir_botones([(_("Start"), self._empezar), (_("Close"), self._salir)])

    # -------------------------------------------------------------- 2: prueba
    def _empezar(self):
        self.deteccion = conectores.Deteccion(self._leer(), AJUSTES.puertos_no_reales)
        self._paso_probar()

    def _paso_probar(self):
        self._vaciar()
        c = self.cuerpo
        c.append(label(_("Plug a device into a connector you have not tried yet and leave it there until its port is "
                         "ticked.") if self.modo == conectores.UNO_A_UNO else
                       _("Plug a device into every free connector. Each port is ticked when something is recognised "
                         "in it."), "dim"))
        self.progreso = label("", wrap=False)
        c.append(self.progreso)
        self.reciente = label("", "dim")
        c.append(self.reciente)
        lista = pila(4)
        for p in self.deteccion.puertos.values():
            fila = Gtk.Box(spacing=8)
            marca = label(FALTA, wrap=False)
            fila.append(marca)
            fila.append(label(nombre(p), wrap=False))
            estado = label("", "dim", wrap=False, xalign=1.0)
            estado.set_hexpand(True)
            estado.set_ellipsize(Pango.EllipsizeMode.END)       # un nombre largo no ensancha el diálogo
            fila.append(estado)
            lista.append(fila)
            self.filas[p.clave] = (marca, estado)
        c.append(lista)
        self.fila_botones = self.anadir_botones([(_("Finish"), self._acabar_prueba), (_("Close"), self._salir)])
        self._pintar()
        self._temporizador = GLib.timeout_add(PERIODO_MS, self._sondear)

    def _pintar(self):
        d = self.deteccion
        for p in d.puertos.values():
            marca, estado = self.filas[p.clave]
            visto = d.lo_visto(p)
            marca.set_label(HECHO if p.clave in d.vistos else FALTA)
            estado.set_label(visto if p.clave in d.vistos else _("Free"))
        self.progreso.set_label(_("{done} of {total} ports have something connected.").format(
            done=d.hechos, total=d.total))
        self.reciente.set_visible(self.modo == conectores.UNO_A_UNO and d.ultimo is not None)
        if d.ultimo is not None:
            self.reciente.set_label(_("Recognised in {port}: {device}. Unplug it and try another connector.").format(
                port=d.ultimo.nombre_completo, device=d.lo_visto(d.ultimo)))

    def _sondear(self) -> bool:
        if self.get_root() is None:            # el diálogo ya no está en la ventana: se acabó
            self._temporizador = 0
            return False
        if self.deteccion.actualizar(self._leer()):
            self._pintar()
        return True

    # ------------------------------------------------------------ 3: resultado
    def _acabar_prueba(self):
        self.deteccion.actualizar(self._leer())
        self._paso_resultado()

    def _paso_resultado(self):
        self._vaciar()
        d = self.deteccion
        c = self.cuerpo
        sin_nada = d.pendientes
        if sin_nada:
            c.append(label(_("Nothing was connected to these ports, so they are not real connectors:")))
            lista = pila(4)
            for p in sin_nada:
                lista.append(label(nombre(p), "mod-name", wrap=False))
            c.append(lista)
            c.append(label(_("If you have a connector you could not try, go back and try it: its port would be "
                             "hidden by mistake."), "dim"))
            botones = [(_("Hide them"), self._aplicar), (_("Back"), self._paso_probar)]
        else:
            c.append(label(_("Every port had something connected: all of them are real.")))
            botones = [(_("Close"), self._aplicar)]
        self.fila_botones = self.anadir_botones(botones)

    def _aplicar(self):
        """Guarda el resultado en los ajustes (los puertos que se vieron con algo se desmarcan, los demás se marcan) y
        vuelve a «Configuración»."""
        resultado = tuple(sorted(self.deteccion.resultado()))
        if resultado != tuple(AJUSTES.puertos_no_reales):
            AJUSTES.cambiar(puertos_no_reales=resultado)
        self._salir()
