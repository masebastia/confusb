# SPDX-License-Identifier: GPL-3.0-or-later
"""El efecto cristal de las tarjetas: cada una enseña, desenfocado, el trozo de fondo que tiene detrás.

GTK dibuja el fondo CSS de un widget antes de llamar a su «snapshot», así que una tarjeta no puede pintar nada *debajo*
de su propio fondo. Con el cristal activado la tarjeta pinta, en su «snapshot», el trozo de la imagen de fondo
desenfocada (opaco, tapando el fondo CSS) y encima su tinte translúcido: el mismo color de siempre con la opacidad del
ajuste. El resultado es el de un cristal esmerilado.

Una sola captura desenfocada del fondo de la ventana (`FuenteCristal`) sirve a todas las tarjetas; cada una la dibuja
alineada con el sitio que ocupa, así que al desplazarse la lista el fondo se queda quieto y las tarjetas pasan por
delante. Es el mismo recurso que usan las subventanas (`CapaDifuminada` en componentes.py)."""
from __future__ import annotations

import weakref

import gi

gi.require_version("Gdk", "4.0")
gi.require_version("Graphene", "1.0")
gi.require_version("Gsk", "4.0")
gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, GLib, Graphene, Gsk, Gtk  # noqa: E402

from .ajustes import AJUSTES  # noqa: E402

BORDE = 1               # el grosor del borde de las tarjetas (estilo.css)
RETRASO_MS = 120        # lo que se espera a que la imagen de fondo esté dibujada antes de capturarla
BRILLO = 0.20           # el filo de luz del borde superior


def esquinas(x: float, y: float, ancho: float, alto: float, radios: tuple[float, float, float, float]) -> Gsk.RoundedRect:
    """Un rectángulo redondeado con el radio de cada esquina (arriba izq., arriba der., abajo der., abajo izq.)."""
    r = Gsk.RoundedRect()
    r.init(Graphene.Rect().init(x, y, ancho, alto), *[Graphene.Size().init(max(0.0, v), max(0.0, v)) for v in radios])
    return r


def rgba(c: tuple[int, int, int] | str, alfa: float = 1.0) -> Gdk.RGBA:
    out = Gdk.RGBA()
    if isinstance(c, str):
        out.parse(c)
    else:
        out.red, out.green, out.blue = (c[0] / 255, c[1] / 255, c[2] / 255)
    out.alpha = alfa
    return out


class FuenteCristal:
    """La imagen de fondo de una ventana, desenfocada, de la que las tarjetas de cristal dibujan su trozo."""

    def __init__(self, ventana):
        self.ventana = ventana                 # tiene `.fondo` (la Gtk.Picture) y `.paleta`
        self.tex: Gdk.Texture | None = None
        self.tam = (0, 0)
        self.clave = None
        self._pendiente = 0
        self._tarjetas: "weakref.WeakSet[Gtk.Widget]" = weakref.WeakSet()

    # --------------------------------------------------------------- estado
    @property
    def activa(self) -> bool:
        """¿Hay cristal que dibujar? Con un color liso no hay nada que desenfocar: la tarjeta es solo translúcida."""
        return bool(AJUSTES.cristal) and self.ventana.fondo.get_paintable() is not None

    def registrar(self, tarjeta: Gtk.Widget):
        self._tarjetas.add(tarjeta)

    def redibujar(self):
        for t in list(self._tarjetas):
            t.queue_draw()

    def invalidar(self):
        """Cambió algún ajuste: si hace falta (otro fondo, tema, desenfoque o tamaño) se vuelve a capturar, y sin cristal
        se suelta la captura. Las tarjetas se repintan."""
        if self.activa:
            self.pedir()                  # (si nada de lo que cuenta ha cambiado, `_capturar` no hace nada)
        else:
            self.tex, self.clave = None, None
        self.redibujar()

    def pedir(self):
        if self.activa and not self._pendiente:
            self._pendiente = GLib.timeout_add(RETRASO_MS, self._capturar)

    # -------------------------------------------------------------- captura
    def _capturar(self) -> bool:
        self._pendiente = 0
        fondo = self.ventana.fondo
        w, h = fondo.get_width(), fondo.get_height()
        native = fondo.get_native()
        if not self.activa:
            self.tex, self.clave = None, None
            self.redibujar()
            return False
        if w <= 0 or h <= 0 or native is None or native.get_renderer() is None:
            return False
        radio = float(AJUSTES.cristal_desenfoque)
        clave = (w, h, radio, AJUSTES.oscuro, AJUSTES.paleta["bg"], id(fondo.get_paintable()))
        if clave == self.clave and self.tex is not None:
            return False
        try:
            margen = 3 * radio                   # el desenfoque, en los bordes, mezcla con el color de la ventana
            snap = Gtk.Snapshot()
            snap.push_blur(radio)
            snap.append_color(rgba(AJUSTES.paleta["bg"]), Graphene.Rect().init(-margen, -margen, w + 2 * margen, h + 2 * margen))
            Gtk.WidgetPaintable.new(fondo).snapshot(snap, w, h)
            snap.pop()
            self.tex = native.get_renderer().render_texture(snap.to_node(), Graphene.Rect().init(0, 0, w, h))
            self.tam, self.clave = (w, h), clave
        except Exception:  # noqa: BLE001  (sin desenfoque: queda el tinte translúcido)
            self.tex, self.clave = None, None
        self.redibujar()
        return False

    # --------------------------------------------------------------- dibujo
    def pintar(self, tarjeta: Gtk.Widget, snap: Gtk.Snapshot, radios: tuple[float, float, float, float],
               tinte: Gdk.RGBA):
        """Dibuja el cristal de una tarjeta: su trozo del fondo desenfocado y el tinte. Se llama desde su `do_snapshot`,
        que GTK ejecuta con el origen en la esquina de su contenido (dentro del borde y del relleno)."""
        fondo = self.ventana.fondo
        if self.tex is None or self.clave is None:
            self.pedir()
            return
        if (fondo.get_width(), fondo.get_height()) != self.tam:            # cambió el tamaño de la ventana
            self.pedir()
        ok, caja = tarjeta.compute_bounds(tarjeta)                         # la caja entera, con borde y relleno
        ok2, origen = tarjeta.compute_point(fondo, Graphene.Point().init(0, 0))
        if not (ok and ok2):
            return
        ex = (caja.get_width() - tarjeta.get_width()) / 2                   # borde + relleno de cada lado
        ey = (caja.get_height() - tarjeta.get_height()) / 2
        x0, y0 = BORDE - ex, BORDE - ey
        ancho, alto = caja.get_width() - 2 * BORDE, caja.get_height() - 2 * BORDE
        if ancho <= 0 or alto <= 0:
            return
        snap.push_rounded_clip(esquinas(x0, y0, ancho, alto, tuple(max(0.0, r - BORDE) for r in radios)))
        snap.save()
        snap.translate(Graphene.Point().init(-ex - origen.x, -ey - origen.y))
        snap.append_texture(self.tex, Graphene.Rect().init(0, 0, fondo.get_width(), fondo.get_height()))
        snap.restore()
        snap.append_color(tinte, Graphene.Rect().init(x0, y0, ancho, alto))
        snap.append_color(rgba("#ffffff", BRILLO), Graphene.Rect().init(x0, y0, ancho, 1))     # el filo de luz de arriba
        snap.pop()


def fuente_de(widget: Gtk.Widget) -> FuenteCristal | None:
    """La fuente de cristal de la ventana donde está el widget, si es una ventana con imagen de fondo."""
    return getattr(widget.get_root(), "cristal", None)


def tinte(clase_hover: bool = False) -> Gdk.RGBA:
    """El color translúcido de las tarjetas con cristal: el de la paleta con la opacidad del ajuste (ver ajustes.py)."""
    p = AJUSTES.paleta
    return rgba(p["card_hover"] if clase_hover else p["card"], AJUSTES.alfa_tarjeta(clase_hover))


class Tarjeta(Gtk.Box):
    """Una tarjeta: una caja con el aspecto de «.card» o «.modcard» (CSS) que, con el cristal activado, enseña el fondo
    desenfocado. Sin él es una caja corriente."""

    RADIOS: tuple[float, float, float, float] | None = None      # None: los «esquinas» del ajuste

    def __init__(self, **kw):
        super().__init__(**kw)
        self.connect("map", self._al_mostrar)

    def _al_mostrar(self, *_):
        fuente = fuente_de(self)
        if fuente is not None:
            fuente.registrar(self)
            if AJUSTES.cristal:
                fuente.pedir()

    def do_snapshot(self, snap):
        fuente = fuente_de(self)
        if fuente is not None and AJUSTES.cristal:
            r = float(AJUSTES.esquinas)
            fuente.pintar(self, snap, self.RADIOS or (r, r, r, r),
                          tinte(self.has_css_class("modcard") and bool(self.get_state_flags() & Gtk.StateFlags.PRELIGHT)))
        Gtk.Box.do_snapshot(self, snap)
