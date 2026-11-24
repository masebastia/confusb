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
