# SPDX-License-Identifier: GPL-3.0-or-later
"""La tarjeta «Actividad de los dispositivos» de la ventana principal.

A la izquierda el equipo; a la derecha cada dispositivo conectado; entre ellos, un hilo. Por el hilo viajan
partículas en la dirección real del dato (del equipo al dispositivo o al revés): más partículas cuanto más caudal
(en escala logarítmica, para que se vea tanto 1 KB/s como 100 MB/s). Lo que se mide está en «actividad.py».
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

import gi

gi.require_version("Gdk", "4.0")
gi.require_version("Graphene", "1.0")
gi.require_version("Gsk", "4.0")
gi.require_version("Gtk", "4.0")
gi.require_version("Pango", "1.0")
from gi.repository import Gdk, GLib, Graphene, Gsk, Gtk, Pango  # noqa: E402

from . import actividad  # noqa: E402
from .actividad import Tasa  # noqa: E402
from .ajustes import AJUSTES  # noqa: E402
from .componentes import HUECO, label  # noqa: E402
from .cristal import Tarjeta  # noqa: E402
from .i18n import _  # noqa: E402
from .usbinfo import DeviceInfo  # noqa: E402

FILA = 46                 # alto de la fila de cada dispositivo cuando hay sitio de sobra
FILA_COMPACTA = 38        # por debajo de este alto, el nombre y el caudal van en una sola línea
FILA_TEXTO = 26           # con filas más bajas que esto, el texto y las partículas se encogen con ellas
FILA_MIN = 14             # lo más que se comprime la fila (con nodos y texto cada vez más pequeños) antes de desplazar el dibujo
ESCALA_TEXTO_MIN = 0.6    # lo más que se encoge el texto (más pequeño no se lee)
RELLENO = 6
RADIO_NODO = 15
RADIO_EQUIPO = 22
VELOCIDAD = 0.30          # fracción del hilo que recorre una partícula por segundo
MAX_PARTICULAS = 24       # por sentido y dispositivo
ALTO_MAX = 280            # alto máximo del dibujo: con más dispositivos se comprime y, si ni así caben, se desplaza
MUESTREO_MS = 500
SUAVIZADO = 0.5           # peso de la muestra nueva: los caudales no dan saltos bruscos


def azul() -> str:
    """El azul de «hacia el dispositivo». Fijo (no el color de acento del sistema, que puede ser de cualquier color)
    y más claro sobre fondos oscuros para que se lea."""
    return "#4da3ff" if AJUSTES.oscuro else "#1c6fe0"


def verde() -> str:
    """El verde de «desde el dispositivo»: el «ok» de la paleta."""
    return AJUSTES.paleta["ok"]


def rgba(texto: str, alfa: float = 1.0) -> Gdk.RGBA:
    c = Gdk.RGBA()
    c.parse(texto)
    c.alpha = alfa
    return c


def con_alfa(c: Gdk.RGBA, alfa: float) -> Gdk.RGBA:
    # (Gdk.RGBA(red=…) ignora los argumentos: hay que rellenar los campos a mano)
    n = Gdk.RGBA()
    n.red, n.green, n.blue, n.alpha = c.red, c.green, c.blue, alfa
    return n


@dataclass
class Fila:
    syspath: str
    nombre: str
    emoji: str
    tasa: Tasa = field(default_factory=Tasa)
    salida: list[float] = field(default_factory=list)      # posiciones (0 = equipo, 1 = dispositivo) de las partículas
    entrada: list[float] = field(default_factory=list)     # que van del equipo al dispositivo / al revés
    acc_salida: float = 0.0
    acc_entrada: float = 0.0
    acc_mixto: float = 0.0
    mixtas: list[tuple[float, int]] = field(default_factory=list)   # (posición, sentido) cuando solo hay actividad
    alterna: int = 1


def grupos(f: Fila) -> list[tuple[list[float], str]]:
    """Las partículas de un hilo por color: «azul» (van al dispositivo) y «verde» (vuelven al equipo). Sin bytes
    medidos (ratones, teclados…) solo se sabe que hay peticiones: cada una va al dispositivo (azul) y su respuesta
    vuelve (verde), como en cualquier transferencia USB. Ninguna partícula se queda sin color."""
    return [(f.salida, "azul"), (f.entrada, "verde"),
            ([q for q, s in f.mixtas if s > 0], "azul"), ([q for q, s in f.mixtas if s < 0], "verde")]


def texto_tasa(t: Tasa) -> str:
    """Lo que se escribe junto a cada dispositivo: caudales en bytes si se miden y, si no, peticiones por segundo."""
    if t.con_bytes and (t.entrada >= 1 or t.salida >= 1):
        return f"→ {GLib.format_size(int(t.salida))}/s    ← {GLib.format_size(int(t.entrada))}/s"
    if t.urbs > 0:
        return _("{n} requests/s").format(n=f"{t.urbs:.0f}")
    return "—"


class Lienzo(Gtk.Widget):
    """El dibujo y su animación."""

    def __init__(self):
        super().__init__(hexpand=True)
        self.filas: list[Fila] = []
        self._sucio = True
        self._ultimo = 0
        self.add_tick_callback(self._tick)

    # ---------------------------------------------------------------- datos
    def poner(self, dispositivos: list[tuple[str, str, str]]):
        """Los dispositivos a dibujar, como (ruta, nombre, emoji). Los que ya estaban conservan sus partículas."""
        previas = {f.syspath: f for f in self.filas}
        nuevas = []
        for syspath, nombre, emoji in dispositivos:
            f = previas.get(syspath) or Fila(syspath, nombre, emoji)
            f.nombre, f.emoji = nombre, emoji
            nuevas.append(f)
        cambia = [f.syspath for f in nuevas] != [f.syspath for f in self.filas]
        self.filas = nuevas
        if cambia:
            self.queue_resize()
        self._sucio = True

    def aplicar(self, tasas: dict[str, Tasa]):
        for f in self.filas:
            n = tasas.get(f.syspath)
            if n is None:
                continue
            f.tasa = Tasa(
                entrada=SUAVIZADO * n.entrada + (1 - SUAVIZADO) * f.tasa.entrada,
                salida=SUAVIZADO * n.salida + (1 - SUAVIZADO) * f.tasa.salida,
                urbs=SUAVIZADO * n.urbs + (1 - SUAVIZADO) * f.tasa.urbs,
                con_bytes=n.con_bytes)
            if f.tasa.entrada < 1:
                f.tasa.entrada = 0.0
            if f.tasa.salida < 1:
                f.tasa.salida = 0.0
            if f.tasa.urbs < 0.05:
                f.tasa.urbs = 0.0
        self._sucio = True

    # ------------------------------------------------------------ animación
    def _tick(self, _w, reloj):
        ahora = reloj.get_frame_time()
        dt = min(0.1, (ahora - self._ultimo) / 1e6) if self._ultimo else 0.0
        self._ultimo = ahora
        if dt <= 0:
            return GLib.SOURCE_CONTINUE
        movido = False
        for f in self.filas:
            movido |= self._mover(f, dt)
        if movido or self._sucio:
            self._sucio = False
            self.queue_draw()
        return GLib.SOURCE_CONTINUE

    @staticmethod
    def _mover(f: Fila, dt: float) -> bool:
        t = f.tasa
        if t.con_bytes:
            f.acc_salida += actividad.particulas_por_segundo(t.salida) * dt
            f.acc_entrada += actividad.particulas_por_segundo(t.entrada) * dt
        else:
            f.acc_mixto += actividad.particulas_por_peticion(t.urbs) * dt
        while f.acc_salida >= 1 and len(f.salida) < MAX_PARTICULAS:
            f.acc_salida -= 1
            f.salida.append(0.0)
        while f.acc_entrada >= 1 and len(f.entrada) < MAX_PARTICULAS:
            f.acc_entrada -= 1
            f.entrada.append(1.0)
        while f.acc_mixto >= 1 and len(f.mixtas) < MAX_PARTICULAS:
            f.acc_mixto -= 1
            f.alterna = -f.alterna
            f.mixtas.append((0.0 if f.alterna > 0 else 1.0, f.alterna))
        f.acc_salida = min(f.acc_salida, 1.0)
        f.acc_entrada = min(f.acc_entrada, 1.0)
        f.acc_mixto = min(f.acc_mixto, 1.0)
        hay = bool(f.salida or f.entrada or f.mixtas)
        f.salida = [p + VELOCIDAD * dt for p in f.salida if p + VELOCIDAD * dt <= 1.0]
        f.entrada = [p - VELOCIDAD * dt for p in f.entrada if p - VELOCIDAD * dt >= 0.0]
        f.mixtas = [(p + s * VELOCIDAD * dt, s) for p, s in f.mixtas if 0.0 <= p + s * VELOCIDAD * dt <= 1.0]
        return hay

    # ----------------------------------------------------------- medidas
    def do_measure(self, orientation, _for_size):
        if orientation == Gtk.Orientation.HORIZONTAL:
            return 360, 720, -1, -1
        n = max(1, len(self.filas))
        return 2 * RELLENO + n * FILA_MIN, 2 * RELLENO + n * FILA, -1, -1

    def _fila(self, alto: float) -> float:
        """El alto de cada fila: el que cabe (entre FILA_MIN y FILA) para que se vean todos los dispositivos."""
        return max(FILA_MIN, min(FILA, (alto - 2 * RELLENO) / max(1, len(self.filas))))

    @staticmethod
    def medidas_de_fila(fila: float) -> tuple[float, float]:
        """(radio de los nodos, escala del texto y las partículas) para filas de ese alto. Cuantos más dispositivos hay,
        más baja es la fila y más pequeños son los iconos y el texto: así caben todos en el mismo alto de tarjeta (que no
        crece con el número de dispositivos). Con filas de 26 px o más, el texto va a su tamaño."""
        radio = min(RADIO_NODO * max(0.75, min(1.0, fila / FILA)), (fila - 3) / 2)      # el nodo cabe siempre en su fila
        texto = max(ESCALA_TEXTO_MIN, min(1.0, fila / FILA_TEXTO))
        return max(radio, 2.0), texto

    # ------------------------------------------------------------- dibujo
    def _texto(self, snap, texto, x, y, color, escala=1.0, negrita=False, ancho=-1, centrado=False):
        lay = self.create_pango_layout(texto)
        at = Pango.AttrList()
        at.insert(Pango.attr_scale_new(escala))
        if negrita:
            at.insert(Pango.attr_weight_new(Pango.Weight.BOLD))
        lay.set_attributes(at)
        if ancho > 0:
            lay.set_width(ancho * Pango.SCALE)
            lay.set_ellipsize(Pango.EllipsizeMode.END)
        w, h = lay.get_pixel_size()
        snap.save()
        snap.translate(Graphene.Point().init(x - (w / 2 if centrado else 0), y - h / 2))
        snap.append_layout(lay, color)
        snap.restore()
        return w, h

    @staticmethod
    def _circulo(snap, cx, cy, r, color):
        caja = Graphene.Rect().init(cx - r, cy - r, 2 * r, 2 * r)
        esquinas = Gsk.RoundedRect()
        esquinas.init_from_rect(caja, r)
        snap.push_rounded_clip(esquinas)
        snap.append_color(color, caja)
        snap.pop()

    def _nodo(self, snap, cx, cy, r, emoji, borde, fondo, escala=1.0):
        self._circulo(snap, cx, cy, r, borde)
        self._circulo(snap, cx, cy, r - 1.6, fondo)
        self._texto(snap, emoji, cx, cy, rgba("#ffffff"), escala=1.25 if r > 18 else escala, centrado=True)

    def do_snapshot(self, snap):
        p = AJUSTES.paleta
        ancho, alto = self.get_width(), self.get_height()
        if not self.filas or ancho < 200:
            return
        texto, tenue = rgba(p["text"]), rgba(p["dim"])
        borde, panel = rgba(p["border"]), rgba(p["panel"])
        icono = panel if AJUSTES.oscuro else rgba(p["icono"])       # el fondo de los nodos: pizarra en el tema claro
        a_equipo = rgba(azul())          # del equipo al dispositivo
        a_disp = rgba(verde())           # del dispositivo al equipo
        hx, hy = RADIO_EQUIPO + 24, alto / 2
        dx = max(hx + 160, ancho - 300)
        fila = self._fila(alto)
        radio, e = self.medidas_de_fila(fila)               # con las filas comprimidas, nodos y texto más pequeños
        y0 = (alto - len(self.filas) * fila) / 2            # el bloque, centrado si sobra altura

        # hilos (debajo de todo)
        recorridos = []
        for i, f in enumerate(self.filas):
            ry = y0 + fila * i + fila / 2
            x0, x1 = hx + RADIO_EQUIPO, dx - radio
            medio = (x0 + x1) / 2
            ctrl = ((x0, hy), (medio, hy), (medio, ry), (x1, ry))
            recorridos.append(ctrl)
            b = Gsk.PathBuilder.new()
            b.move_to(*ctrl[0])
            b.cubic_to(*ctrl[1], *ctrl[2], *ctrl[3])
            activo = f.tasa.activa or f.salida or f.entrada or f.mixtas
            snap.append_stroke(b.to_path(), Gsk.Stroke.new(2.0), con_alfa(texto, 0.34 if activo else 0.14))

        # partículas
        for f, ctrl in zip(self.filas, recorridos):
            for posiciones, nombre in grupos(f):
                color = a_equipo if nombre == "azul" else a_disp
                for t in posiciones:
                    x, y = actividad.bezier(*ctrl, t)
                    desvanece = min(1.0, t / 0.07, (1 - t) / 0.07)
                    self._circulo(snap, x, y, 6.0 * e, con_alfa(color, 0.25 * desvanece))      # el halo
                    self._circulo(snap, x, y, 3.3 * e, con_alfa(color, desvanece))

        # nodos
        self._nodo(snap, hx, hy, RADIO_EQUIPO, "🖥️", borde, icono)
        self._texto(snap, _("Computer"), hx, hy + RADIO_EQUIPO + 11, tenue, escala=0.8, centrado=True)
        desfase = fila * 0.2
        compacta = fila < FILA_COMPACTA
        for i, f in enumerate(self.filas):
            ry = y0 + fila * i + fila / 2
            self._nodo(snap, dx, ry, radio, f.emoji, con_alfa(texto, 0.5) if f.tasa.activa else borde, icono,
                       escala=radio / RADIO_NODO)
            x = dx + radio + 12
            ancho_txt = max(40, int(ancho - x - 4))
            if compacta:        # una línea: el nombre y, a continuación, el caudal
                w, _h = self._texto(snap, f.nombre, x, ry, texto, escala=0.95 * e, negrita=True,
                                    ancho=int(ancho_txt * 0.62))
                self._texto(snap, texto_tasa(f.tasa), x + w + 10, ry, tenue, escala=0.85 * e,
                            ancho=max(30, ancho_txt - w - 10))
            else:
                self._texto(snap, f.nombre, x, ry - desfase, texto, negrita=True, ancho=ancho_txt)
                self._texto(snap, texto_tasa(f.tasa), x, ry + desfase, tenue, escala=0.85, ancho=ancho_txt)


class TarjetaActividad(Tarjeta):
    """La tarjeta: título, leyenda de colores y el dibujo. Muestrea los contadores mientras se ve."""

    def __init__(self, emoji_de: Callable[[DeviceInfo], str]):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=HUECO)
        self.add_css_class("card")
        self.emoji_de = emoji_de
        self.infos: list[DeviceInfo] = []
        self.seguimiento = actividad.Seguimiento()
        self._temporizador = 0

        cab = Gtk.Box(spacing=16)
        titulo = label(_("Device activity"), "section")
        titulo.set_hexpand(True)
        cab.append(titulo)
        self.leyenda = Gtk.Label(use_markup=True)
        self.leyenda.add_css_class("dim")
        cab.append(self.leyenda)
        self.append(cab)
        self.lienzo = Lienzo()
        self.lienzo.update_property([Gtk.AccessibleProperty.LABEL], [_("Device activity")])
        # El dibujo ocupa el alto que le dé la tarjeta, que no depende de cuántos dispositivos haya: con más
        # dispositivos las filas, los iconos y el texto se encogen (hasta FILA_MIN por dispositivo y, si ni así cabe,
        # se desplaza). Lo que la tarjeta pide por sí sola lo limita tope_natural().
        self.desplazable = Gtk.ScrolledWindow(child=self.lienzo, hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True,
                                              propagate_natural_height=True, max_content_height=ALTO_MAX)
        self.append(self.desplazable)
        self._leyenda()
        self.connect("map", lambda *_: self._empezar())
        self.connect("unmap", lambda *_: self._parar())

    def tope_natural(self, alto: int):
        """Lo más alto que pide el dibujo por sí solo (si la tarjeta es más alta, se estira; si más baja, se comprime)."""
        self.desplazable.set_max_content_height(alto)

    def refrescar(self):
        """Cambió el tema o los colores: la leyenda y el dibujo se rehacen."""
        self._leyenda()
        self.lienzo.queue_draw()

    @property
    def hay(self) -> bool:
        return bool(self.infos)

    def _leyenda(self):
        self.leyenda.set_markup(f'<span foreground="{azul()}">●</span> {GLib.markup_escape_text(_("To the device"))}'
                                f'    <span foreground="{verde()}">●</span> {GLib.markup_escape_text(_("From the device"))}')

    def poner(self, infos: list[DeviceInfo]):
        """Los dispositivos conectados (sin los concentradores raíz)."""
        self.infos = [i for i in infos if i.vid != "1d6b"]
        self.lienzo.poner([(i.syspath, i.title, self.emoji_de(i)) for i in self.infos])
        self._leyenda()
        self.seguimiento.actualizar(self.infos)         # solo fija el punto de partida; los caudales los da el temporizador

    def _muestrear(self) -> bool:
        if self.infos:
            self.lienzo.aplicar(self.seguimiento.actualizar(self.infos))
        return GLib.SOURCE_CONTINUE

    def _empezar(self):
        if not self._temporizador:
            if self.infos:
                self.seguimiento.actualizar(self.infos)     # nuevo punto de partida: no se promedia el rato que no se veía
            self._temporizador = GLib.timeout_add(MUESTREO_MS, self._muestrear)

    def _parar(self):
        if self._temporizador:
            GLib.source_remove(self._temporizador)
            self._temporizador = 0
