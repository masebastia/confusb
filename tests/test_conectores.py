# SPDX-License-Identifier: GPL-3.0-or-later
"""Qué puertos USB son conectores de verdad: la clave estable de cada puerto, el motor de la prueba (conectores.py),
el ajuste que se guarda, lo que se deja de ofrecer y el asistente de «Configuración» (con un sysfs falso)."""
import os
import shutil
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

from gi.repository import GLib

from confusb import conectores, i18n, preferencias, puertos

from .test_puertos import SysfsFalso, equipo, info

CON_PANTALLA = unittest.skipUnless(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"),
                                   "necesita una pantalla")


def como_pci(s: SysfsFalso, hub: str, direccion: str):
    """Mueve un hub falso a un árbol «devices/pci0000:00/<dirección>/<hub>» y deja en su sitio un enlace, como en sysfs."""
    destino = os.path.join(s.raiz + ".dev", "pci0000:00", direccion, hub)
    os.makedirs(os.path.dirname(destino), exist_ok=True)
    shutil.move(os.path.join(s.raiz, hub), destino)
    os.symlink(destino, os.path.join(s.raiz, hub))


def enchufar(s: SysfsFalso, hub: str, n: int, ocupante: str, producto: str = "Pen drive", velocidad: int = 480):
    base = f"{s.raiz}/{hub}/{s._interfaz(hub)}/{hub}-port{n}"
    s.dispositivo(ocupante, velocidad, producto=producto)
    os.symlink(f"../../{ocupante}", f"{base}/device")


def desenchufar(s: SysfsFalso, hub: str, n: int):
    os.unlink(f"{s.raiz}/{hub}/{s._interfaz(hub)}/{hub}-port{n}/device")


def equipo_pci() -> SysfsFalso:
    """El equipo de las pruebas de puertos con los hubs raíz colgando de un controlador PCI."""
    s = equipo()
    como_pci(s, "usb1", "0000:02:00.0")
    como_pci(s, "usb2", "0000:02:00.0")
    return s


class PruebasClave(unittest.TestCase):
    def setUp(self):
        i18n.activar("en")
        self.s = equipo_pci()
        self.addCleanup(self.s.borrar)
        self.addCleanup(shutil.rmtree, self.s.raiz + ".dev", True)

    def test_la_clave_es_el_controlador_y_el_puerto(self):
        claves = {p.numero: p.clave for p in puertos.leer_puertos(self.s.raiz)}
        self.assertEqual(claves, {1: "0000:02:00.0#1", 2: "0000:02:00.0#2", 3: "0000:02:00.0#3",
                                  5: "0000:02:00.0#5"})

    def test_no_depende_del_numero_de_bus(self):
        """Si el sistema reconoce los controladores en otro orden, «usb1» pasa a ser «usb4» y la clave sigue siendo la misma."""
        otro = SysfsFalso()
        self.addCleanup(otro.borrar)
        self.addCleanup(shutil.rmtree, otro.raiz + ".dev", True)
        otro.hub("usb4", 480, 5)
        otro.puerto("usb4", 2, lugar=("back", "left", "center"))
        otro.puerto("usb4", 5, ocupante="4-5", lugar=("front", "left", "center"))
        otro.dispositivo("4-5", 1.5, producto="USB Keyboard")
        como_pci(otro, "usb4", "0000:02:00.0")
        self.assertEqual({p.numero: p.clave for p in puertos.leer_puertos(otro.raiz)},
                         {2: "0000:02:00.0#2", 5: "0000:02:00.0#5"})

    def test_un_puerto_solo_usb_3_sin_pareja_no_comparte_clave_con_el_usb_2_del_mismo_numero(self):
        """Si el núcleo no enlaza las dos mitades de un conector (sin «peer»), cada una es un puerto: no se pisan."""
        s = SysfsFalso()
        self.addCleanup(s.borrar)
        self.addCleanup(shutil.rmtree, s.raiz + ".dev", True)
        s.hub("usb1", 480, 2)
        s.hub("usb2", 10000, 2)
        s.puerto("usb1", 2)
        s.puerto("usb2", 2)
        como_pci(s, "usb1", "0000:02:00.0")
        como_pci(s, "usb2", "0000:02:00.0")
        claves = sorted(p.clave for p in puertos.leer_puertos(s.raiz))
        self.assertEqual(claves, ["0000:02:00.0#2", "0000:02:00.0#2s"])

    def test_los_puertos_de_un_hub_externo_no_tienen_clave(self):
        s = self.s
        s.hub("1-3", 480, 2, producto="Generic Hub")
        s.puerto("1-3", 1)
        lista = puertos.leer_puertos(s.raiz)
        self.assertEqual([p.clave for p in lista if p.externo], [""])
        self.assertEqual(conectores.candidatos(lista), [p for p in lista if not p.externo and not p.interno])


class PruebasReales(unittest.TestCase):
    def setUp(self):
        i18n.activar("en")
        self.s = equipo_pci()
        self.addCleanup(self.s.borrar)
        self.addCleanup(shutil.rmtree, self.s.raiz + ".dev", True)
        self.lista = puertos.leer_puertos(self.s.raiz)

    def test_los_marcados_no_se_ofrecen_ni_se_cuentan(self):
        antes = puertos.resumir(self.lista)
        self.assertEqual((antes.total, antes.libres, antes.libres_usb3), (3, 1, 1))     # puerto 1 interno
        marcados = {"0000:02:00.0#2"}
        visibles, ocultos = puertos.reales(self.lista, marcados), puertos.ocultos(self.lista, marcados)
        despues = puertos.resumir(visibles)
        self.assertEqual((despues.total, despues.libres, despues.libres_usb3), (2, 0, 0))
        self.assertEqual([p.numero for p in ocultos], [2])
        self.assertEqual(len(visibles) + len(ocultos), len(self.lista))

    def test_sin_marcas_no_cambia_nada(self):
        self.assertEqual(puertos.reales(self.lista, set()), self.lista)
        self.assertEqual(puertos.ocultos(self.lista, set()), [])

    def test_un_puerto_sin_clave_nunca_se_oculta(self):
        self.assertEqual(puertos.reales(self.lista, {""}), self.lista)

    def test_un_consejo_no_manda_a_un_puerto_que_no_existe(self):
        disco = info("1-3", 480, "2.10", {0x08}, "Portable SSD")
        (m,) = puertos.mejoras([disco], self.lista)
        self.assertIn("Bus 1, port 2", m.texto)                   # el USB 3 libre
        visibles = puertos.reales(self.lista, {"0000:02:00.0#2"})
        self.assertEqual(puertos.mejoras([disco], visibles), [])   # no hay otro: no se aconseja moverlo


class PruebasDeteccion(unittest.TestCase):
    def setUp(self):
        i18n.activar("en")
        self.s = equipo_pci()
        self.addCleanup(self.s.borrar)
        self.addCleanup(shutil.rmtree, self.s.raiz + ".dev", True)

    def leer(self):
        return puertos.leer_puertos(self.s.raiz)

    def test_solo_se_prueban_los_conectores_del_equipo(self):
        self.s.hub("1-3", 480, 2, producto="Generic Hub")
        self.s.puerto("1-3", 1)
        d = conectores.Deteccion(self.leer())
        self.assertEqual([p.numero for p in d.puertos.values()], [2, 3, 5])        # ni el interno (1) ni los del hub
        self.assertEqual(d.total, 3)

    def test_lo_que_ya_esta_enchufado_cuenta_como_visto_pero_no_como_ultimo(self):
        d = conectores.Deteccion(self.leer())
        self.assertEqual(sorted(d.vistos), ["0000:02:00.0#3", "0000:02:00.0#5"])
        self.assertEqual((d.hechos, d.total), (2, 3))
        self.assertIsNone(d.ultimo)
        self.assertEqual([p.numero for p in d.pendientes], [2])
        self.assertEqual(d.lo_visto(d.puertos["0000:02:00.0#3"]), "Portable SSD")

    def test_uno_a_uno_un_puerto_visto_lo_sigue_estando_al_desenchufar(self):
        d = conectores.Deteccion(self.leer())
        enchufar(self.s, "usb1", 2, "1-2", "Pen drive")
        (nuevo,) = d.actualizar(self.leer())
        self.assertEqual((nuevo.numero, d.ultimo.numero, d.lo_visto(nuevo)), (2, 2, "Pen drive"))
        self.assertEqual(d.pendientes, [])
        desenchufar(self.s, "usb1", 2)
        self.assertEqual(d.actualizar(self.leer()), [])
        self.assertEqual(d.pendientes, [])                      # sigue visto: con un solo aparato se prueban todos
        self.assertEqual(d.hechos, 3)

    def test_se_avisa_de_cada_puerto_una_sola_vez(self):
        d = conectores.Deteccion(self.leer())
        enchufar(self.s, "usb1", 2, "1-2")
        self.assertEqual(len(d.actualizar(self.leer())), 1)
        self.assertEqual(d.actualizar(self.leer()), [])

    def test_el_resultado_son_los_que_no_se_han_visto(self):
        d = conectores.Deteccion(self.leer())
        self.assertEqual(d.resultado(), frozenset({"0000:02:00.0#2"}))
        enchufar(self.s, "usb1", 2, "1-2")
        d.actualizar(self.leer())
        self.assertEqual(d.resultado(), frozenset())

    def test_repetir_la_prueba_desmarca_lo_que_ahora_se_ve_y_conserva_lo_ausente(self):
        previas = {"0000:02:00.0#2", "0000:02:00.0#5", "0000:09:00.0#4"}     # el último, de un controlador que no está
        d = conectores.Deteccion(self.leer(), previas)
        # el 5 tiene algo enchufado (se ve) y el 2 sigue sin nada; la marca del controlador ausente se conserva
        self.assertEqual(d.resultado(), frozenset({"0000:02:00.0#2", "0000:09:00.0#4"}))

    def test_un_puerto_con_mas_de_un_aparato_sigue_siendo_uno(self):
        d = conectores.Deteccion(self.leer())
        enchufar(self.s, "usb1", 2, "1-2")
        d.actualizar(self.leer())
        enchufar(self.s, "usb2", 2, "2-2", "SuperSpeed disk", 10000)       # el mismo conector, por la pareja USB 3
        self.assertEqual(d.actualizar(self.leer()), [])
        self.assertEqual(d.hechos, 3)


class PruebasAjuste(unittest.TestCase):
    def setUp(self):
        i18n.activar("en")
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        parche = mock.patch.object(GLib, "get_user_config_dir", return_value=self.tmp.name)
        parche.start()
        self.addCleanup(parche.stop)

    def test_por_defecto_no_hay_puertos_marcados(self):
        self.assertEqual(preferencias.Preferencias().puertos_no_reales, ())

    def test_se_guarda_y_se_lee_en_el_otro_proceso(self):
        preferencias.Preferencias().cambiar(puertos_no_reales=("0000:02:00.0#8", "0000:02:00.0#4"))
        self.assertEqual(preferencias.Preferencias().puertos_no_reales, ("0000:02:00.0#4", "0000:02:00.0#8"))

    def test_restablecer_el_aspecto_no_olvida_que_puertos_no_existen(self):
        p = preferencias.Preferencias()
        p.cambiar(puertos_no_reales=("0000:02:00.0#4",), opacidad=50)
        p.restablecer()
        self.assertEqual(p.opacidad, preferencias.DEFECTOS["opacidad"])
        self.assertEqual(p.puertos_no_reales, ("0000:02:00.0#4",))

    def test_un_fichero_con_basura_se_ignora(self):
        ruta = os.path.join(self.tmp.name, "confusb", "ajustes.json")
        os.makedirs(os.path.dirname(ruta))
        for basura in ("3", '"x"', '[1, null, "", {"a": 1}, "0000:02:00.0#4", "0000:02:00.0#4", "' + "x" * 500 + '"]'):
            with open(ruta, "w") as f:
                f.write('{"puertos_no_reales": ' + basura + "}")
            esperado = ("0000:02:00.0#4",) if basura.startswith("[") else ()
            self.assertEqual(preferencias.Preferencias().puertos_no_reales, esperado, basura)


@CON_PANTALLA
class PruebasAsistente(unittest.TestCase):
    """Los tres pasos del asistente, con un sysfs falso que se «enchufa» y «desenchufa»."""

    @classmethod
    def setUpClass(cls):
        import gi
        gi.require_version("Gtk", "4.0")
        from gi.repository import Gtk
        Gtk.init()

    def setUp(self):
        from gi.repository import Gtk

        from confusb import vistadeteccion
        from confusb.ajustes import AJUSTES
        i18n.activar("en")
        self.s = equipo_pci()
        self.addCleanup(self.s.borrar)
        self.addCleanup(shutil.rmtree, self.s.raiz + ".dev", True)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for parche in (mock.patch.object(AJUSTES, "ruta", os.path.join(tmp.name, "ajustes.json")),
                       mock.patch.dict(AJUSTES.valores)):        # los ajustes de verdad no se tocan
            parche.start()
            self.addCleanup(parche.stop)
        AJUSTES.valores["puertos_no_reales"] = ()
        self.ajustes = AJUSTES
        self.fin = []
        self.ventana = Gtk.Window()
        self.dialogo = vistadeteccion.DeteccionDialogo(
            Gtk.Overlay(), lambda: None, al_terminar=lambda: self.fin.append(1),
            leer=lambda: puertos.leer_puertos(self.s.raiz))
        self.ventana.set_child(self.dialogo)
        self.addCleanup(self.dialogo._parar)

    def textos(self, raiz=None):
        """Los textos de todas las etiquetas y botones visibles del cuerpo del diálogo."""
        from gi.repository import Gtk
        salida = []

        def recorrer(w):
            if isinstance(w, (Gtk.Label, Gtk.Button, Gtk.CheckButton)) and w.get_visible():
                texto = w.get_label()
                if texto:
                    salida.append(texto)
            hijo = w.get_first_child()
            while hijo is not None:
                recorrer(hijo)
                hijo = hijo.get_next_sibling()
        recorrer(raiz or self.dialogo.panel)
        return salida

    def test_el_primer_paso_ofrece_los_dos_metodos(self):
        textos = self.textos()
        self.assertIn("Test the ports one by one", textos)
        self.assertIn("Fill all the free ports", textos)
        self.assertIn("Start", textos)
        self.assertEqual(self.dialogo.modo, conectores.UNO_A_UNO)

    def test_se_puede_cambiar_de_metodo(self):
        from gi.repository import Gtk
        radios = []

        def buscar(w):
            if isinstance(w, Gtk.CheckButton):
                radios.append(w)
            h = w.get_first_child()
            while h is not None:
                buscar(h)
                h = h.get_next_sibling()
        buscar(self.dialogo.cuerpo)
        self.assertEqual(len(radios), 2)
        radios[1].set_active(True)
        self.assertEqual(self.dialogo.modo, conectores.TODOS)

    def test_probar_uno_a_uno_marca_cada_puerto_al_enchufar_y_dice_cual_fue(self):
        d = self.dialogo
        d._empezar()
        self.assertEqual(len(d.filas), 3)
        self.assertIn("2 of 3 ports have something connected.", self.textos())
        self.assertFalse(d.reciente.get_visible())             # nada reconocido todavía
        enchufar(self.s, "usb1", 2, "1-2", "Pen drive")
        self.assertTrue(d._sondear())
        self.assertIn("3 of 3 ports have something connected.", self.textos())
        self.assertTrue(d.reciente.get_visible())
        self.assertIn("Recognised in Rear · Left (Bus 1, port 2): Pen drive. Unplug it and try another connector.",
                      self.textos())
        marca, estado = d.filas["0000:02:00.0#2"]
        self.assertEqual((marca.get_label(), estado.get_label()), ("✅", "Pen drive"))

    def test_llenar_todos_no_habla_de_un_reconocimiento_concreto(self):
        d = self.dialogo
        d.modo = conectores.TODOS
        d._empezar()
        enchufar(self.s, "usb1", 2, "1-2")
        d._sondear()
        self.assertFalse(d.reciente.get_visible())
        self.assertTrue(any("Plug a device into every free connector" in t for t in self.textos()))

    def test_al_acabar_se_proponen_los_que_siguen_sin_nada_y_solo_se_ocultan_si_se_confirma(self):
        d = self.dialogo
        d._empezar()
        d._acabar_prueba()
        textos = self.textos()
        self.assertIn("Nothing was connected to these ports, so they are not real connectors:", textos)
        self.assertIn("USB 3.1 · Rear · Left (Bus 1, port 2)", textos)
        self.assertEqual(self.ajustes.puertos_no_reales, ())          # todavía no se ha guardado nada
        d._aplicar()
        self.assertEqual(self.ajustes.puertos_no_reales, ("0000:02:00.0#2",))
        self.assertEqual(self.fin, [1])                              # y se vuelve a «Configuración»

    def test_volver_atras_sigue_con_lo_ya_probado(self):
        d = self.dialogo
        d._empezar()
        enchufar(self.s, "usb1", 2, "1-2")
        d._sondear()
        desenchufar(self.s, "usb1", 2)
        d._acabar_prueba()
        self.assertIn("Every port had something connected: all of them are real.", self.textos())
        d._paso_probar()                                              # (con algo sin ver sería el botón «Back»)
        self.assertEqual(d.deteccion.hechos, 3)
        self.assertIn("3 of 3 ports have something connected.", self.textos())

    def test_si_todos_tienen_algo_se_desmarcan_los_que_estaban_marcados(self):
        self.ajustes.valores["puertos_no_reales"] = ("0000:02:00.0#2",)
        d = self.dialogo
        d._empezar()
        enchufar(self.s, "usb1", 2, "1-2")
        d._sondear()
        d._acabar_prueba()
        d._aplicar()
        self.assertEqual(self.ajustes.puertos_no_reales, ())

    def test_cerrar_a_medias_no_guarda_nada_y_para_el_reloj(self):
        d = self.dialogo
        d._empezar()
        self.assertNotEqual(d._temporizador, 0)
        d._salir()
        self.assertEqual((d._temporizador, self.ajustes.puertos_no_reales, self.fin), (0, (), [1]))

    def test_si_el_dialogo_ya_no_esta_en_la_ventana_el_reloj_se_para_solo(self):
        d = self.dialogo
        d._empezar()
        self.ventana.set_child(None)
        self.assertFalse(d._sondear())
        self.assertEqual(d._temporizador, 0)

    def test_si_leer_los_puertos_falla_el_asistente_sigue(self):
        d = self.dialogo
        d.leer = mock.Mock(side_effect=OSError("sin sysfs"))
        d._empezar()
        self.assertEqual(d.deteccion.total, 0)
        d._acabar_prueba()
        self.assertIn("Every port had something connected: all of them are real.", self.textos())


@CON_PANTALLA
class PruebasVentanaPuertos(unittest.TestCase):
    """La ventana principal no ofrece los puertos marcados, pero dice cuántos hay ocultos."""

    @classmethod
    def setUpClass(cls):
        import gi
        gi.require_version("Gtk", "4.0")
        from gi.repository import Gtk
        Gtk.init()

    def setUp(self):
        i18n.activar("en")
        self.s = equipo_pci()
        self.addCleanup(self.s.borrar)
        self.addCleanup(shutil.rmtree, self.s.raiz + ".dev", True)
        self.lista = puertos.leer_puertos(self.s.raiz)

    def textos(self, w):
        from gi.repository import Gtk
        salida = []

        def recorrer(x):
            if isinstance(x, Gtk.Label):
                salida.append(x.get_label())
            h = x.get_first_child()
            while h is not None:
                recorrer(h)
                h = h.get_next_sibling()
        recorrer(w)
        return salida

    def pintar(self, marcados):
        from gi.repository import Gtk

        from confusb import ui
        from confusb.ajustes import AJUSTES
        tarjeta = []
        ventana = SimpleNamespace(caja_mejoras=Gtk.Box(), panel=SimpleNamespace(poner_puertos=tarjeta.append))
        with mock.patch.dict(AJUSTES.valores, {"puertos_no_reales": tuple(marcados)}):
            ui.DevicesWindow.pintar_puertos(ventana, [info("1-3", 480, "2.10", {0x08}, "Portable SSD")], self.lista)
        return ventana, tarjeta[0]

    def test_sin_marcas_se_cuentan_todos_y_no_hay_nota(self):
        ventana, tarjeta = self.pintar(())
        textos = self.textos(tarjeta)
        self.assertIn("1 free of 3 · USB 3: 1 free of 1", textos)
        self.assertFalse(any(t.startswith("Hidden ports") for t in textos))
        self.assertTrue(ventana.caja_mejoras.get_visible() or ventana.caja_mejoras.get_first_child() is not None)

    def test_con_un_puerto_marcado_no_se_ofrece_ni_se_cuenta_y_se_dice(self):
        ventana, tarjeta = self.pintar(("0000:02:00.0#2",))
        textos = self.textos(tarjeta)
        self.assertIn("0 free of 2", textos)
        self.assertIn("Hidden ports: 1", textos)
        self.assertNotIn("Rear · Left (Bus 1, port 2)", " ".join(textos))
        self.assertIsNone(ventana.caja_mejoras.get_first_child())         # y el consejo que lo nombraba ya no sale


if __name__ == "__main__":
    unittest.main()
