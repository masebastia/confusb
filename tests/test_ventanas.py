# SPDX-License-Identifier: GPL-3.0-or-later
"""Qué ventanas llevan la imagen de fondo: solo la principal."""
import os
import unittest

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk  # noqa: E402

from confusb import ui  # noqa: E402

CON_PANTALLA = unittest.skipUnless(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"), "necesita una pantalla")


class PruebasFondo(unittest.TestCase):
    def test_solo_la_ventana_principal_lleva_la_imagen_de_fondo(self):
        self.assertTrue(ui.DevicesWindow.CON_FONDO)
        self.assertFalse(ui.DeviceWindow.CON_FONDO)
        self.assertFalse(ui.VentanaBase.CON_FONDO)      # lo que se hereda por defecto (ventanas nuevas)


class PruebasLogo(unittest.TestCase):
    """El logo (emblema y marca) es solo de la ventana principal."""

    def test_solo_la_principal_lleva_logo(self):
        self.assertTrue(ui.DevicesWindow.CON_LOGO)
        self.assertFalse(ui.DeviceWindow.CON_LOGO)
        self.assertFalse(ui.VentanaBase.CON_LOGO)

    @CON_PANTALLA
    def test_la_cabecera_sin_logo_solo_lleva_el_nombre(self):
        from confusb.componentes import Cabecera
        textos = lambda c: [w.get_label() for w in descendientes(c) if isinstance(w, Gtk.Label)]
        con = Cabecera("USB devices")
        self.assertIsNotNone(con.emblema)
        self.assertEqual(textos(con), ["CONFUSB", "USB devices"])
        sin = Cabecera("HD Web Camera · 05a3:9331", con_logo=False)
        self.assertIsNone(sin.emblema)
        self.assertEqual(textos(sin), ["HD Web Camera · 05a3:9331"])
        sin.refrescar()         # sin emblema que repintar, no falla


def descendientes(w):
    hijo = w.get_first_child()
    while hijo is not None:
        yield hijo
        yield from descendientes(hijo)
        hijo = hijo.get_next_sibling()


class PruebasSubventanas(unittest.TestCase):
    """Una subventana va encima de la principal, sin dejar tocarla, y solo hay una a la vez."""

    class Falsa:
        """Una ventana de detalle de mentira: lo que la aplicación le pide."""
        def __init__(self, app, info, principal=None):
            self.info, self.principal, self.disconnected, self.cerrada = info, principal, False, False
            self.al_cerrar = None
            self.presentada = False

        def connect(self, senal, f):
            if senal == "close-request":
                self.al_cerrar = f

        def present(self):
            self.presentada = True

        def close(self):
            if not self.cerrada:
                self.cerrada = True
                self.al_cerrar(self)

        def recargar_arbol(self):
            pass

    def setUp(self):
        import os
        from unittest import mock

        from confusb import app as aplicacion
        self.mock = mock
        self.aplicacion = aplicacion
        self.app = aplicacion.ConfusbApp()
        self.principales = []

        def mostrar():
            if self.app.devices_win is None:
                self.app.devices_win = self.Falsa(self.app, "principal")
                self.app.devices_win.connect("close-request", self.app._al_cerrar_principal)
                self.principales.append(self.app.devices_win)
        self.app.show_devices = mostrar
        for p in (mock.patch.object(aplicacion, "DeviceWindow", self.Falsa),
                  mock.patch.object(aplicacion.usbinfo, "collect", side_effect=lambda ruta: "info " + ruta),
                  mock.patch.object(aplicacion.jerarquia, "completar", side_effect=lambda info, _p: info),
                  mock.patch.object(aplicacion.puertos, "leer_puertos", return_value={}),
                  mock.patch.object(os.path, "exists", return_value=True),
                  mock.patch.object(self.app, "release"), mock.patch.object(self.app, "hold")):
            p.start()
            self.addCleanup(p.stop)

    def abrir(self, ruta):
        from gi.repository import GLib
        self.app.open_device(ruta)
        contexto = GLib.MainContext.default()
        for _ in range(200):
            while contexto.iteration(False):
                pass
            if ruta in self.app.windows:
                return self.app.windows[ruta]
            import time
            time.sleep(0.01)
        self.fail("no se abrió la ventana")

    def test_la_subventana_va_encima_de_la_principal_aunque_no_estuviera_abierta(self):
        self.assertIsNone(self.app.devices_win)
        w = self.abrir("/sys/a")
        self.assertIs(w.principal, self.app.devices_win)
        self.assertEqual(len(self.principales), 1)

    def test_solo_hay_una_a_la_vez(self):
        a = self.abrir("/sys/a")
        b = self.abrir("/sys/b")
        self.assertTrue(a.cerrada)
        self.assertFalse(b.cerrada)
        self.assertEqual(list(self.app.windows), ["/sys/b"])
        self.assertIs(b.principal, a.principal)

    def test_pedir_la_que_ya_esta_abierta_solo_la_trae_al_frente(self):
        a = self.abrir("/sys/a")
        a.presentada = False
        self.app.open_device("/sys/a")
        self.assertTrue(a.presentada)
        self.assertFalse(a.cerrada)

    def test_cerrar_la_principal_cierra_la_subventana(self):
        a = self.abrir("/sys/a")
        self.app.devices_win.close()
        self.assertTrue(a.cerrada)
        self.assertEqual(self.app.windows, {})
        self.assertIsNone(self.app.devices_win)


@CON_PANTALLA
class PruebasModalidad(unittest.TestCase):
    """Con ventanas de verdad: transitoria de la principal y modal."""

    @classmethod
    def setUpClass(cls):
        Gtk.init()
        cls.app = Adw.Application(application_id="es.masebastia.confusb.pruebas")
        cls.app.register(None)

    def test_la_ventana_de_detalle_es_modal_y_transitoria_de_la_principal(self):
        from confusb import usbinfo
        rutas = usbinfo.list_usb_devices()
        if not rutas:
            self.skipTest("sin dispositivos USB que leer")
        app = self.app
        principal = Gtk.Window()
        self.addCleanup(principal.destroy)
        info = usbinfo.collect(rutas[0], with_lsusb=False)
        sola = ui.DeviceWindow(app, info)
        self.addCleanup(sola.destroy)
        self.assertFalse(sola.get_modal())
        encima = ui.DeviceWindow(app, info, principal)
        self.addCleanup(encima.destroy)
        self.assertTrue(encima.get_modal())
        self.assertIs(encima.get_transient_for(), principal)

    def test_la_salida_de_una_orden_es_una_subventana_como_las_demas(self):
        padre = Gtk.Window()
        self.addCleanup(padre.destroy)
        salida = ui.OutputWindow(padre, "Título", "texto")
        self.addCleanup(salida.destroy)
        self.assertTrue(salida.get_modal())
        self.assertIs(salida.get_transient_for(), padre)
        self.assertTrue(salida.get_destroy_with_parent())       # se va con la ventana que la abrió
        self.assertTrue(salida.has_css_class("secundaria"))     # el mismo fondo que el detalle
        self.assertEqual([w.get_label() for w in descendientes(salida) if isinstance(w, Gtk.Label) and w.get_label() == "CONFUSB"], [])

    def test_la_salida_de_una_orden_sustituye_a_la_anterior(self):
        from unittest import mock

        from confusb import usbinfo
        rutas = usbinfo.list_usb_devices()
        if not rutas:
            self.skipTest("sin dispositivos USB que leer")
        ventana = ui.DeviceWindow(self.app, usbinfo.collect(rutas[0], with_lsusb=False), Gtk.Window())
        self.addCleanup(ventana.destroy)
        # sin mostrarlas de verdad (esto corre en la pantalla del usuario): se anotan las órdenes de mostrar y cerrar
        with mock.patch.object(ui.OutputWindow, "present"), mock.patch.object(ui.OutputWindow, "close") as cerrar:
            ventana.mostrar_salida("primera", "uno")
            primera = ventana.salida
            cerrar.assert_not_called()
            ventana.mostrar_salida("segunda", "dos")
            cerrar.assert_called_once_with()
            self.assertIsNot(ventana.salida, primera)
            self.assertEqual(ventana.salida.get_title(), "segunda")
            segunda = ventana.salida
            segunda.emit("close-request")           # el usuario la cierra
            self.assertIsNone(ventana.salida)
        for w in (primera, segunda):
            w.destroy()


class PruebasTema(unittest.TestCase):
    """El CSS se genera sin abrir ventanas: así se cazan errores como una variable que tapa un módulo."""

    def test_el_css_se_genera_en_los_dos_modos_de_fondo(self):
        from unittest import mock

        from confusb import ajustes
        a = ajustes.Ajustes.__new__(ajustes.Ajustes)
        a.valores = dict(ajustes.DEFECTOS)
        a._oyentes = []
        cargado = {}
        a._proveedor = mock.Mock(load_from_string=lambda css: cargado.update(css=css))
        a._aplicar_esquema = lambda: None
        for fondo, hexa in (("imagen", "#0a1120"), ("color", "#f2e9d8"), ("color", "#336699")):
            with self.subTest(fondo=fondo, color=hexa), \
                    mock.patch.object(ajustes.Ajustes, "oscuro", new_callable=mock.PropertyMock, return_value=hexa != "#f2e9d8"):
                a.valores.update(fondo=fondo, color_fondo=hexa, titulo="azul")
                a._regenerar()
                self.assertIn("@define-color cx_bg_sec #", cargado["css"])
                self.assertIn("@define-color cx_icono ", cargado["css"])        # la insignia bajo los iconos
                self.assertIn("window.confusb.secundaria", cargado["css"])
                self.assertIn("color: #4fa3ff", cargado["css"])        # el color de los títulos sigue funcionando


class PruebasEsquemaHeredado(unittest.TestCase):
    """Un confusb reabierto como administrador no ve el tema del sistema: usa el que le dijo la ventana original."""

    def aplicar(self, valores, entorno):
        import os
        from unittest import mock

        from gi.repository import Adw

        from confusb import ajustes
        a = ajustes.Ajustes.__new__(ajustes.Ajustes)
        a.valores = {**ajustes.DEFECTOS, **valores}
        gestor = mock.Mock(get_color_scheme=lambda: None)
        with mock.patch.dict(os.environ, entorno), mock.patch.object(Adw.StyleManager, "get_default", return_value=gestor):
            a._aplicar_esquema()
        return gestor, Adw

    def test_con_la_imagen_de_fondo_manda_el_tema_heredado(self):
        gestor, Adw = self.aplicar({"fondo": "imagen"}, {"CONFUSB_ESQUEMA": "dark"})
        gestor.set_color_scheme.assert_called_once_with(Adw.ColorScheme.FORCE_DARK)
        gestor, Adw = self.aplicar({"fondo": "imagen"}, {"CONFUSB_ESQUEMA": "light"})
        gestor.set_color_scheme.assert_called_once_with(Adw.ColorScheme.FORCE_LIGHT)

    def test_sin_tema_heredado_se_sigue_el_del_sistema(self):
        import os
        from unittest import mock
        with mock.patch.dict(os.environ):
            os.environ.pop("CONFUSB_ESQUEMA", None)
            gestor, Adw = self.aplicar({"fondo": "imagen"}, {})
        gestor.set_color_scheme.assert_called_once_with(Adw.ColorScheme.DEFAULT)

    def test_con_un_color_liso_manda_el_color_no_el_heredado(self):
        gestor, Adw = self.aplicar({"fondo": "color", "color_fondo": "#ffffff"}, {"CONFUSB_ESQUEMA": "dark"})
        gestor.set_color_scheme.assert_called_once_with(Adw.ColorScheme.FORCE_LIGHT)


class PruebasTitulo(unittest.TestCase):
    """El título de las ventanas lleva la versión de confusb."""

    def test_el_titulo_lleva_la_version(self):
        from confusb import __version__
        self.assertEqual(ui.titulo_ventana("Connected USB devices"), f"confusb {__version__} · Connected USB devices")
        self.assertRegex(ui.titulo_ventana("x"), r"^confusb \d+\.\d+\.\d+ · x$")
