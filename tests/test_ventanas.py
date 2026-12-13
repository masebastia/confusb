# SPDX-License-Identifier: GPL-3.0-or-later
"""Qué ventanas llevan la imagen de fondo: solo la principal."""
import unittest

from confusb import ui


class PruebasFondo(unittest.TestCase):
    def test_solo_la_ventana_principal_lleva_la_imagen_de_fondo(self):
        self.assertTrue(ui.DevicesWindow.CON_FONDO)
        self.assertFalse(ui.DeviceWindow.CON_FONDO)
        self.assertFalse(ui.VentanaBase.CON_FONDO)      # lo que se hereda por defecto (ventanas nuevas)


if __name__ == "__main__":
    unittest.main()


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
