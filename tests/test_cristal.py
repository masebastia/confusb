# SPDX-License-Identifier: GPL-3.0-or-later
"""El efecto cristal de las tarjetas: ajustes, opacidad del tinte, CSS y que se captura y se dibuja de verdad."""
import json
import os
import tempfile
import unittest
from unittest import mock

from gi.repository import GLib

from confusb import ajustes, i18n, preferencias


class BaseAjustes(unittest.TestCase):
    def setUp(self):
        i18n.activar("en")
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        parche = mock.patch.object(GLib, "get_user_config_dir", return_value=self.tmp.name)
        parche.start()
        self.addCleanup(parche.stop)

    def escribir(self, datos: dict):
        os.makedirs(os.path.join(self.tmp.name, "confusb"), exist_ok=True)
        with open(os.path.join(self.tmp.name, "confusb", "ajustes.json"), "w") as f:
            json.dump(datos, f)


class PruebasAjusteCristal(BaseAjustes):
    def test_por_defecto_no_hay_cristal_y_el_desenfoque_es_moderado(self):
        p = preferencias.Preferencias()
        self.assertFalse(p.cristal)
        self.assertEqual(p.cristal_desenfoque, 18)

    def test_se_activa_y_se_recuerda(self):
        preferencias.Preferencias().cambiar(cristal=True, cristal_desenfoque=30)
        p = preferencias.Preferencias()
        self.assertEqual((p.cristal, p.cristal_desenfoque), (True, 30))

    def test_el_desenfoque_se_limita_y_lo_que_no_es_un_numero_se_ignora(self):
        for guardado, esperado in ((500, 40), (0, 2), ("mucho", 18), (True, 18), (12.5, 18)):
            with self.subTest(guardado=guardado):
                self.escribir({"cristal_desenfoque": guardado, "esquema": 2})
                self.assertEqual(preferencias.Preferencias().cristal_desenfoque, esperado)

    def test_un_valor_que_no_es_booleano_se_ignora_y_restablecer_lo_quita(self):
        self.escribir({"cristal": "si", "esquema": 2})
        self.assertFalse(preferencias.Preferencias().cristal)
        p = preferencias.Preferencias()
        p.cambiar(cristal=True)
        p.restablecer()
        self.assertFalse(p.cristal)


def ajustes_en_memoria(**valores):
    a = ajustes.Ajustes.__new__(ajustes.Ajustes)
    a.valores = {**ajustes.DEFECTOS, **valores}
    a._oyentes = []
    a.css = {}
    a._proveedor = mock.Mock(load_from_string=lambda css: a.css.update(texto=css))
    a._aplicar_esquema = lambda: None
    return a


class PruebasTinteYCss(unittest.TestCase):
    def test_con_cristal_el_tinte_es_mas_transparente_que_sin_el(self):
        sin = ajustes_en_memoria(opacidad=80, cristal=False)
        con = ajustes_en_memoria(opacidad=80, cristal=True)
        self.assertAlmostEqual(sin.alfa_tarjeta(), 0.80)
        self.assertAlmostEqual(con.alfa_tarjeta(), 0.80 * ajustes.FACTOR_CRISTAL)
        self.assertGreater(con.alfa_tarjeta(True), con.alfa_tarjeta())        # al pasar el ratón por encima, más opaca
        self.assertLessEqual(ajustes_en_memoria(opacidad=100, cristal=True).alfa_tarjeta(True), 1.0)

    def test_el_css_del_cristal_solo_aparece_si_esta_activo(self):
        for cristal in (False, True):
            with self.subTest(cristal=cristal), \
                    mock.patch.object(ajustes.Ajustes, "oscuro", new_callable=mock.PropertyMock, return_value=True):
                a = ajustes_en_memoria(cristal=cristal)
                a._regenerar()
                self.assertEqual("border-color: @cx_glass_border; box-shadow: 0 8px 26px" in a.css["texto"], cristal)

    def test_el_tinte_del_css_sigue_la_opacidad(self):
        with mock.patch.object(ajustes.Ajustes, "oscuro", new_callable=mock.PropertyMock, return_value=True):
            a = ajustes_en_memoria(opacidad=100, cristal=True)
            a._regenerar()
        self.assertIn("@define-color cx_card_bg rgba(17, 28, 46, 0.62);", a.css["texto"])


@unittest.skipUnless(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"), "necesita una pantalla")
class PruebasDibujo(BaseAjustes):
    """Una ventana de verdad con imagen de fondo: se captura el fondo desenfocado y la tarjeta lo dibuja."""

    def setUp(self):
        super().setUp()
        import gi
        gi.require_version("Gdk", "4.0")
        gi.require_version("Gtk", "4.0")
        from gi.repository import Gtk
        Gtk.init()
        ruta, valores = ajustes.AJUSTES.ruta, ajustes.AJUSTES.valores
        ajustes.AJUSTES.ruta = os.path.join(self.tmp.name, "confusb", "ajustes.json")
        ajustes.AJUSTES.valores = {**preferencias.DEFECTOS, "cristal": True}
        self.addCleanup(lambda: (setattr(ajustes.AJUSTES, "ruta", ruta), setattr(ajustes.AJUSTES, "valores", valores)))

    def esperar(self, condicion, segundos=4.0):
        import time
        fin = time.monotonic() + segundos
        contexto = GLib.MainContext.default()
        while time.monotonic() < fin and not condicion():
            while contexto.pending():
                contexto.iteration(False)
            time.sleep(0.01)
        return condicion()

    def test_la_fuente_captura_el_fondo_y_la_tarjeta_lo_pide(self):
        from gi.repository import Gdk, Gtk

        from confusb import cristal
        pixeles = GLib.Bytes.new(bytes([30, 60, 90, 255]) * 64 * 64)
        textura = Gdk.MemoryTexture.new(64, 64, Gdk.MemoryFormat.R8G8B8A8, pixeles, 64 * 4)
        ventana = Gtk.Window(default_width=400, default_height=300)
        ventana.fondo = Gtk.Picture(content_fit=Gtk.ContentFit.COVER, can_shrink=True, hexpand=True, vexpand=True)
        ventana.fondo.set_paintable(textura)
        ventana.cristal = cristal.FuenteCristal(ventana)
        tarjeta = cristal.Tarjeta(orientation=Gtk.Orientation.VERTICAL, margin_top=40, margin_start=40, margin_end=40,
                                  margin_bottom=40, valign=Gtk.Align.CENTER)
        tarjeta.add_css_class("card")
        tarjeta.append(Gtk.Label(label="x"))
        pagina = Gtk.Overlay(child=ventana.fondo)
        pagina.add_overlay(tarjeta)
        ventana.set_child(pagina)
        ventana.present()
        self.addCleanup(ventana.destroy)
        self.assertTrue(self.esperar(lambda: ventana.cristal.tex is not None), "no se capturó el fondo desenfocado")
        self.assertEqual(ventana.cristal.tam, (ventana.fondo.get_width(), ventana.fondo.get_height()))
        # al dibujarse la tarjeta con la captura lista no hay errores, ni con cristal ni sin él
        ventana.cristal.redibujar()
        self.esperar(lambda: False, 0.3)
        ajustes.AJUSTES.valores["cristal"] = False
        ventana.cristal.invalidar()
        self.assertTrue(self.esperar(lambda: ventana.cristal.tex is None), "sin cristal no debe quedar captura")


if __name__ == "__main__":
    unittest.main()
