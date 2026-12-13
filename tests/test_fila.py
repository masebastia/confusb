# SPDX-License-Identifier: GPL-3.0-or-later
"""La fila de tarjetas de la ventana principal: una sola línea que se desplaza en horizontal, con una flecha a cada lado,
todas las tarjetas igual de altas y el desplazamiento conservado al rehacerlas."""
import os
import unittest

from gi.repository import GLib

from confusb import i18n

CON_PANTALLA = unittest.skipUnless(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"),
                                   "necesita una pantalla")


@CON_PANTALLA
class PruebasFila(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import gi
        gi.require_version("Gtk", "4.0")
        from gi.repository import Gtk
        Gtk.init()

    def setUp(self):
        from gi.repository import Gtk

        from confusb.componentes import FilaDeTarjetas
        i18n.activar("en")
        ajustes = Gtk.Settings.get_default()
        animaciones = ajustes.get_property("gtk-enable-animations")
        ajustes.set_property("gtk-enable-animations", False)            # el desplazamiento es inmediato
        self.addCleanup(ajustes.set_property, "gtk-enable-animations", animaciones)
        self.fila = FilaDeTarjetas()
        self.ventana = Gtk.Window(default_width=700, default_height=500, child=self.fila)
        self.ventana.present()
        self.addCleanup(self.ventana.destroy)

    def girar(self, ms=300):
        """Deja correr la ventana (reparto, fotogramas, tareas pendientes) un rato."""
        bucle = GLib.MainLoop()
        GLib.timeout_add(ms, bucle.quit)
        bucle.run()

    def poner(self, lineas):
        """Una tarjeta por cada número de líneas de texto."""
        from confusb.componentes import label, tarjeta
        for n, k in enumerate(lineas):
            c = tarjeta()
            c.append(label("\n".join(f"tarjeta {n}, línea {i}" for i in range(k)), wrap=False))
            self.fila.add(c)
        self.girar()

    def cajas(self):
        return [c.compute_bounds(self.fila.fila) for c in self.fila.items]

    @property
    def valor(self):
        return self.fila._ajuste.get_value()

    def test_las_tarjetas_van_en_una_sola_linea_igual_de_altas_y_del_ancho_de_la_fila(self):
        self.poner([1, 4, 2, 6, 3])
        ok_cajas = self.cajas()
        self.assertTrue(all(ok for ok, _caja in ok_cajas))
        cajas = [c for _ok, c in ok_cajas]
        self.assertEqual({round(c.get_y()) for c in cajas}, {0})                       # una sola línea
        self.assertEqual(len({round(c.get_height()) for c in cajas}), 1)               # la altura de la más alta
        self.assertEqual({round(c.get_width()) for c in cajas}, {self.fila.ANCHO})     # no se aprietan: se desplazan
        xs = [round(c.get_x()) for c in cajas]
        self.assertEqual(xs, [i * (self.fila.ANCHO + self.fila.HUECO) for i in range(5)])

    def test_las_flechas_se_apagan_en_los_extremos_y_avanzan_una_tarjeta(self):
        self.poner([2] * 6)
        self.assertEqual((self.fila.izquierda.get_sensitive(), self.fila.derecha.get_sensitive()), (False, True))
        self.fila.derecha.emit("clicked")
        self.girar(50)
        self.assertEqual(self.valor, self.fila.ANCHO + self.fila.HUECO)
        self.assertTrue(self.fila.izquierda.get_sensitive() and self.fila.derecha.get_sensitive())
        for _ in range(10):
            self.fila.derecha.emit("clicked")
        self.girar(50)
        self.assertEqual(self.valor, self.fila._tope())                                # no pasa del final
        self.assertEqual((self.fila.izquierda.get_sensitive(), self.fila.derecha.get_sensitive()), (True, False))
        for _ in range(10):
            self.fila.izquierda.emit("clicked")
        self.girar(50)
        self.assertEqual(self.valor, 0)
        self.assertEqual((self.fila.izquierda.get_sensitive(), self.fila.derecha.get_sensitive()), (False, True))

    def test_con_animacion_dos_clics_seguidos_avanzan_dos_tarjetas(self):
        from gi.repository import Gtk
        Gtk.Settings.get_default().set_property("gtk-enable-animations", True)     # (el limpiador lo deja como estaba)
        self.poner([2] * 6)
        self.fila.derecha.emit("clicked")
        self.fila.derecha.emit("clicked")                     # el segundo cuenta desde adonde va el primero, no desde donde está
        self.girar(700)
        self.assertEqual(self.valor, 2 * (self.fila.ANCHO + self.fila.HUECO))
        self.fila.izquierda.emit("clicked")
        self.girar(700)
        self.assertEqual(self.valor, self.fila.ANCHO + self.fila.HUECO)

    def test_con_pocas_tarjetas_no_hay_nada_que_desplazar(self):
        self.poner([3])
        self.assertEqual((self.fila.izquierda.get_sensitive(), self.fila.derecha.get_sensitive()), (False, False))
        self.fila.derecha.emit("clicked")
        self.assertEqual(self.valor, 0)

    def test_si_sobra_sitio_se_reparte_entre_las_tarjetas_hasta_un_maximo(self):
        self.ventana.set_default_size(1500, 500)
        self.ventana.set_size_request(1500, -1)
        self.poner([2, 2])
        cajas = [c for _ok, c in self.cajas()]
        self.assertEqual({round(c.get_width()) for c in cajas}, {self.fila.MAXIMO})

    def test_al_rehacer_las_tarjetas_se_conserva_por_donde_iba(self):
        self.poner([2] * 6)
        self.fila.derecha.emit("clicked")
        self.fila.derecha.emit("clicked")
        self.girar(50)
        antes = self.valor
        self.assertGreater(antes, 0)
        self.fila.clear()
        self.assertEqual(self.fila.items, [])
        self.poner([2] * 6)
        self.assertEqual(self.valor, antes)

    def test_si_al_rehacerlas_hay_menos_no_se_pasa_del_final(self):
        self.poner([2] * 6)
        for _ in range(10):
            self.fila.derecha.emit("clicked")
        self.girar(50)
        self.fila.clear()
        self.poner([2] * 3)
        self.assertLessEqual(self.valor, self.fila._tope())

    def test_las_flechas_tienen_ayuda_y_nombre_para_los_lectores_de_pantalla(self):
        self.assertEqual(self.fila.izquierda.get_tooltip_text(), "Scroll left")
        self.assertEqual(self.fila.derecha.get_tooltip_text(), "Scroll right")


if __name__ == "__main__":
    unittest.main()
