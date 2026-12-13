# SPDX-License-Identifier: GPL-3.0-or-later
"""Ventanas de confusb, con la estructura de Contabilizando: fondo azul azabache con el logotipo de marca de
agua, cabecera con emblema y botones, navegación en píldoras, tarjetas y barra inferior.

  DevicesWindow  ventana principal (se abre maximizada): los dispositivos USB conectados.
  DeviceWindow   detalle de un dispositivo (sin maximizar), con botón para volver a la principal.
"""
from __future__ import annotations

import os
import shlex
import subprocess

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk  # noqa: E402

from . import (__version__, almacenamiento, camara, configuracion, elevar, fondo, funciones, jerarquia,  # noqa: E402
               kb, paquetes, puertos, resolver, sondas, usbinfo, vistaarbol, vistapuertos)
from .cristal import FuenteCristal  # noqa: E402
from .panelinferior import PanelInferior, reparto  # noqa: E402
from .ajustes import AJUSTES  # noqa: E402
from .i18n import N_, _  # noqa: E402
from .componentes import (HUECO, AcercaDeDialogo, BarraEstado, Cabecera, FilaDeTarjetas, InfoSistema,  # noqa: E402
                          InterfazDialogo, Masonry, SelectorIdioma, boton, bruto, datos, desplazable, estado, icono,
                          in_thread, label, pastillas, pila, rubrica, run_capture, tarjeta)
from .usbinfo import CLASS_NAMES, DeviceInfo, class_name  # noqa: E402


# Lo que no se puede ver desde USB (ver funciones.py): se dice en la tarjeta de un hub que lleva cosas dentro
NOTA_VIDEO = N_("The video outputs of a dock (HDMI, DisplayPort, VGA…) may not show up here: when they work through "
                "the USB-C cable the graphics card handles them, and the DisplayLink ones are created by their own "
                "driver. Look for them in Settings → Displays.")


def titulo_ventana(texto: str) -> str:
    """El título de una ventana: «confusb 0.2.10 · …», para ver de un vistazo qué versión es."""
    return f"confusb {__version__} · {texto}"


def emoji_de(info: DeviceInfo) -> str:
    n = f"{info.product} {info.vendor}".lower()
    c = info.classes
    if "mouse" in n or "ratón" in n:
        return "🖱️"
    if "keyboard" in n or "teclado" in n:
        return "⌨️"
    if sondas.es_mtp(info) or sondas.tiene_adb(info):      # teléfonos y tabletas (MTP o ADB)
        return "📱"
    for clase, e in ((0x0B, "💳"), (0x0E, "📷"), (0x08, "💾"), (0x07, "🖨️"), (0xE0, "📶"), (0x01, "🔊"),
                     (0x09, "🔀"), (0x03, "🕹️")):
        if clase in c:
            return e
    if info.vid in kb.CONTROLADOR_ESPECIAL or any(f.clave == "video" for f in info.funciones):
        return "🖥️"
    if any(f.clave == "red" for f in info.funciones):
        return "🌐"
    return "🔌"


# ------------------------------------------------------------------ base

class VentanaBase(Gtk.ApplicationWindow):
    """Estructura común: barra de título del sistema y, encima del fondo, cabecera + contenido + barra
    inferior. Los diálogos de cristal («Configuración», «Acerca de») flotan encima de todo. Las que no son la principal son
    subventanas: van siempre encima de ella, sin logo, y de una en una."""

    CON_FONDO = False        # solo la ventana principal lleva la imagen de fondo
    CON_LOGO = False         # y el logo de confusb (emblema y marca) en la cabecera

    def __init__(self, app, titulo: str, subtitulo: str, ancho: int, alto: int):
        AJUSTES.instalar()
        super().__init__(application=app, title=titulo, default_width=ancho, default_height=alto)
        self.add_css_class("confusb")
        if not self.CON_FONDO:
            self.add_css_class("secundaria")      # fondo liso, un poco más oscuro que el de la principal
        self.dialogo = None
        self._recaptura = 0

        # Barra de título del sistema, sin opciones; el doble clic maximiza/restaura.
        titulo_barra = Gtk.HeaderBar()
        titulo_barra.set_title_widget(Gtk.Label(label=titulo, css_classes=["title"]))
        self.set_titlebar(titulo_barra)
        dbl = Gtk.GestureClick(button=Gdk.BUTTON_PRIMARY, propagation_phase=Gtk.PropagationPhase.CAPTURE)
        dbl.connect("pressed", self._doble_clic, titulo_barra)
        titulo_barra.add_controller(dbl)

        self.fondo = Gtk.Picture(content_fit=Gtk.ContentFit.COVER, can_shrink=True, hexpand=True, vexpand=True)
        self.cabecera = Cabecera(subtitulo, con_logo=self.CON_LOGO)
        self.cuerpo = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, vexpand=True)   # entre cabecera y barra
        self.barra = BarraEstado()
        columna = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        for w in (self.cabecera, self.cuerpo, self.barra):
            columna.append(w)
        self.pagina = Gtk.Overlay(child=self.fondo)            # lo que se captura para el cristal difuminado
        self.pagina.add_overlay(columna)
        # Que el Overlay mida a su contenido: si no, la ventana se puede encoger por debajo de lo que necesita la
        # cabecera (unos 720 px) y todo se sale y se recorta por la derecha.
        self.pagina.set_measure_overlay(columna, True)
        self.exterior = Gtk.Overlay(child=self.pagina)
        self.toasts = Adw.ToastOverlay(child=self.exterior)
        self.set_child(self.toasts)

        self.cristal = FuenteCristal(self) if self.CON_FONDO else None    # el fondo desenfocado de las tarjetas de cristal
        AJUSTES.suscribir(self._al_ajustes)
        self.connect("close-request", self._al_cerrar)
        self._actualizar_fondo()

    # ---- botones de ajustes globales (solo en la ventana principal)
    def botones_comunes(self):
        self.cabecera.boton("🎨  " + _("Settings"), self.abrir_ajustes,
                            _("Look of the application and what to do when a device is connected"))
        self.cabecera.boton(_("About"), lambda: self.alternar_dialogo(AcercaDeDialogo))
        self.cabecera.derecha.append(SelectorIdioma(lambda codigo: self.get_application().cambiar_idioma(codigo)))

    def _al_cerrar(self, *_):
        AJUSTES.olvidar(self._al_ajustes)
        return False

    def _doble_clic(self, gesture, n_press, x, y, barra):
        if n_press != 2:
            return
        w = barra.pick(x, y, Gtk.PickFlags.DEFAULT)
        while w is not None and w is not barra:  # no actuar si cae sobre un botón
            if isinstance(w, Gtk.Button):
                return
            w = w.get_parent()
        gesture.set_state(Gtk.EventSequenceState.CLAIMED)
        self.unmaximize() if self.is_maximized() else self.maximize()

    # ---- ajustes en caliente
    def _actualizar_fondo(self):
        # La imagen de fondo es solo de la ventana principal. Sin ella (las demás ventanas, o con un color liso)
        # se ve el color de la ventana (CSS «window.confusb», de la paleta).
        con_imagen = self.CON_FONDO and AJUSTES.fondo != "color"
        self.fondo.set_paintable(fondo.textura(AJUSTES.oscuro) if con_imagen else None)

    def _al_ajustes(self):
        self._actualizar_fondo()
        if self.cristal is not None:
            self.cristal.invalidar()
        self.cabecera.refrescar()
        self.al_cambiar_ajustes()
        if self.dialogo is not None and not self._recaptura:   # el cristal vuelve a desenfocar lo de detrás
            self._recaptura = GLib.timeout_add(150, self._recapturar)

    def al_cambiar_ajustes(self):
        """Las ventanas lo redefinen (p. ej. mostrar u ocultar el pie de las tarjetas)."""

    def _recapturar(self):
        self._recaptura = 0
        if self.dialogo is not None:
            self.dialogo.refrescar_fondo()
        return False

    # ---- diálogos de cristal
    def abrir_ajustes(self):
        """«Configuración» (la cabecera lo abre y lo cierra)."""
        self.alternar_dialogo(InterfazDialogo)

    def alternar_dialogo(self, clase, **opciones):
        abierto = self.dialogo
        self.cerrar_dialogo()
        if abierto is not None and isinstance(abierto, clase):
            return
        self.dialogo = clase(self.pagina, self.cerrar_dialogo, **opciones)
        self.exterior.add_overlay(self.dialogo)
        GLib.timeout_add(60, lambda: (self.dialogo.refrescar_fondo() if self.dialogo else None) and False)

    def cerrar_dialogo(self):
        if self.dialogo is not None:
            self.exterior.remove_overlay(self.dialogo)
            self.dialogo = None


def subventana(ventana: Gtk.Window, principal: Gtk.Window | None):
    """Lo que tienen en común todas las subventanas (el detalle de un dispositivo, la salida de una orden): siempre encima
    de la que las abre, que no se puede tocar mientras tanto, y sin logo. De una en una lo cuida quien las abre."""
    if principal is not None:
        ventana.set_transient_for(principal)
        ventana.set_modal(True)


class OutputWindow(Gtk.Window):
    """La salida de una orden: una subventana más."""

    def __init__(self, parent, titulo: str, texto: str):
        AJUSTES.instalar()
        super().__init__(default_width=640, default_height=440, title=titulo, destroy_with_parent=True)
        subventana(self, parent)
        self.add_css_class("confusb")
        self.add_css_class("secundaria")      # el mismo fondo liso que las demás subventanas
        card = tarjeta(titulo)
        card.append(bruto(texto or _("(no output)"), 300))
        card.set_margin_top(12)
        card.set_margin_bottom(12)
        card.set_margin_start(12)
        card.set_margin_end(12)
        self.set_child(card)


# ------------------------------------------------------- ventana principal

class DevicesWindow(VentanaBase):
    """Lista de los dispositivos USB conectados (se abre maximizada). Se actualiza sola al conectar o
    desconectar; al pulsar un dispositivo se abre su detalle en otra ventana."""

    CON_FONDO = True
    CON_LOGO = True
    _ultima_lectura = None      # (dispositivos, puertos) de la última lectura, para rehacer las tarjetas sin volver a leer

    def __init__(self, app, al_abrir):
        super().__init__(app, titulo_ventana(_("Connected USB devices")), _("USB devices"), 1280, 800)
        self.maximize()
        self.al_abrir = al_abrir
        self.gen = 0
        self.pies: list[Gtk.Widget] = []

        self.cabecera.boton("🔄  " + _("Refresh"), self.refresh, _("Read the connected devices again"))
        self.botones_comunes()
        self.info_sistema = InfoSistema(self.reabrir_como_administrador)   # junto al emblema: administrador, CPU, RAM
        self.cabecera.poner_info(self.info_sistema)

        self.fila = FilaDeTarjetas()        # los dispositivos, en una sola línea que se desplaza (con flechas a los lados)
        self.fila.set_margin_start(14)
        self.fila.set_margin_end(14)
        self.caja_avisos = pila(0)          # tarjeta «Avisos»: lo que se ha ofrecido al conectar y sigue pendiente
        self.caja_avisos.set_margin_start(20)
        self.caja_avisos.set_margin_end(20)
        self.caja_avisos.set_margin_top(8)
        # abajo, fuera del desplazamiento: lengüetas contiguas y, debajo, la tarjeta elegida (la actividad de los
        # dispositivos en vivo o los puertos USB)
        self.panel = PanelInferior(emoji_de)
        self.caja_mejoras = pila(0)         # tarjeta «Podrían ir mejor conectados» (solo si hay algo que decir)
        self.caja_mejoras.set_margin_start(20)
        self.caja_mejoras.set_margin_end(20)
        self.caja_mejoras.set_margin_top(8)
        self.caja_mejoras.set_visible(False)
        contenido = pila(0)
        contenido.append(self.caja_avisos)
        contenido.append(self.caja_mejoras)
        contenido.append(self.fila)
        self.cuerpo.append(reparto(desplazable(contenido), self.panel))
        self.pintar_avisos()
        self.refresh()

    def reabrir_como_administrador(self):
        """Abre otro confusb con permisos de administrador y, cuando ya tiene ventana, cierra este. Si el usuario no
        autoriza (o falla), este sigue abierto y se avisa."""
        app = self.get_application()
        ajustes = os.path.join(GLib.get_user_config_dir(), "confusb", "ajustes.json")
        self.info_sistema.esperando(True)

        def no_se_pudo(codigo, texto):
            if texto:
                print(f"confusb: could not reopen as administrator (code {codigo}): {texto}", flush=True)
            self.info_sistema.esperando(False)
            self.toasts.add_toast(Adw.Toast(title=_("Could not reopen as administrator.")))
            return False

        if not elevar.lanzar(lambda: GLib.idle_add(app.quit), lambda c, t: GLib.idle_add(no_se_pudo, c, t), ajustes,
                             esquema="dark" if AJUSTES.oscuro else "light"):
            self.info_sistema.esperando(False)
            self.toasts.add_toast(Adw.Toast(title=_("pkexec is not installed, so administrator rights cannot be "
                                                    "requested from here. Start confusb with sudo from a terminal.")))

    def pintar_avisos(self):
        app = self.get_application()
        while (hijo := self.caja_avisos.get_first_child()) is not None:
            self.caja_avisos.remove(hijo)
        avisos = app.lista_avisos()
        self.caja_avisos.set_visible(bool(avisos))
        if not avisos:
            return
        c = tarjeta()
        cab = Gtk.Box(spacing=10)
        titulo = label(_("Notices"), "section")
        titulo.set_hexpand(True)
        cab.append(titulo)
        if len(avisos) > 1:
            todos = boton(_("Dismiss all"))
            todos.connect("clicked", lambda *_: app.descartar_avisos())
            cab.append(todos)
        c.append(cab)
        for a in avisos:
            fila = Gtk.Box(spacing=10)
            fila.append(icono("🔔"))
            txt = pila(2)
            txt.set_hexpand(True)
            txt.append(label(f"{a.titulo} · {a.usb_id}", "mod-name"))
            txt.append(label(_("Connected at {time}").format(time=a.hora), "dim"))
            fila.append(txt)
            ver = boton(_("View information"))
            ver.connect("clicked", lambda _b, p=a.path: app.al_detalle(p))
            descartar = boton(_("Dismiss"))
            descartar.connect("clicked", lambda _b, p=a.path: app.descartar_aviso(p))
            fila.append(ver)
            fila.append(descartar)
            c.append(fila)
        self.caja_avisos.append(c)

    def pintar(self, lista: list[DeviceInfo], lista_puertos: list):
        """Las tarjetas de los dispositivos, la de los puertos libres y los consejos, con lo último que se ha leído.
        Un puerto cuenta como físico en cuanto se ve algo enchufado en él (se apunta, y lo seguirá siendo al
        desenchufar); los que no se han usado nunca no se enseñan, ni se cuentan, ni se ofrecen. La ubicación (delante
        o detrás) es la que el usuario indicó o, si no, la del firmware. Lo que se sabe del puerto de un dispositivo va
        en la tarjeta de ese dispositivo; en la de puertos, solo los libres."""
        self._ultima_lectura = (lista, lista_puertos)
        lista_puertos = puertos.ajustar(lista_puertos, AJUSTES.aprender_puertos(lista_puertos))
        en = puertos.por_ocupante(lista_puertos)
        self.fila.clear()
        self.pies = []
        for nodo in jerarquia.construir(lista, jerarquia.gemelos(lista_puertos)):
            self.fila.add(self.tarjeta_dispositivo(nodo, en.get(os.path.basename(nodo.info.syspath))))
        if not lista:
            self.fila.add(tarjeta(_("No USB devices connected"),
                                  _("Connect one and it will appear here automatically.")))
        self.pintar_puertos(lista, lista_puertos)

    def pintar_puertos(self, lista: list[DeviceInfo], lista_puertos: list):
        """Las tarjetas «Podrían ir mejor conectados» y «Puertos USB libres» (con los puertos ya ajustados)."""
        while (hijo := self.caja_mejoras.get_first_child()) is not None:
            self.caja_mejoras.remove(hijo)
        mejoras = puertos.mejoras(lista, lista_puertos)
        if mejoras:
            self.caja_mejoras.append(vistapuertos.tarjeta_mejoras(mejoras))
        self.caja_mejoras.set_visible(bool(mejoras))
        tarjeta_puertos = None
        if any(p.usable for p in lista_puertos):
            tarjeta_puertos = vistapuertos.tarjeta_puertos(lista_puertos, self._cambiar_puerto)
        self.panel.poner_puertos(tarjeta_puertos)

    def _cambiar_puerto(self, clave: str, lugar: str):
        """El usuario ha elegido la «Ubicación» de un puerto: se guarda y se rehacen las tarjetas (cuando el clic ya ha
        terminado: el desplegable que lo ha lanzado se va a deshacer)."""
        AJUSTES.modificar_puertos(lambda d: puertos.situar(d, clave, lugar))
        if self._ultima_lectura is not None:
            GLib.idle_add(lambda: self.pintar(*self._ultima_lectura) and False)

    def al_cambiar_ajustes(self):
        for p in self.pies:
            p.set_visible(AJUSTES.pie)
        self.panel.refrescar()

    def refresh(self, aviso: str | None = None):
        self.gen += 1
        gen = self.gen
        if not self.fila.items:
            espera = tarjeta()
            fila = Gtk.Box(spacing=12, halign=Gtk.Align.CENTER)
            fila.append(Gtk.Spinner(spinning=True))
            fila.append(label(_("Reading devices…"), "dim", wrap=False))
            espera.append(fila)
            self.fila.add(espera)

        def trabajo():
            infos = [usbinfo.collect(p, with_lsusb=False) for p in usbinfo.list_usb_devices()]
            for i in infos:
                i.nivel_config = configuracion.nivel_rapido(i)
                i.funciones = funciones.funciones_de(i)
            try:
                lista_puertos = puertos.leer_puertos()
            except Exception:                      # los puertos son un añadido: si algo falla, la lista sigue
                lista_puertos = []
            return infos, lista_puertos

        def hecho(res):
            if gen != self.gen:
                return
            if isinstance(res, Exception):
                self.fila.clear()
                self.pies = []
                self.fila.add(tarjeta(_("Could not read the devices"), str(res)))
                self.barra.poner(_("Error reading the devices"))
                return
            res, lista_puertos = res
            lista = [i for i in res if i.vid != "1d6b"]  # sin los root hubs del kernel
            self.panel.poner(lista)
            self.pintar(lista, lista_puertos)    # lo que cuelga de un hub va dentro de la tarjeta del hub
            n = len(lista)
            self.barra.poner(_("Connected USB devices: {n}").format(n=n))
            if aviso:
                self.barra.aviso(aviso)

        in_thread(trabajo, hecho)

    @staticmethod
    def pulsado_dentro(c: Gtk.Widget):
        """Algo de dentro de la tarjeta ha recibido el clic (una fila del árbol, el desplegable de la ubicación): no es
        también un clic en la tarjeta, que abriría el dispositivo. La tarjeta mira esta marca, que se quita en cuanto
        acaba de repartirse el evento."""
        c.hijo_pulsado = True
        GLib.idle_add(lambda: setattr(c, "hijo_pulsado", False) or False)

    @staticmethod
    def clic_en_emergente(gesto: Gtk.Gesture, c: Gtk.Widget, x: float, y: float) -> bool:
        """¿Ha caído el clic en un menú emergente de la tarjeta (la lista del desplegable de la ubicación)? Esos clics
        también suben por la tarjeta, pero no son un clic en ella. Un gesto que los reclamara (para que la tarjeta no
        los vea) cancelaría la elección en la propia lista, así que se mira de dónde vienen: de otra superficie (un
        emergente tiene la suya) o, si el emergente está dentro de la ventana, de qué widget cae bajo el clic."""
        evento, nativo = gesto.get_current_event(), c.get_native()
        if evento is not None and nativo is not None and evento.get_surface() is not nativo.get_surface():
            return True
        w = c.pick(x, y, Gtk.PickFlags.DEFAULT)
        while w is not None and w is not c:
            if isinstance(w, (Gtk.Popover, Gtk.DropDown)):
                return True
            w = w.get_parent()
        return False

    def arbol_en_tarjeta(self, c: Gtk.Box, nodo: jerarquia.Nodo):
        """Debajo de los datos de un hub: cuántos puertos usa y lo que hay enchufado, en árbol."""
        c.append(label(_("Connected to this hub"), "section"))
        if nodo.hijos:
            c.append(label(vistaarbol.cuenta(nodo, nodo.info.n_puertos), "dim"))
            def abrir_hijo(ruta: str):
                self.pulsado_dentro(c)      # el clic en una fila no es también un clic en la tarjeta del hub
                self.al_abrir(ruta)

            c.append(vistaarbol.arbol(nodo, emoji_de, abrir_hijo))
        else:
            c.append(label(_("Nothing is connected to this hub."), "dim"))

    def tarjeta_dispositivo(self, nodo: jerarquia.Nodo, puerto: puertos.Puerto | None = None) -> Gtk.Widget:
        """Tarjeta de módulo: icono, nombre, VID:PID grande y «Ver información →». Toda ella es pulsable. Si se sabe en
        qué puerto está enchufado, lleva el tipo de puerto, la velocidad a la que funciona y dónde está (con la
        «Ubicación», que se puede elegir). La de un hub lleva dentro, en árbol, lo que hay enchufado en él."""
        info = nodo.info
        c = tarjeta(clase="modcard")
        cab = Gtk.Box(spacing=10)
        cab.append(icono(emoji_de(info)))
        nombre = label(info.title, "mod-name")
        nombre.set_hexpand(True)
        cab.append(nombre)
        if usbinfo.tiene_controlador(info):
            cab.append(estado("Has driver"))
        c.append(cab)
        c.append(label(info.vendor or _("Unknown manufacturer"), "dim"))
        c.append(label(info.usb_id, "mod-big", wrap=False))
        tipos = ", ".join(_(CLASS_NAMES[k]) if k in CLASS_NAMES else f"0x{k:02x}" for k in sorted(info.classes) if k != 0) or "—"
        filas = [(_("Type"), tipos)]
        if info.capacidad:
            filas.append((_("Capacity"), almacenamiento.formatear(info.capacidad)))
        nombre = os.path.basename(info.syspath)
        if nodo.gemelo:                                     # un hub USB 3 son dos hubs para el sistema: uno por bus
            nombre += " · " + os.path.basename(nodo.gemelo.syspath)
        filas += [(_("Port"), nombre), (_("Driver"), ", ".join(info.drivers) or _("none"))]
        if info.nivel_config:
            filas.append((_("Configuration"), _(configuracion.NIVELES[info.nivel_config])))
        c.append(datos(filas))
        if puerto is not None and puerto.usable:
            c.append(vistapuertos.bloque_puerto(puerto, self._cambiar_puerto))
        if info.is_hub:
            self.arbol_en_tarjeta(c, nodo)
        pie = label(_("View information →"), "mod-pie", wrap=False)
        pie.set_margin_top(4)
        pie.set_vexpand(True)               # las tarjetas de la fila miden todas lo mismo: el pie queda abajo
        pie.set_valign(Gtk.Align.END)
        pie.set_visible(AJUSTES.pie)
        self.pies.append(pie)
        c.append(pie)

        def pulsada(gesto, _n, x, y):
            if not getattr(c, "hijo_pulsado", False) and not self.clic_en_emergente(gesto, c, x, y):
                self.al_abrir(info.syspath)

        clic = Gtk.GestureClick()
        clic.connect("released", pulsada)
        c.add_controller(clic)
        c.set_cursor_from_name("pointer")
        return c


# ------------------------------------------------------- ventana de detalle

class DeviceWindow(VentanaBase):
    """Información completa del dispositivo y búsqueda de controladores y aplicaciones.
    Se abre sin maximizar; el botón «Volver» regresa a la ventana principal."""

    def __init__(self, app, info: DeviceInfo, principal: Gtk.Window | None = None):
        super().__init__(app, titulo_ventana(info.title), f"{info.title} · {info.usb_id}", 1100, 780)
        subventana(self, principal)
        self.salida: OutputWindow | None = None
        self.info = info
        self.disconnected = False
        self.gen = 0

        # ---- cabecera: solo lo propio de esta ventana, a la derecha y juntos (volver y copiar). «Configuración», «Acerca
        # de» y el idioma son globales: están en la ventana principal, y repetirlos aquí hacía parecer esta ventana
        # una copia de aquella.
        self.cabecera.boton("←  " + _("Back"), self.volver, _("Back to the list of devices"))
        self.cabecera.boton("📋  " + _("Copy"), self.copiar, _("Copy all the information to the clipboard"))

        # ---- páginas, con navegación en píldoras
        self.stack = Gtk.Stack(hexpand=True, vexpand=True, transition_type=Gtk.StackTransitionType.CROSSFADE)
        self.stack.add_named(desplazable(self._con_margenes(self.pagina_info())), "info")
        self.sw_box = Masonry()
        self.stack.add_named(desplazable(self._con_margenes(self.sw_box)), "sw")
        self.conf_box = Masonry()
        self.stack.add_named(desplazable(self._con_margenes(self.conf_box)), "conf")
        self.cuerpo.append(pastillas([("info", _("Information")), ("sw", _("Drivers and applications")),
                                      ("conf", _("Configuration"))], self.stack.set_visible_child_name))
        self.cuerpo.append(self.stack)

        # ---- barra inferior
        self.barra.poner(f"{info.usb_id} · {info.vendor or _('Unknown manufacturer')}")
        self.punto = Gtk.Box(valign=Gtk.Align.CENTER)
        self.punto.add_css_class("punto")
        self.punto.add_css_class("conectado")
        self.estado_texto = label(_("Connected"), wrap=False)
        self.barra.derecha.append(self.punto)
        self.barra.derecha.append(self.estado_texto)

        self.cargar_software()
        self.cargar_extra()
        self.cargar_configuracion()

    @staticmethod
    def _con_margenes(w: Gtk.Widget) -> Gtk.Widget:
        """Márgenes del contenido (no del ScrolledWindow): así su barra queda en el borde de la ventana, en el
        hueco entre ella y las tarjetas, y no encima de ellas."""
        w.set_margin_start(20)
        w.set_margin_end(20)
        w.set_margin_bottom(12)
        return w

    def mostrar_salida(self, titulo: str, texto: str):
        """La salida de una orden en su subventana: solo una a la vez, la nueva sustituye a la anterior."""
        if self.salida is not None:
            self.salida.close()
        ventana = self.salida = OutputWindow(self, titulo, texto)
        ventana.connect("close-request", lambda w: setattr(self, "salida", None) if self.salida is w else None)
        ventana.present()

    def volver(self):
        self.close()
        self.get_application().show_devices()

    def copiar(self):
        self.get_clipboard().set(self.info.as_text())
        self.toasts.add_toast(Adw.Toast(title=_("Information copied to the clipboard")))

    # ---------------------------------------------------------------- info
    def pagina_info(self) -> Gtk.Widget:
        info = self.info
        pagina = pila(12)
        cols = Masonry()

        cab = tarjeta()
        fila = Gtk.Box(spacing=12)
        fila.append(icono(emoji_de(info)))
        txt = pila(2)
        txt.set_hexpand(True)
        txt.append(label(info.title, "mod-name"))
        txt.append(label(f"{info.vendor or _('Unknown manufacturer')} · USB ID {info.usb_id}", "dim"))
        if info.capacidad:
            txt.append(label(f"{_('Capacity')}: {almacenamiento.formatear(info.capacidad)}", "dim"))
        self.cab_txt = txt          # las sondas añaden aquí el nombre real del aparato (p. ej. «OPPO A9 2020»)
        fila.append(txt)
        cab.append(fila)
        pagina.append(cab)
        pagina.append(cols)

        self.tarjetas_hub: list[Gtk.Widget] = []
        self.cols = cols
        self.pintar_funciones()

        for titulo, filas in info.sections:
            c = tarjeta(titulo)
            c.append(datos(filas))
            cols.add(c)

        if info.interfaces:
            c = tarjeta(_("Interfaces"), _("Each interface can have its own driver"))
            for i in info.interfaces:
                c.append(rubrica(_("Interface {number} · {label}").format(number=i.number, label=i.label or class_name(i.cls))))
                c.append(datos([
                    (_("Class"), class_name(i.cls)),
                    (_("Subclass / protocol"), f"0x{(i.subcls or 0):02x} / 0x{(i.proto or 0):02x}"),
                    (_("Bound driver"), i.driver or _("none")),
                    (_("Kernel modules"), ", ".join(i.modules) or _("none found")),
                    ("Modalias", i.modalias or "—"),
                    *[("Endpoint", e) for e in i.endpoints],
                ]))
            cols.add(c)

        if info.nodes:
            c = tarjeta(_("Nodes created in the system"))
            c.append(datos([(nodo, sub) for sub, nodo in info.nodes]))
            cols.add(c)

        c = tarjeta(_("Raw data"))
        ex = Gtk.Expander(label=_("udev properties ({n})").format(n=len(info.props)))
        ex.set_child(bruto("\n".join(f"{k}={v}" for k, v in sorted(info.props.items()))))
        c.append(ex)
        self.crudos_card = c        # las sondas añaden aquí sus textos largos
        self.cols = cols
        if info.lsusb:
            ex2 = Gtk.Expander(label=_("lsusb -v output (full USB descriptors)"))
            ex2.set_child(bruto(info.lsusb, 300))
            c.append(ex2)
        cols.add(c)
        return pagina

    # ------------------------------------------------------------------ hub
    def pintar_funciones(self):
        """Las tarjetas del principio: lo que ofrece el dispositivo (Ethernet, vídeo, audio…) y, si es un hub, lo que hay
        enchufado en él."""
        for t in self.tarjetas_hub:
            self.cols.remove_item(t)
        self.tarjetas_hub = []
        info = self.info
        if info.funciones:
            c = tarjeta(_("What this hub offers") if info.is_hub else _("What it offers"))
            # lo que una base USB-C o DisplayLink saca por vídeo no siempre se ve desde USB (ver funciones.py)
            sin_video = info.is_hub and not any(f.clave == "video" for f in info.funciones)
            c.append(vistaarbol.funciones(info.funciones, _(NOTA_VIDEO) if sin_video else ""))
            self.tarjetas_hub.append(c)
        if info.is_hub:
            nodo = jerarquia.arbol_de(info)
            c = tarjeta(_("Connected to this hub"))
            if nodo.hijos:
                c.append(label(vistaarbol.cuenta(nodo, info.n_puertos), "dim"))
                c.append(vistaarbol.arbol(nodo, emoji_de, self.get_application().open_device,
                                          con_funciones=not info.funciones))   # si hay tarjeta de funciones, ahí están
            else:
                c.append(label(_("Nothing is connected to this hub."), "dim"))
            self.tarjetas_hub.append(c)
        for n, t in enumerate(self.tarjetas_hub):
            self.cols.insert(t, n)

    def recargar_arbol(self):
        """Se ha conectado o desconectado algo: se vuelve a leer lo que cuelga del hub y se pintan de nuevo sus tarjetas."""
        if self.disconnected or not self.info.is_hub:
            return
        self.gen_hub = getattr(self, "gen_hub", 0) + 1
        gen = self.gen_hub

        def trabajo():
            info = usbinfo.collect(self.info.syspath, with_lsusb=False)
            return jerarquia.completar(info, puertos.leer_puertos())

        def hecho(res):
            if gen != self.gen_hub or isinstance(res, Exception) or self.disconnected:
                return False
            self.info.descendientes, self.info.gemelo, self.info.funciones = res.descendientes, res.gemelo, res.funciones
            self.pintar_funciones()
            return False

        in_thread(trabajo, hecho)

    # ------------------------------------------------------- configuración
    def cargar_configuracion(self):
        """¿Se puede configurar el dispositivo? Veredicto con sus razones, valores actuales y herramientas."""
        self.conf_box.clear()
        self.gen_conf = getattr(self, "gen_conf", 0) + 1
        gen = self.gen_conf
        espera = tarjeta()
        fila = Gtk.Box(spacing=12, halign=Gtk.Align.CENTER)
        fila.append(Gtk.Spinner(spinning=True))
        fila.append(label(_("Checking what can be configured…"), "dim", wrap=False))
        espera.append(fila)
        self.conf_box.add(espera)
        in_thread(lambda: configuracion.informe(self.info), lambda r: self.mostrar_configuracion(gen, espera, r))

    def mostrar_configuracion(self, gen: int, espera: Gtk.Widget, res):
        if gen != self.gen_conf:
            return False
        self.conf_box.remove_item(espera)
        if isinstance(res, Exception):
            print(f"confusb: configuration: {res}", flush=True)
            return False
        veredicto = tarjeta()
        cab = Gtk.Box(spacing=8)
        titulo = label(_("Can it be configured?"), "section")
        titulo.set_hexpand(True)
        cab.append(titulo)
        cab.append(estado(configuracion.NIVELES[res.nivel]))
        veredicto.append(cab)
        for _nivel, texto in res.evaluacion.razones:
            veredicto.append(label("• " + texto, "dim"))
        self.conf_box.add(veredicto)
        for grupo in res.grupos:
            c = tarjeta(grupo.title, grupo.subtitle)
            for item in grupo.items:
                c.append(self.fila_item(item))
            self.conf_box.add(c)
        return False

    # ------------------------------------------------- más información (sondas)
    def cargar_extra(self):
        """Pregunta al propio aparato lo que no está en sysfs (p. ej. por ADB: modelo, Android, batería…) y lo
        añade en tarjetas al principio de la página. Va en segundo plano: puede tardar unos segundos."""
        self.gen_extra = getattr(self, "gen_extra", 0) + 1
        gen = self.gen_extra
        self.leyendo = None
        if sondas.puede_tardar(self.info):
            self.leyendo = tarjeta()
            fila = Gtk.Box(spacing=12, halign=Gtk.Align.CENTER)
            fila.append(Gtk.Spinner(spinning=True))
            fila.append(label(_("Reading more information from the device…"), "dim", wrap=False))
            self.leyendo.append(fila)
            self.cols.insert(self.leyendo, 0)
        in_thread(lambda: sondas.completar(self.info), lambda r: self.mostrar_extra(gen, r))

    def mostrar_extra(self, gen: int, res):
        if gen != self.gen_extra:
            return False
        if self.leyendo is not None:
            self.cols.remove_item(self.leyendo)
            self.leyendo = None
        if isinstance(res, Exception):
            return False
        info = self.info
        if info.resumen:
            self.cab_txt.append(label(info.resumen, "dim"))
        posicion = 0
        if info.consejos:
            c = tarjeta(_("Tips"))
            for consejo in info.consejos:
                c.append(label(consejo, "dim"))
            self.cols.insert(c, posicion)
            posicion += 1
        for titulo, filas in info.extra:
            c = tarjeta(titulo)
            c.append(datos(filas))
            self.cols.insert(c, posicion)
            posicion += 1
        for titulo, texto in info.crudos:
            ex = Gtk.Expander(label=titulo)
            ex.set_child(bruto(texto, 300))
            self.crudos_card.append(ex)
        return False

    # ------------------------------------------------------------ software
    def cargar_software(self):
        self.sw_box.clear()
        self.gen += 1
        gen = self.gen

        self.buscando = tarjeta()
        fila = Gtk.Box(spacing=12, halign=Gtk.Align.CENTER)
        fila.append(Gtk.Spinner(spinning=True))
        fila.append(label(_("Looking for drivers and applications…"), "dim", wrap=False))
        self.buscando.append(fila)
        self.sw_box.add(self.buscando)
        self.tarjeta_camara = None
        if camara.es_camara(self.info):
            self.cargar_camara()

        def trabajo():
            resolver.resolve(self.info, lambda g: GLib.idle_add(self.anadir_grupo, g, gen))

        in_thread(trabajo, lambda _r: self.fin_busqueda(gen))

    # ------------------------------------------------------ comprobar la cámara
    def cargar_camara(self):
        """Comprueba que la cámara llega hasta las aplicaciones (camara.py) y, si no, ofrece arreglarlo. Va arriba de
        todo: es lo primero que hay que mirar cuando una cámara «detectada» no funciona."""
        self.gen_cam = getattr(self, "gen_cam", 0) + 1
        gen = self.gen_cam
        if getattr(self, "tarjeta_camara", None) is not None:
            self.sw_box.remove_item(self.tarjeta_camara)
        espera = tarjeta()
        fila = Gtk.Box(spacing=12, halign=Gtk.Align.CENTER)
        fila.append(Gtk.Spinner(spinning=True))
        fila.append(label(_("Checking that the camera reaches the applications…"), "dim", wrap=False))
        espera.append(fila)
        self.tarjeta_camara = espera
        self.sw_box.insert(espera, 0)
        in_thread(lambda: camara.diagnosticar(self.info), lambda r: self.mostrar_camara(gen, espera, r))

    def mostrar_camara(self, gen: int, espera: Gtk.Widget, res):
        if gen != self.gen_cam:
            return False
        self.sw_box.remove_item(espera)
        if isinstance(res, Exception):
            print(f"confusb: camera check: {res}", flush=True)
            self.tarjeta_camara = None
            return False
        c = tarjeta(_("Camera check"), _("Checks, step by step, that the camera reaches the applications"))
        resumen = {camara.OK: _("Everything is fine. If an application that was already open does not show the "
                                "camera, close it and open it again."),
                   camara.MAL: _("A problem was found. Use the button next to it to fix it."),
                   camara.DUDA: _("No problem was found, but some steps could not be checked.")}[res.estado]
        c.append(label(resumen, "dim"))
        for p in res.pruebas:
            acciones = []
            for clave in p.arreglos:
                a = camara.ARREGLOS[clave]
                acciones.append(resolver.Action(_(a.etiqueta), "reparar", clave, tooltip=_(a.ayuda) if a.ayuda else ""))
            if p.estado == camara.MAL and p.arreglos:
                acciones.append(resolver.Action(_("Check again"), "revisar", ""))
            c.append(self.fila_item(resolver.Item(p.titulo, p.detalle, camara.ESTADOS[p.estado], acciones)))
        if res.estado == camara.OK:
            volver = resolver.Item(_("Still not working?"), _("Try restarting WirePlumber. The sound is "
                                                              "interrupted for about a second."),
                                   actions=[resolver.Action(_(camara.ARREGLOS["wireplumber"].etiqueta), "reparar", "wireplumber"),
                                            resolver.Action(_("Check again"), "revisar", "")])
            c.append(self.fila_item(volver))
        self.tarjeta_camara = c
        self.sw_box.insert(c, 0)
        return False

    def fin_busqueda(self, gen: int):
        if gen == self.gen:
            self.sw_box.remove_item(self.buscando)

    def anadir_grupo(self, grupo: resolver.Group, gen: int):
        if gen != self.gen:  # resultado de una búsqueda anterior
            return False
        c = tarjeta(grupo.title, grupo.subtitle)
        for item in grupo.items:
            c.append(self.fila_item(item))
        self.sw_box.add(c, before_last=True)  # «buscando…» siempre queda al final
        return False

    def fila_item(self, item: resolver.Item) -> Gtk.Widget:
        caja = pila(HUECO)
        caja.add_css_class("caja")
        arriba = Gtk.Box(spacing=8)
        t = label(item.title, "mod-name")
        t.set_hexpand(True)
        arriba.append(t)
        if item.status:
            arriba.append(estado(item.status))
        caja.append(arriba)
        if item.desc:
            caja.append(label(item.desc, "dim", selectable=True))
        if item.actions:
            flow = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=6,
                               column_spacing=8, row_spacing=8, homogeneous=False)
            for act in map(resolver.adaptar_al_sandbox, item.actions):
                b = boton(act.label, enabled=act.enabled, tip=act.tooltip)
                b.connect("clicked", self.al_accionar, act)
                flow.append(b)
            caja.append(flow)
        return caja

    def al_accionar(self, btn: Gtk.Button, act: resolver.Action):
        k, p = act.kind, act.payload
        if k == "url":
            Gio.AppInfo.launch_default_for_uri(p, None)
        elif k == "revisar":
            self.cargar_camara()
        elif k == "reparar":
            antes = btn.get_label()
            btn.set_sensitive(False)
            btn.set_label(_("Working…"))

            def reparado(res):
                btn.set_label(antes)
                btn.set_sensitive(True)
                if isinstance(res, Exception):
                    self.toasts.add_toast(Adw.Toast(title=_("Error: {error}").format(error=res)))
                else:
                    ok, salida = res
                    if ok:
                        self.toasts.add_toast(Adw.Toast(title=_("Done. Checking the camera again…")))
                    else:
                        self.mostrar_salida(_("The camera could not be fixed"), salida)
                self.cargar_camara()

            in_thread(lambda: camara.reparar(p, self.info), reparado)
        elif k == "launch":
            subprocess.Popen(elevar.como_usuario(p), start_new_session=True, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)
        elif k == "terminal":
            term = resolver.terminal_cmd()
            if not term:
                self.toasts.add_toast(Adw.Toast(title=_("No terminal emulator found")))
                return
            script = f'{shlex.join(p)}; echo; read -rp {shlex.quote(_("Press Enter to close…"))}'
            subprocess.Popen([*term, "bash", "-c", script], start_new_session=True)
        elif k in ("capture", "pkg", "flatpak"):
            if k == "pkg":
                orden = paquetes.orden_instalar(p)
                if orden is None:
                    return
                cmd, timeout = ["pkexec", *orden], 900
            elif k == "flatpak":
                cmd, timeout = ["flatpak", "install", "-y", "--noninteractive", "flathub", p], 900
            else:
                cmd, timeout = p, 40
            antes = btn.get_label()
            btn.set_sensitive(False)
            btn.set_label(_("Working…"))

            def hecho(res):
                btn.set_label(antes)
                btn.set_sensitive(True)
                if isinstance(res, Exception):
                    self.toasts.add_toast(Adw.Toast(title=_("Error: {error}").format(error=res)))
                    return
                rc, out = res
                cuerpo = f"$ {shlex.join(cmd)}\n" + _("(exit code {code})").format(code=rc) + f"\n\n{out}"
                if k == "capture":
                    self.mostrar_salida(" ".join(cmd), cuerpo)
                elif rc == 0:
                    self.toasts.add_toast(Adw.Toast(title=_("Installation completed")))
                    self.cargar_software()
                    self.cargar_configuracion()
                else:
                    self.mostrar_salida(_("The installation failed"), cuerpo)

            in_thread(run_capture(cmd, timeout), hecho)

    # ------------------------------------------------------------- estado
    def mark_disconnected(self):
        self.disconnected = True
        self.punto.remove_css_class("conectado")
        self.punto.add_css_class("desconectado")
        self.estado_texto.set_label(_("Disconnected"))
        self.barra.aviso(_("The device has been disconnected"), grave=True)
