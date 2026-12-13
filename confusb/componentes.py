# SPDX-License-Identifier: GPL-3.0-or-later
"""Componentes de interfaz compartidos, con la estética de Contabilizando: cabecera con emblema y marca,
navegación en píldoras, tarjetas, barra inferior con etiqueta y subventanas de cristal difuminado."""
from __future__ import annotations

import subprocess
import threading
from typing import Callable

import gi

gi.require_version("Gdk", "4.0")
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("Graphene", "1.0")
gi.require_version("Gsk", "4.0")
from gi.repository import Adw, Gdk, GLib, Graphene, Gsk, Gtk, Pango  # noqa: E402

from . import __version__, conexion, elevar, fondo, sandbox, sistema, webconf  # noqa: E402
from .ajustes import AJUSTES, AL_CONECTAR, COLORES, DEFECTOS, FONDOS, MARCOS  # noqa: E402
from .cristal import Tarjeta  # noqa: E402
from .i18n import IDIOMAS, N_, _, etiqueta, mayusculas  # noqa: E402
from .resolver import STATUS_CLASS  # noqa: E402
from .usbinfo import ENV  # noqa: E402

HUECO = 8
REPO_URL = "https://github.com/masebastia/confusb"

# ------------------------------------------------------------------ hilos

def in_thread(fn, done):
    """Ejecuta fn() en un hilo y llama a done(resultado) en el hilo principal."""
    def work():
        try:
            res = fn()
        except Exception as e:  # noqa: BLE001
            res = e
        GLib.idle_add(done, res)
    threading.Thread(target=work, daemon=True).start()


def run_capture(cmd: list[str], timeout: float = 40):
    def go():
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=ENV)
        return r.returncode, (r.stdout + r.stderr).strip()
    return go


# ------------------------------------------------------------ elementos básicos

def label(text: str, *classes: str, selectable=False, xalign=0.0, wrap=True) -> Gtk.Label:
    lb = Gtk.Label(label=text, xalign=xalign, wrap=wrap, selectable=selectable)
    lb.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
    if wrap:
        # sin esto GTK pide el ancho mínimo (1 carácter) y el texto se parte letra a letra
        lb.set_hexpand(True)
        lb.set_width_chars(12)
        lb.set_max_width_chars(80)
    for c in classes:
        lb.add_css_class(c)
    return lb


def icono(emoji: str) -> Gtk.Label:
    """El icono de un dispositivo (un emoji) sobre su insignia; centrado, para que la insignia no se estire."""
    return Gtk.Label(label=emoji, css_classes=["mod-icon"], valign=Gtk.Align.CENTER)


def pila(spacing: int = HUECO) -> Gtk.Box:
    return Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=spacing)


def tarjeta(titulo: str = "", subtitulo: str = "", clase: str = "card") -> Gtk.Box:
    box = Tarjeta(orientation=Gtk.Orientation.VERTICAL, spacing=HUECO)
    box.add_css_class(clase)
    if titulo:
        box.append(label(titulo, "section"))
    if subtitulo:
        box.append(label(subtitulo, "dim"))
    return box


def rubrica(texto: str) -> Gtk.Label:
    lb = label(mayusculas(texto), "card-title", "rubrica")
    lb.set_margin_top(10)
    return lb


def datos(rows: list[tuple[str, str]]) -> Gtk.Grid:
    """Lista etiqueta (izquierda) / valor (derecha)."""
    g = Gtk.Grid(column_spacing=12, row_spacing=HUECO)
    for n, (k, v) in enumerate(rows):
        kl = label(k, "datos-etiqueta")
        kl.set_valign(Gtk.Align.START)
        kl.set_hexpand(False)
        kl.set_max_width_chars(28)
        vl = label(v, "datos-valor", selectable=True, xalign=1.0)
        vl.set_hexpand(True)
        vl.set_halign(Gtk.Align.END)
        vl.set_justify(Gtk.Justification.RIGHT)
        g.attach(kl, 0, n, 1, 1)
        g.attach(vl, 1, n, 1, 1)
    return g


def estado(texto: str) -> Gtk.Label:
    lb = label(_(texto), "estado", wrap=False, xalign=0.5)
    lb.set_valign(Gtk.Align.CENTER)
    for cls, names in STATUS_CLASS.items():
        if texto in names:
            lb.add_css_class(cls)
    return lb


def boton(texto: str, enabled=True, tip="") -> Gtk.Button:
    b = Gtk.Button(label=texto, sensitive=enabled)
    b.add_css_class("suggested-action")  # color de acento del sistema para todo lo pulsable
    if tip:
        b.set_tooltip_text(tip)
    return b


def bruto(texto: str, alto: int = 220) -> Gtk.Widget:
    lb = Gtk.Label(label=texto, selectable=True, xalign=0, yalign=0, margin_top=6, margin_bottom=6)
    lb.add_css_class("bruto")
    caja = Gtk.ScrolledWindow(child=lb, min_content_height=alto, hscrollbar_policy=Gtk.PolicyType.AUTOMATIC)
    # El texto es más ancho que la caja (se desplaza en horizontal): una barra superpuesta taparía parte de las
    # líneas, así que aquí las barras ocupan su propio sitio.
    caja.set_overlay_scrolling(False)
    return caja


def desplazable(content: Gtk.Widget) -> Gtk.ScrolledWindow:
    """Desplazamiento vertical que usa todo el ancho disponible."""
    return Gtk.ScrolledWindow(child=content, hscrollbar_policy=Gtk.PolicyType.NEVER, hexpand=True, vexpand=True)


# --------------------------------------------------------------- selector de idioma

class SelectorIdioma(Gtk.DropDown):
    """Desplegable de idioma: el botón muestra la bandera y la abreviatura («🇪🇸 ES»); la lista, además,
    el nombre del idioma en su propio idioma."""

    def __init__(self, al_elegir: Callable[[str], None]):
        codigos = sorted(IDIOMAS)
        super().__init__(model=Gtk.StringList.new(codigos), tooltip_text=_("Language"))
        self.add_css_class("idioma")
        self._codigos = codigos

        def preparar(_fabrica, item):
            item.set_child(Gtk.Label(xalign=0))

        def boton(_fabrica, item):
            item.get_child().set_label(etiqueta(item.get_item().get_string()))

        def lista(_fabrica, item):
            c = item.get_item().get_string()
            item.get_child().set_label(f"{etiqueta(c)}   {IDIOMAS[c][1]}")

        f_boton, f_lista = Gtk.SignalListItemFactory(), Gtk.SignalListItemFactory()
        for f, bind in ((f_boton, boton), (f_lista, lista)):
            f.connect("setup", preparar)
            f.connect("bind", bind)
        self.set_factory(f_boton)
        self.set_list_factory(f_lista)
        self.set_selected(codigos.index(AJUSTES.idioma_efectivo) if AJUSTES.idioma_efectivo in codigos else 0)
        self.connect("notify::selected", lambda d, *args: self._cambio(d, al_elegir))

    def _cambio(self, desplegable, al_elegir):
        codigo = self._codigos[desplegable.get_selected()]
        if codigo != AJUSTES.idioma_efectivo:
            al_elegir(codigo)


# ---------------------------------------------------------- reparto en columnas

class Masonry(Gtk.Box):
    """Reparte las tarjetas en N columnas según el ancho disponible (N = ancho // min_col),
    colocando cada una en la columna más baja para aprovechar toda la pantalla."""

    def __init__(self, min_col: int = 460, max_cols: int = 4, spacing: int = 12):
        super().__init__(orientation=Gtk.Orientation.HORIZONTAL, spacing=spacing, homogeneous=True, valign=Gtk.Align.START)
        self.min_col, self.max_cols, self.gap = min_col, max_cols, spacing
        self.items: list[Gtk.Widget] = []
        self.cols: list[Gtk.Box] = []
        self._n = 0
        self._width = 0
        self._dirty = True
        self.add_tick_callback(self._tick)

    def do_measure(self, orientation, for_size):
        # El ancho de las columnas no depende de la altura: evita avisos de GTK al redimensionar.
        if orientation == Gtk.Orientation.HORIZONTAL:
            for_size = -1
        return Gtk.Box.do_measure(self, orientation, for_size)

    def add(self, w: Gtk.Widget, before_last: bool = False):
        self.items.insert(len(self.items) - 1 if before_last and self.items else len(self.items), w)
        self._dirty = True

    def insert(self, w: Gtk.Widget, indice: int = 0):
        self.items.insert(indice, w)
        self._dirty = True

    def remove_item(self, w: Gtk.Widget):
        if w in self.items:
            self.items.remove(w)
            if w.get_parent() is not None:
                w.get_parent().remove(w)
            self._dirty = True

    def clear(self):
        for w in list(self.items):
            self.remove_item(w)

    def _tick(self, _w, _clock):
        width = self.get_width()
        if width <= 0:
            return GLib.SOURCE_CONTINUE
        n = max(1, min(self.max_cols, width // self.min_col))
        if self._dirty or n != self._n or abs(width - self._width) > 40:
            self._relayout(n, width)
        return GLib.SOURCE_CONTINUE

    def _relayout(self, n: int, width: int):
        self._dirty = False
        self._n, self._width = n, width
        for col in self.cols:
            child = col.get_first_child()
            while child is not None:
                nxt = child.get_next_sibling()
                col.remove(child)
                child = nxt
            super().remove(col)
        self.cols = []
        for __ in range(n):
            col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=self.gap, valign=Gtk.Align.START)
            self.cols.append(col)
            self.append(col)
        colw = max(1, (width - self.gap * (n - 1)) // n)
        heights = [0] * n
        for w in self.items:
            i = heights.index(min(heights))
            self.cols[i].append(w)
            heights[i] += w.measure(Gtk.Orientation.VERTICAL, colw)[1] + self.gap


# --------------------------------------------- las tarjetas, en una sola fila que se desplaza

class _LayoutFila(Gtk.LayoutManager):
    """Las tarjetas una junto a otra, todas con la misma altura (la de la más alta) y con un ancho fijo, para que la fila
    se desplace en horizontal en vez de apretarlas. Si sobra sitio, se reparte entre ellas hasta un ancho máximo."""

    def __init__(self, ancho: int, maximo: int, hueco: int):
        super().__init__()
        self.ancho, self.maximo, self.hueco = ancho, maximo, hueco

    def _visibles(self, caja):
        hijo, salida = caja.get_first_child(), []
        while hijo is not None:
            if hijo.get_visible():
                salida.append(hijo)
            hijo = hijo.get_next_sibling()
        return salida

    def _anchos(self, hijos):
        """El ancho de cada tarjeta: el de la fila, o su mínimo si es mayor (un nombre que no se parte)."""
        return [max(self.ancho, h.measure(Gtk.Orientation.HORIZONTAL, -1)[0]) for h in hijos]

    def do_measure(self, caja, orientacion, para):
        hijos = self._visibles(caja)
        anchos = self._anchos(hijos)
        if orientacion == Gtk.Orientation.HORIZONTAL:
            total = sum(anchos) + self.hueco * max(0, len(hijos) - 1)       # mínimo = natural: es lo que se desplaza
            return total, total, -1, -1
        minimo = natural = 0
        for h, ancho in zip(hijos, anchos):
            m, n, _b1, _b2 = h.measure(Gtk.Orientation.VERTICAL, ancho)
            minimo, natural = max(minimo, m), max(natural, n)
        return minimo, natural, -1, -1

    def do_allocate(self, caja, ancho, alto, linea_base):
        hijos = self._visibles(caja)
        if not hijos:
            return
        anchos = self._anchos(hijos)
        sobra = ancho - sum(anchos) - self.hueco * (len(hijos) - 1)
        if sobra > 0:
            anchos = [min(a + sobra // len(hijos), max(a, self.maximo)) for a in anchos]
        x = 0
        for h, a in zip(hijos, anchos):
            h.allocate(a, alto, -1, Gsk.Transform().translate(Graphene.Point().init(x, 0)))
            x += a + self.hueco


class FilaDeTarjetas(Gtk.Box):
    """Todas las tarjetas en una sola línea que se desplaza en horizontal, con una flecha a cada lado (la de un extremo
    se apaga cuando ya no hay más que ver). Así la zona de arriba ocupa lo que mide una tarjeta y el resto de la ventana
    queda para el panel de abajo. Al rehacer las tarjetas (se quitan y se ponen en el mismo momento, sin que se llegue a
    repartir una fila vacía) el desplazamiento se queda donde estaba, o en el final si ahora hay menos.

    Misma interfaz que Masonry para quien la usa: «items», «add» y «clear»."""

    ANCHO, MAXIMO, HUECO = 340, 460, 12

    def __init__(self):
        super().__init__(spacing=2, valign=Gtk.Align.START)
        self.items: list[Gtk.Widget] = []
        self.fila = Gtk.Box()
        self.fila.set_layout_manager(_LayoutFila(self.ANCHO, self.MAXIMO, self.HUECO))
        # sitio dentro del desplazamiento para la sombra de las tarjetas: lo que se sale de él se recorta
        self.fila.set_margin_top(10)
        self.fila.set_margin_bottom(22)
        self.fila.set_margin_start(6)
        self.fila.set_margin_end(6)
        self.desplazamiento = Gtk.ScrolledWindow(child=self.fila, hexpand=True, propagate_natural_height=True,
                                                 hscrollbar_policy=Gtk.PolicyType.EXTERNAL,
                                                 vscrollbar_policy=Gtk.PolicyType.NEVER)
        self.izquierda = self._flecha("go-previous-symbolic", _("Scroll left"), -1)
        self.derecha = self._flecha("go-next-symbolic", _("Scroll right"), 1)
        self.append(self.izquierda)
        self.append(self.desplazamiento)
        self.append(self.derecha)
        self._ajuste = self.desplazamiento.get_hadjustment()
        for senal in ("changed", "value-changed"):
            self._ajuste.connect(senal, self._poner_flechas)
        self._destino: float | None = None       # adonde va el desplazamiento si hay uno en marcha
        self._animacion = None
        self._poner_flechas()

    def _flecha(self, icono: str, ayuda: str, sentido: int) -> Gtk.Button:
        b = Gtk.Button(icon_name=icono, valign=Gtk.Align.CENTER, tooltip_text=ayuda)
        b.add_css_class("flecha")
        b.set_cursor_from_name("pointer")
        b.update_property([Gtk.AccessibleProperty.LABEL], [ayuda])
        b.connect("clicked", lambda *_: self.desplazar(sentido))
        return b

    # ----------------------------------------------------------- como Masonry
    def add(self, w: Gtk.Widget):
        self.items.append(w)
        self.fila.append(w)

    def clear(self):
        for w in self.items:
            self.fila.remove(w)
        self.items.clear()

    # ------------------------------------------------------------ desplazar
    def _tope(self) -> float:
        return max(0.0, self._ajuste.get_upper() - self._ajuste.get_page_size())

    def desplazar(self, sentido: int):
        """Una tarjeta hacia la izquierda (-1) o la derecha (1), con una transición suave."""
        en_marcha = self._animacion is not None and self._animacion.get_state() == Adw.AnimationState.PLAYING
        base = self._destino if en_marcha and self._destino is not None else self._ajuste.get_value()
        destino = min(max(base + sentido * (self.ANCHO + self.HUECO), 0.0), self._tope())
        self.ir_a(destino)

    def ir_a(self, destino: float):
        if self._animacion is not None:
            self._animacion.pause()
        self._destino = destino
        if not Gtk.Settings.get_default().get_property("gtk-enable-animations"):
            self._ajuste.set_value(destino)
            self._fin()
            return
        self._animacion = Adw.TimedAnimation.new(self, self._ajuste.get_value(), destino, 260,
                                                 Adw.CallbackAnimationTarget.new(self._ajuste.set_value))
        self._animacion.set_easing(Adw.Easing.EASE_OUT_CUBIC)
        self._animacion.connect("done", lambda *_: self._fin())
        self._animacion.play()

    def _fin(self):
        self._destino = None

    def _poner_flechas(self, *_):
        valor, tope = self._ajuste.get_value(), self._tope()
        self.izquierda.set_sensitive(valor > 1)
        self.derecha.set_sensitive(valor < tope - 1)


# ------------------------------------------------- cabecera, píldoras, barra inferior

class Cabecera(Gtk.Box):
    """Fila superior: emblema + marca + subtítulo ........ [botones]. El logo (emblema y marca) es solo de la ventana
    principal; las subventanas llevan en su lugar lo que son (el nombre del dispositivo). Los botones, a la derecha, son
    los de cada ventana."""

    def __init__(self, subtitulo: str, con_logo: bool = True):
        super().__init__(spacing=12, margin_start=20, margin_end=20, margin_top=14, margin_bottom=4)
        self.emblema = Gtk.Image(pixel_size=46) if con_logo else None
        txt = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER)
        if con_logo:
            self.append(self.emblema)
            txt.append(label("CONFUSB", "marca", wrap=False))
            self.sub = label(subtitulo, "marca-sub", wrap=False)
        else:
            self.sub = label(subtitulo, "titulo-subventana", wrap=False)
            self.sub.set_ellipsize(Pango.EllipsizeMode.END)
        txt.append(self.sub)
        self.texto = txt
        self.append(txt)
        self.append(Gtk.Box(hexpand=True))
        self.derecha = Gtk.Box(spacing=8, valign=Gtk.Align.CENTER)
        self.append(self.derecha)
        self.refrescar()

    def refrescar(self):
        if self.emblema is None:
            return
        tex = fondo.textura_svg("icono.svg", 184, AJUSTES.oscuro)
        if tex:
            self.emblema.set_from_paintable(tex)

    def boton(self, texto: str, al_pulsar: Callable[[], None], tip: str = "") -> Gtk.Button:
        b = boton(texto, tip=tip)
        b.set_cursor_from_name("pointer")
        b.connect("clicked", lambda *_: al_pulsar())
        self.derecha.append(b)
        return b

    def poner_info(self, widget: Gtk.Widget):
        """Algo a la derecha del emblema y la marca (el aviso de administrador y los datos del equipo)."""
        widget.set_margin_start(26)
        self.insert_child_after(widget, self.texto)


class InfoSistema(Gtk.Box):
    """Junto al emblema, en tres líneas: si se ejecuta como administrador (y, si no, que conviene y un botón para
    reabrirlo como tal), el procesador y la RAM usada/total. La RAM se pone al día mientras la ventana se ve; lo
    demás se lee una vez."""

    def __init__(self, al_reabrir: Callable[[], None] | None = None):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=1, valign=Gtk.Align.CENTER)
        self.aviso = None
        self.boton = None
        if sistema.es_administrador():
            self.append(label("✔  " + _("Running as administrator"), "admin-ok", wrap=False))
        elif sandbox.en_flatpak():
            pass                     # un sandbox no puede reabrirse como administrador: no se avisa de lo que no se arregla
        else:
            self.aviso = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
            fila = Gtk.Box(spacing=10)
            insignia = label("⚠  " + _("Not running as administrator"), "aviso-admin", wrap=False)
            insignia.set_ellipsize(Pango.EllipsizeMode.END)      # en una ventana estrecha se acorta, no la ensancha
            fila.append(insignia)
            if al_reabrir is not None:
                self.boton = Gtk.Button(label=_("Reopen as administrator"), valign=Gtk.Align.CENTER,
                                        css_classes=["boton-admin"], has_frame=False)
                self.boton.set_cursor_from_name("pointer")
                self.boton.set_tooltip_text(_("Closes this window and opens confusb again with administrator rights. "
                                              "You may be asked for your password."))
                self.boton.connect("clicked", lambda *_: al_reabrir())
                fila.append(self.boton)
            self.aviso.append(fila)
            self.aviso.append(label(_("It is advisable to run it as administrator: more data can be read."),
                                    "marca-sub"))
            self.aviso.set_tooltip_text(_("Without administrator rights some data cannot be read, such as the full "
                                          "output of lsusb -v (all the USB descriptors of each device). To read it, "
                                          "start confusb as administrator (for example with sudo from a terminal)."))
            self.append(self.aviso)
        equipo = Gtk.Box(spacing=6)
        self.procesador = label(sistema.procesador(), "marca-sub", wrap=False)
        self.procesador.set_ellipsize(Pango.EllipsizeMode.END)
        self.procesador.set_visible(bool(self.procesador.get_text()))
        self.punto = label("·", "marca-sub", wrap=False)
        self.ram = label("", "marca-sub", wrap=False)
        for w in (self.procesador, self.punto, self.ram):
            equipo.append(w)
        self.append(equipo)
        self._temporizador = 0
        self.actualizar()
        self.connect("map", lambda *_: self._empezar())
        self.connect("unmap", lambda *_: self._parar())

    def actualizar(self) -> bool:
        usada, total = sistema.memoria()
        self.ram.set_visible(total > 0)
        if total > 0:
            self.ram.set_text(f"RAM {_tam(usada)} / {_tam(total)}")
        self.punto.set_visible(self.ram.get_visible() and self.procesador.get_visible())
        return True

    def esperando(self, si: bool):
        """Mientras se espera a que el usuario autorice (o no) la reapertura, el botón no se puede volver a pulsar."""
        if self.boton is not None:
            self.boton.set_sensitive(not si)

    def _empezar(self):
        if not self._temporizador:
            self.actualizar()
            self._temporizador = GLib.timeout_add_seconds(2, self.actualizar)

    def _parar(self):
        if self._temporizador:
            GLib.source_remove(self._temporizador)
            self._temporizador = 0


def _tam(n: int) -> str:
    """«6.8 GiB»: bytes en unidades binarias, como las enseña la RAM el resto del sistema."""
    return GLib.format_size_full(n, GLib.FormatSizeFlags.IEC_UNITS)


def pastillas(opciones: list[tuple[str, str]], al_elegir: Callable[[str], None]) -> Gtk.Box:
    """Navegación en botones (el elegido se rellena de acento; los demás son botones normales, sin color)."""
    box = Gtk.Box(spacing=0)
    box.add_css_class("pastillas")
    botones, primero = [], None
    for oid, nombre in opciones:
        b = Gtk.ToggleButton(label=nombre)
        b.add_css_class("pastilla")
        b.set_cursor_from_name("pointer")
        if primero is None:
            primero = b
        else:
            b.set_group(primero)
        botones.append((oid, b))
        box.append(b)
    botones[0][1].set_active(True)
    for oid, b in botones:
        b.connect("toggled", lambda btn, i=oid: btn.get_active() and al_elegir(i))
    return box


class BarraEstado(Gtk.Box):
    """Barra inferior (como la de noticias de Contabilizando): etiqueta de color, texto y avisos."""

    def __init__(self, etiqueta: str = "USB"):
        super().__init__(spacing=12)
        self.add_css_class("barra-estado")
        self.append(Gtk.Label(label=etiqueta, css_classes=["barra-etiqueta"]))
        self.izq = label("", wrap=False)
        self.append(self.izq)
        self.append(Gtk.Box(hexpand=True))
        self.avisos = Gtk.Box(spacing=6, visible=False)
        self.icono_aviso = Gtk.Image(icon_name="dialog-information-symbolic", pixel_size=14)
        self.texto_aviso = label("", wrap=False)
        cerrar = Gtk.Button(icon_name="window-close-symbolic", tooltip_text=_("Close the notice"))
        cerrar.add_css_class("cerrar")
        cerrar.connect("clicked", lambda *_: self.avisos.set_visible(False))
        for w in (self.icono_aviso, self.texto_aviso, cerrar):
            self.avisos.append(w)
        self.append(self.avisos)
        self.derecha = Gtk.Box(spacing=6, margin_end=12, valign=Gtk.Align.CENTER)
        self.append(self.derecha)
        self._n = 0

    def poner(self, texto: str):
        self.izq.set_label(texto)

    def aviso(self, texto: str, grave: bool = False):
        self._n += 1
        n = self._n
        self.texto_aviso.set_label(texto)
        self.icono_aviso.set_from_icon_name("dialog-warning-symbolic" if grave else "dialog-information-symbolic")
        (self.avisos.add_css_class if grave else self.avisos.remove_css_class)("aviso-grave")
        self.avisos.set_visible(True)
        GLib.timeout_add_seconds(10, lambda: (self.avisos.set_visible(False) if n == self._n else None) and False)


# ------------------------------------------------------- cristal difuminado

class CapaDifuminada(Gtk.Widget):
    """Contenedor de un solo hijo (el panel de cristal) que, antes de pintarlo, dibuja detrás la captura
    desenfocada de la ventana, recortada a las esquinas del panel y alineada con la ventana: GNOME no difumina
    lo que hay detrás de una ventana, así que se imita (como en Contabilizando).

    Mide y se coloca igual que su hijo, sin relleno propio: así el difuminado cubre exactamente el panel, y el
    panel (que dibuja su propio fondo translúcido con CSS) siempre ocupa lo que necesita su contenido."""

    RADIO = 14   # el mismo border-radius que «.cristal» en estilo.css

    def __init__(self, anfitrion: Gtk.Widget):
        super().__init__()
        self.set_layout_manager(Gtk.BinLayout())
        self.anfitrion = anfitrion
        self.hijo = None
        self.tex = None
        self.tw = self.th = 0

    def poner(self, hijo: Gtk.Widget):
        self.hijo = hijo
        hijo.set_parent(self)

    def do_dispose(self):
        if self.hijo is not None:
            self.hijo.unparent()
            self.hijo = None
        Gtk.Widget.do_dispose(self)

    def capturar(self, radio: float = 18):
        w, h = self.anfitrion.get_width(), self.anfitrion.get_height()
        native = self.anfitrion.get_native()
        if w <= 0 or h <= 0 or native is None:
            return
        try:
            paintable = Gtk.WidgetPaintable.new(self.anfitrion)
            snap = Gtk.Snapshot()
            snap.push_blur(radio)
            paintable.snapshot(snap, w, h)
            snap.pop()
            self.tex = native.get_renderer().render_texture(snap.to_node(), Graphene.Rect().init(0, 0, w, h))
            self.tw, self.th = w, h
        except Exception:  # noqa: BLE001  (sin difuminado: solo queda el cristal translúcido)
            self.tex = None
        self.queue_draw()

    def do_snapshot(self, snapshot):
        if self.tex is not None:
            ok, p = self.compute_point(self.anfitrion, Graphene.Point().init(0, 0))
            if ok:
                caja = Graphene.Rect().init(0, 0, self.get_width(), self.get_height())
                esquinas = Gsk.RoundedRect()
                esquinas.init_from_rect(caja, self.RADIO)
                snapshot.push_rounded_clip(esquinas)
                snapshot.translate(Graphene.Point().init(-p.x, -p.y))
                snapshot.append_texture(self.tex, Graphene.Rect().init(0, 0, self.tw, self.th))
                snapshot.pop()      # con él se deshace también el desplazamiento
        if self.hijo is not None:
            self.snapshot_child(self.hijo, snapshot)


HUECO_PANEL = 16   # lo que «.cristal» tiene de relleno lateral de menos (estilo.css) y lleva el contenido de margen


class CristalDialogo(Gtk.Box):
    """Subventana de cristal difuminado, dibujada sobre la ventana principal. Con `derecha` flota a la
    derecha (para ver cambiar lo de al lado); si es `modal`, un clic fuera la cierra.

    Estructura: título, contenido (`self.cuerpo`, donde las subclases añaden sus controles; se desplaza si la
    ventana es baja) y fila de botones, que quedan siempre a la vista."""

    def __init__(self, anfitrion: Gtk.Widget, titulo: str, al_cerrar: Callable[[], None],
                 derecha: bool = False, modal: bool = False):
        # Modal: una capa a pantalla completa (un clic fuera cierra). No modal: el propio diálogo ocupa solo
        # el sitio de su panel, así el resto de la ventana sigue recibiendo clics y se ve cambiar al momento.
        # (No vale una capa a pantalla completa con can_target=False: eso deja también sin clics a su contenido.)
        if modal:
            super().__init__(halign=Gtk.Align.FILL, valign=Gtk.Align.FILL, hexpand=True, vexpand=True)
        else:
            super().__init__(halign=Gtk.Align.END if derecha else Gtk.Align.CENTER, valign=Gtk.Align.CENTER,
                             margin_end=24 if derecha else 0)
        self.al_cerrar = al_cerrar
        self.anfitrion = anfitrion
        if modal:
            # Un clic fuera del panel cierra. Se mira dónde cae en vez de «reclamar» el clic dentro del panel:
            # reclamarlo cancelaba el «clicked» de los botones del propio diálogo (el de «Cerrar» no respondía).
            clic = Gtk.GestureClick()
            clic.connect("pressed", lambda _g, _n, x, y: self.pick(x, y, Gtk.PickFlags.DEFAULT) is self and al_cerrar())
            self.add_controller(clic)

        self.capa = CapaDifuminada(anfitrion)
        if modal:
            self.capa.set_hexpand(True)     # que la caja de la capa le dé todo el ancho y lo centre
            self.capa.set_halign(Gtk.Align.CENTER)
            self.capa.set_valign(Gtk.Align.CENTER)
        self.panel = pila()                 # el cristal: fondo translúcido, borde y relleno (CSS «.cristal»)
        self.panel.add_css_class("cristal")
        cabecera = label(titulo, "section")
        cabecera.set_margin_start(HUECO_PANEL)
        self.panel.append(cabecera)
        self.cuerpo = pila()
        # La barra (superpuesta) se dibuja en el borde del ScrolledWindow: para que no caiga sobre los controles
        # («80 %», los desplegables) el panel casi no tiene relleno lateral y ese espacio es margen del contenido,
        # del título y de los botones. Así todo se ve igual que con relleno, pero la barra tiene su hueco.
        self.cuerpo.set_margin_start(HUECO_PANEL)
        self.cuerpo.set_margin_end(HUECO_PANEL)
        self.desplazable = Gtk.ScrolledWindow(child=self.cuerpo, hscrollbar_policy=Gtk.PolicyType.NEVER,
                                              propagate_natural_height=True, min_content_height=60)
        self.panel.append(self.desplazable)
        self.capa.poner(self.panel)
        self.append(self.capa)
        self._alto = 0
        self.add_tick_callback(self._ajustar_alto)

    def _ajustar_alto(self, *_):
        """El contenido no puede ser más alto que la ventana (menos el título, los botones y los márgenes)."""
        alto = max(120, self.anfitrion.get_height() - 190)
        if alto != self._alto:
            self._alto = alto
            self.desplazable.set_max_content_height(alto)
        return GLib.SOURCE_CONTINUE

    def anadir_botones(self, botones: list[tuple[str, Callable[[], None]]]) -> Gtk.Box:
        """La fila de botones de abajo (devuelve la fila, por si hay que quitarla y poner otra)."""
        fila = Gtk.Box(spacing=8, halign=Gtk.Align.END, margin_top=2, margin_end=HUECO_PANEL)
        for texto, fn in botones:
            b = boton(texto)
            b.connect("clicked", lambda *_, f=fn: f())
            fila.append(b)
        self.panel.append(fila)
        return fila

    def refrescar_fondo(self):
        self.capa.capturar()


def _con_valor(titulo: str, minimo: int, maximo: int, actual: int, sufijo: str,
               al_cambiar: Callable[[int], None]) -> Gtk.Box:
    caja = pila(4)
    fila = Gtk.Box()
    fila.append(label(titulo, wrap=False))
    fila.append(Gtk.Box(hexpand=True))
    salida = label(f"{actual}{sufijo}", "dim", wrap=False, xalign=1.0)
    fila.append(salida)
    caja.append(fila)
    esc = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, minimo, maximo, 1)
    esc.set_draw_value(False)
    esc.set_value(actual)

    def cambia(s):
        v = int(round(s.get_value()))
        salida.set_label(f"{v}{sufijo}")
        al_cambiar(v)
    esc.connect("value-changed", cambia)
    caja.append(esc)
    return caja


class InterfazDialogo(CristalDialogo):
    """«🎨 Configuración»: los ajustes de aspecto de Contabilizando y qué hacer al conectar un dispositivo.
    Los cambios se ven al momento."""

    def __init__(self, anfitrion, al_cerrar):
        super().__init__(anfitrion, "🎨  " + _("Settings"), al_cerrar, derecha=True)
        self.cuerpo.set_size_request(380, -1)
        self._ignorar = False
        c = self.cuerpo
        c.append(rubrica(_("Cards")))
        self.opacidad = _con_valor(_("Card opacity"), 20, 100, AJUSTES.opacidad, " %",
                                   lambda v: AJUSTES.cambiar(opacidad=v))
        c.append(self.opacidad)
        self.esquinas = _con_valor(_("Corners"), 0, 24, AJUSTES.esquinas, " px",
                                   lambda v: AJUSTES.cambiar(esquinas=v))
        c.append(self.esquinas)
        self.cristal = Gtk.CheckButton(label=_("Glass effect (the cards show the blurred background)"),
                                       active=AJUSTES.cristal)
        self.cristal.connect("toggled", self._al_elegir_cristal)
        c.append(self.cristal)
        self.desenfoque = _con_valor(_("Blur"), 2, 40, AJUSTES.cristal_desenfoque, " px",
                                     lambda v: AJUSTES.cambiar(cristal_desenfoque=v))
        self.desenfoque.set_sensitive(AJUSTES.cristal)
        c.append(self.desenfoque)

        fila = Gtk.Box(spacing=12)
        fila.append(label(_("Title color"), wrap=False))
        fila.append(Gtk.Box(hexpand=True))
        claves = list(COLORES)
        self.colores = Gtk.DropDown.new_from_strings([_(COLORES[k][0]) for k in claves])
        self.colores.set_selected(claves.index(AJUSTES.titulo))
        self.colores.connect("notify::selected", lambda d, *_: not self._ignorar and
                             AJUSTES.cambiar(titulo=claves[d.get_selected()]))
        fila.append(self.colores)
        c.append(fila)

        c.append(label(_("Frame"), wrap=False))
        self.marcos = self._radios(MARCOS, AJUSTES.marco, lambda k: AJUSTES.cambiar(marco=k), c)
        self.sombra = Gtk.CheckButton(label=_("Shadow under the cards"), active=AJUSTES.sombra)
        self.sombra.connect("toggled", lambda w: not self._ignorar and AJUSTES.cambiar(sombra=w.get_active()))
        c.append(self.sombra)
        self.pie = Gtk.CheckButton(label=_("Show «View information →» on the cards"), active=AJUSTES.pie)
        self.pie.connect("toggled", lambda w: not self._ignorar and AJUSTES.cambiar(pie=w.get_active()))
        c.append(self.pie)
        self.actividad = Gtk.CheckButton(label=_("Show the device activity graph"), active=AJUSTES.actividad)
        self.actividad.connect("toggled", lambda w: not self._ignorar and AJUSTES.cambiar(actividad=w.get_active()))
        c.append(self.actividad)
        self.puertos = Gtk.CheckButton(label=_("Show the free USB ports"), active=AJUSTES.puertos)
        self.puertos.connect("toggled", lambda w: not self._ignorar and AJUSTES.cambiar(puertos=w.get_active()))
        c.append(self.puertos)

        c.append(rubrica(_("Main window background")))
        self.fondos = self._radios(FONDOS, AJUSTES.fondo, self._al_elegir_fondo, c)
        fila_color = Gtk.Box(spacing=12)
        fila_color.append(label(_("Background color"), wrap=False))
        fila_color.append(Gtk.Box(hexpand=True))
        self.color_fondo = Gtk.ColorDialogButton(dialog=Gtk.ColorDialog(with_alpha=False, title=_("Background color")))
        self._poner_color(AJUSTES.color_fondo)
        self.color_fondo.set_sensitive(AJUSTES.fondo == "color")
        self.color_fondo.connect("notify::rgba", self._al_cambiar_color)
        fila_color.append(self.color_fondo)
        c.append(fila_color)

        c.append(rubrica(_("When a device is connected")))
        self.al_conectar = self._radios(AL_CONECTAR, AJUSTES.al_conectar, lambda k: AJUSTES.cambiar(al_conectar=k), c)
        self.solo_nuevos = Gtk.CheckButton(label=_("Only for devices not seen before"), active=AJUSTES.solo_nuevos)
        self.solo_nuevos.connect("toggled", lambda w: not self._ignorar and AJUSTES.cambiar(solo_nuevos=w.get_active()))
        c.append(self.solo_nuevos)
        self.almacenamiento = Gtk.CheckButton(label=_("Open storage drives with the default application"),
                                              active=AJUSTES.abrir_almacenamiento)
        self.almacenamiento.connect("toggled", lambda w: not self._ignorar and
                                    AJUSTES.cambiar(abrir_almacenamiento=w.get_active()))
        if not sandbox.en_flatpak():        # en el sandbox no se ven los montajes del sistema: no hay qué abrir
            c.append(self.almacenamiento)
        self.camara_auto = Gtk.CheckButton(label=_("Check cameras and fix them when they do not work"),
                                           active=AJUSTES.camara_auto,
                                           tooltip_text=_("When the session starts and when a camera is connected. "
                                                          "It may restart WirePlumber, which interrupts the sound "
                                                          "for about a second"))
        self.camara_auto.connect("toggled", lambda w: not self._ignorar and AJUSTES.cambiar(camara_auto=w.get_active()))
        c.append(self.camara_auto)
        olvidar = boton(_("Forget known devices"), tip=_("The next time they are connected they will count as new"))
        olvidar.set_halign(Gtk.Align.START)
        olvidar.connect("clicked", self._olvidar)
        c.append(olvidar)

        if not sandbox.en_flatpak():         # el acceso web es un servicio de sistema, para servidores: no cabe en un sandbox
            c.append(rubrica(_("Web access (for servers)")))
            self._seccion_web(c)

        self.anadir_botones([(_("Reset"), self._restablecer), (_("Close"), al_cerrar)])

    # ---- acceso web (confusb-web.service): lo cambia un administrador, así que cada cambio pide permisos
    def _seccion_web(self, c: Gtk.Box):
        self.web = webconf.Configuracion()
        self.web_instalado = webconf.servicio_instalado()
        self.web_activar = Gtk.CheckButton(
            label=_("Allow access from a web browser"), active=self.web.habilitado,
            tooltip_text=_("Needs administrator rights. The browser always asks for a password that only an "
                           "administrator can read."))
        self.web_activar.connect("toggled", lambda w: not self._ignorar and self._cambiar_web(
            ["enable" if w.get_active() else "disable", "--lang", AJUSTES.idioma_efectivo]))
        self.web_acciones = Gtk.CheckButton(label=_("Let the browser install what confusb suggests"),
                                            active=self.web.acciones)
        self.web_acciones.connect("toggled", lambda w: not self._ignorar and self._cambiar_web(
            ["actions-on" if w.get_active() else "actions-off"]))
        self.web_enlace = boton(_("Copy access link"),
                                tip=_("Copies the address with the password. It asks for administrator rights."))
        self.web_enlace.set_halign(Gtk.Align.START)
        self.web_enlace.connect("clicked", self._copiar_enlace_web)
        self.web_estado = label("", "dim")
        self.web_red = label("", "dim")       # solo si escucha en la red: el puerto que hay que abrir en el cortafuegos
        for w in (self.web_activar, self.web_acciones, self.web_enlace, self.web_estado, self.web_red):
            c.append(w)
        self._pintar_web()

    def _pintar_web(self, texto: str = ""):
        """Pone los controles como está la configuración (que cualquiera puede leer) y el texto de estado."""
        self.web.cargar()
        usable = self.web_instalado
        self._ignorar = True
        self.web_activar.set_active(self.web.habilitado)
        self.web_acciones.set_active(self.web.acciones)
        self._ignorar = False
        self.web_activar.set_sensitive(usable)
        self.web_acciones.set_sensitive(usable and self.web.habilitado)
        self.web_enlace.set_sensitive(usable and self.web.habilitado)
        if not texto:
            if not usable:
                texto = _("The confusb-web service is not installed.")
            elif self.web.habilitado:
                texto = _("Web access is on: {url}").format(url=self.web.url())
            else:
                texto = _("Web access is off.")
        self.web_estado.set_label(texto)
        en_red = usable and self.web.habilitado and not self.web.local
        self.web_red.set_visible(en_red)
        self.web_red.set_label(_("It listens on the network: if this server has a firewall, the administrator has to open "
                                 "port {port}/tcp by hand, only for your local network. confusb does not change "
                                 "firewalls because they are delicate.").format(port=self.web.puerto) if en_red else "")

    def _web_ocupado(self):
        for w in (self.web_activar, self.web_acciones, self.web_enlace):
            w.set_sensitive(False)
        self.web_estado.set_label(_("Working…"))

    def _cambiar_web(self, argumentos: list[str]):
        self._web_ocupado()

        def hecho(res):
            self._pintar_web(self._error_web(res))

        in_thread(lambda: elevar.ejecutar_web(argumentos), hecho)

    @staticmethod
    def _error_web(res) -> str:
        """El texto de lo que ha fallado, o «» si todo ha ido bien."""
        if isinstance(res, Exception):
            return _("Error: {error}").format(error=res)
        if res is None:
            return _("Administrator rights cannot be requested from here: run «sudo confusb --web enable» in a "
                     "terminal.")
        codigo, _salida, errores = res
        return "" if codigo == 0 else _("Error: {error}").format(error=errores or codigo)

    def _copiar_enlace_web(self, _boton):
        self._web_ocupado()

        def hecho(res):
            error = self._error_web(res)
            if not error:
                self.get_display().get_clipboard().set(res[1])
                error = _("Access link copied.")
            self._pintar_web(error)

        in_thread(lambda: elevar.ejecutar_web(["url"]), hecho)

    @staticmethod
    def _radios(opciones: dict, actual: str, al_elegir, destino: Gtk.Box) -> dict[str, Gtk.CheckButton]:
        radios, primero = {}, None
        for k, nombre in opciones.items():
            r = Gtk.CheckButton(label=_(nombre))
            if primero is None:
                primero = r
            else:
                r.set_group(primero)
            radios[k] = r
            destino.append(r)
        radios[actual].set_active(True)
        for k, r in radios.items():
            r.connect("toggled", lambda w, i=k: w.get_active() and al_elegir(i))
        return radios

    def _al_elegir_cristal(self, w):
        if self._ignorar:
            return
        AJUSTES.cambiar(cristal=w.get_active())
        self.desenfoque.set_sensitive(w.get_active())

    def _poner_color(self, hexa: str):
        rgba = Gdk.RGBA()
        rgba.parse(hexa)
        self.color_fondo.set_rgba(rgba)

    def _al_elegir_fondo(self, clave: str):
        AJUSTES.cambiar(fondo=clave)
        self.color_fondo.set_sensitive(clave == "color")

    def _al_cambiar_color(self, boton_, *_):
        if self._ignorar:
            return
        c = boton_.get_rgba()
        AJUSTES.cambiar(color_fondo="#%02x%02x%02x" % (round(c.red * 255), round(c.green * 255), round(c.blue * 255)))

    @staticmethod
    def _olvidar(boton_):
        conexion.REGISTRO.olvidar()
        boton_.set_sensitive(False)

    def _restablecer(self):
        AJUSTES.restablecer()
        self._ignorar = True
        self.solo_nuevos.set_active(DEFECTOS["solo_nuevos"])
        self.almacenamiento.set_active(DEFECTOS["abrir_almacenamiento"])
        self.camara_auto.set_active(DEFECTOS["camara_auto"])
        self.colores.set_selected(list(COLORES).index(DEFECTOS["titulo"]))
        self.sombra.set_active(DEFECTOS["sombra"])
        self.pie.set_active(DEFECTOS["pie"])
        self.actividad.set_active(DEFECTOS["actividad"])
        self.puertos.set_active(DEFECTOS["puertos"])
        self.cristal.set_active(DEFECTOS["cristal"])
        self.desenfoque.set_sensitive(DEFECTOS["cristal"])
        for caja, clave in ((self.opacidad, "opacidad"), (self.esquinas, "esquinas"),
                            (self.desenfoque, "cristal_desenfoque")):
            caja.get_last_child().set_value(DEFECTOS[clave])      # la escala; su texto se actualiza con ella
        self.marcos[DEFECTOS["marco"]].set_active(True)
        self.fondos[DEFECTOS["fondo"]].set_active(True)
        self._poner_color(DEFECTOS["color_fondo"])
        self.color_fondo.set_sensitive(DEFECTOS["fondo"] == "color")
        self.al_conectar[DEFECTOS["al_conectar"]].set_active(True)
        self._ignorar = False


class AcercaDeDialogo(CristalDialogo):
    def __init__(self, anfitrion, al_cerrar):
        super().__init__(anfitrion, _("About confusb"), al_cerrar, modal=True)
        tex = fondo.textura_svg("logo.svg", 480, AJUSTES.oscuro)
        if tex:
            img = Gtk.Image(pixel_size=240, halign=Gtk.Align.CENTER)
            img.set_from_paintable(tex)
            self.cuerpo.append(img)
        self.cuerpo.set_size_request(400, -1)
        self.cuerpo.append(label(_("Version {version}").format(version=__version__), "dim", xalign=0.5))
        desc = label(_("Notifies when a USB device is connected, shows its information and looks for its "
                       "driver and the applications to use it."), xalign=0.5)
        desc.set_justify(Gtk.Justification.CENTER)
        self.cuerpo.append(desc)
        self.cuerpo.append(label(_("License GPL-3.0-or-later"), "dim", xalign=0.5))
        enlace = Gtk.LinkButton.new_with_label(REPO_URL, _("Source code on GitHub"))
        enlace.set_halign(Gtk.Align.CENTER)
        self.cuerpo.append(enlace)
        self.anadir_botones([(_("Close"), al_cerrar)])
