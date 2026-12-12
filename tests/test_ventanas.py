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


class PruebasTitulo(unittest.TestCase):
    """El título de las ventanas lleva la versión de confusb."""

    def test_el_titulo_lleva_la_version(self):
        from confusb import __version__
        self.assertEqual(ui.titulo_ventana("Connected USB devices"), f"confusb {__version__} · Connected USB devices")
        self.assertRegex(ui.titulo_ventana("x"), r"^confusb \d+\.\d+\.\d+ · x$")
