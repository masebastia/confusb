# SPDX-License-Identifier: GPL-3.0-or-later
"""Lo que el usuario dice de sus puertos (si son físicos y dónde están): la clave estable de cada puerto, cómo se aplica,
el ajuste que se guarda, lo que se deja de enseñar y el diálogo de «Configuración» (con un sysfs falso)."""
import os
import shutil
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

from gi.repository import GLib

from confusb import i18n, preferencias, puertos

from .test_puertos import SysfsFalso, equipo, info

CON_PANTALLA = unittest.skipUnless(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"),
                                   "necesita una pantalla")
P2, P3, P5 = "0000:02:00.0#2", "0000:02:00.0#3", "0000:02:00.0#5"      # claves de los puertos de «equipo()»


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
    os.remove(f"{s.raiz}/{hub}/{s._interfaz(hub)}/{hub}-port{n}/device")


def equipo_pci() -> SysfsFalso:
    """El equipo de las pruebas de puertos (puertos 2, 3 y 5 de usuario, el 1 cableado por dentro) con los hubs raíz
    colgando de un controlador PCI."""
    s = equipo()
    como_pci(s, "usb1", "0000:02:00.0")
    como_pci(s, "usb2", "0000:02:00.0")
    return s


class Base(unittest.TestCase):
    def setUp(self):
        i18n.activar("en")
        self.s = equipo_pci()
        self.addCleanup(self.s.borrar)
        self.addCleanup(shutil.rmtree, self.s.raiz + ".dev", True)

    def leer(self):
        return puertos.leer_puertos(self.s.raiz)


class PruebasClave(Base):
    def test_la_clave_es_el_controlador_y_el_puerto(self):
        claves = {p.numero: p.clave for p in self.leer()}
        self.assertEqual(claves, {1: "0000:02:00.0#1", 2: P2, 3: P3, 5: P5})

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
        self.assertEqual({p.numero: p.clave for p in puertos.leer_puertos(otro.raiz)}, {2: P2, 5: P5})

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
        self.assertEqual(sorted(p.clave for p in puertos.leer_puertos(s.raiz)), [P2, P2 + "s"])

    def test_los_puertos_de_un_hub_externo_no_tienen_clave_ni_se_pueden_describir(self):
        self.s.hub("1-3", 480, 2, producto="Generic Hub")
        self.s.puerto("1-3", 1)
        lista = self.leer()
        self.assertEqual([p.clave for p in lista if p.externo], [""])
        self.assertEqual([p.numero for p in puertos.editables(lista)], [2, 3, 5])      # ni el interno (1) ni el del hub


class PruebasAjustar(Base):
    def test_sin_datos_no_cambia_nada(self):
        lista = self.leer()
        self.assertEqual(puertos.ajustar(lista, {}), lista)
        self.assertTrue(all(p.fisico for p in lista))

    def test_un_puerto_no_fisico_sigue_en_la_lista_pero_no_se_ofrece_ni_se_cuenta(self):
        antes = puertos.resumir(self.leer())
        self.assertEqual((antes.total, antes.libres, antes.libres_usb3), (3, 1, 1))     # el 1 es interno
        lista = puertos.ajustar(self.leer(), {P2: {"fisico": False}})
        self.assertEqual(len(lista), 4)                                  # todos los que lee la aplicación
        p2 = next(p for p in lista if p.clave == P2)
        self.assertFalse(p2.fisico)
        self.assertFalse(p2.usable)
        self.assertFalse(p2.libre)
        despues = puertos.resumir(lista)
        self.assertEqual((despues.total, despues.libres, despues.libres_usb3, despues.total_usb3), (2, 0, 0, 0))

    def test_la_ubicacion_del_usuario_sustituye_a_la_del_firmware(self):
        antes = {p.numero: p.etiqueta for p in self.leer()}
        self.assertEqual((antes[2], antes[5]), ("Rear · Left", "Front · Left"))      # lo que dice el firmware
        lista = puertos.ajustar(self.leer(), {P2: {"lugar": "front"}, P5: {"lugar": "back"}})
        etiquetas = {p.numero: p.etiqueta for p in lista}
        self.assertEqual((etiquetas[2], etiquetas[5]), ("Front", "Rear"))
        self.assertEqual(etiquetas[3], antes[3])                                       # el resto, igual
        self.assertEqual({p.numero: p.nombre_completo for p in lista}[2], "Front (Bus 1, port 2)")

    def test_datos_raros_se_ignoran(self):
        lista = puertos.ajustar(self.leer(), {P2: "no", P3: {"fisico": "no", "lugar": "arriba"}, "otro": {"fisico": False}})
        self.assertTrue(all(p.fisico for p in lista))
        self.assertEqual([p.lugar for p in lista], [p.lugar for p in self.leer()])

    def test_un_aparato_en_un_puerto_no_fisico_no_se_aconseja_mover(self):
        disco = info("1-3", 480, "2.10", {0x08}, "Portable SSD")      # en el puerto 3 (solo USB 2); el 2 es USB 3 libre
        (m,) = puertos.mejoras([disco], self.leer())
        self.assertIn("Bus 1, port 2", m.texto)
        # si el USB 3 libre no es físico, no se manda allí (no queda ninguno)
        self.assertEqual(puertos.mejoras([disco], puertos.ajustar(self.leer(), {P2: {"fisico": False}})), [])
        # y si el que no es físico es el puerto del disco, no es para que el usuario lo cambie
        self.assertEqual(puertos.mejoras([disco], puertos.ajustar(self.leer(), {P3: {"fisico": False}})), [])


class PruebasAnotar(unittest.TestCase):
    def test_solo_se_guarda_lo_que_se_aparta_de_lo_normal(self):
        d = puertos.anotar({}, P2, fisico=True)
        self.assertEqual(d, {})
        d = puertos.anotar(d, P2, fisico=False)
        self.assertEqual(d, {P2: {"fisico": False}})
        d = puertos.anotar(d, P2, fisico=True)                    # vuelve a ser normal: no queda nada
        self.assertEqual(d, {})
        d = puertos.anotar(d, P3, lugar="front")
        self.assertEqual(d, {P3: {"lugar": "front"}})
        d = puertos.anotar(d, P3, lugar="")
        self.assertEqual(d, {})

    def test_no_toca_lo_que_se_le_da_y_conserva_lo_demas(self):
        antes = {P2: {"fisico": False}, P3: {"lugar": "back"}}
        copia = {k: dict(v) for k, v in antes.items()}
        d = puertos.anotar(antes, P3, fisico=False)
        self.assertEqual(antes, copia)
        self.assertEqual(d, {P2: {"fisico": False}, P3: {"fisico": False, "lugar": "back"}})

    def test_un_lugar_desconocido_no_se_guarda(self):
        self.assertEqual(puertos.anotar({}, P2, lugar="arriba"), {})


class PruebasPreferencia(unittest.TestCase):
    def setUp(self):
        i18n.activar("en")
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        parche = mock.patch.object(GLib, "get_user_config_dir", return_value=self.tmp.name)
        parche.start()
        self.addCleanup(parche.stop)

    def test_por_defecto_no_hay_nada_dicho(self):
        self.assertEqual(preferencias.Preferencias().puertos_usuario, {})

    def test_se_guarda_y_se_lee_en_el_otro_proceso(self):
        preferencias.Preferencias().cambiar(puertos_usuario={P2: {"fisico": False}, P5: {"lugar": "front"}})
        self.assertEqual(preferencias.Preferencias().puertos_usuario, {P2: {"fisico": False}, P5: {"lugar": "front"}})

    def test_cambiar_no_contamina_los_valores_por_defecto(self):
        p = preferencias.Preferencias()
        p.cambiar(puertos_usuario=puertos.anotar(dict(p.puertos_usuario), P2, fisico=False))
        self.assertEqual(preferencias.DEFECTOS["puertos_usuario"], {})
        self.assertEqual(preferencias.Preferencias().puertos_usuario, {P2: {"fisico": False}})

    def test_restablecer_el_aspecto_no_olvida_lo_que_se_dijo_de_los_puertos(self):
        p = preferencias.Preferencias()
        p.cambiar(puertos_usuario={P2: {"fisico": False}}, opacidad=50)
        p.restablecer()
        self.assertEqual(p.opacidad, preferencias.DEFECTOS["opacidad"])
        self.assertEqual(p.puertos_usuario, {P2: {"fisico": False}})

    def test_un_fichero_con_basura_se_ignora(self):
        import json
        ruta = os.path.join(self.tmp.name, "confusb", "ajustes.json")
        os.makedirs(os.path.dirname(ruta))
        casos = [
            (3, {}), ("x", {}), ([P2], {}),
            ({P2: 3, "": {"fisico": False}, "x" * 500: {"fisico": False}}, {}),
            ({P2: {"fisico": True, "lugar": "arriba"}}, {}),                    # nada que se aparte de lo normal
            ({P2: {"fisico": False, "lugar": "back", "otra": 1}, P3: {"lugar": "front"}},
             {P2: {"fisico": False, "lugar": "back"}, P3: {"lugar": "front"}}),
        ]
        for crudo, esperado in casos:
            with open(ruta, "w") as f:
                json.dump({"puertos_usuario": crudo}, f)
            self.assertEqual(preferencias.Preferencias().puertos_usuario, esperado, crudo)


class GtkBase(Base):
    @classmethod
    def setUpClass(cls):
        import gi
        gi.require_version("Gtk", "4.0")
        from gi.repository import Gtk
        Gtk.init()

    def setUp(self):
        from confusb.ajustes import AJUSTES
        super().setUp()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for parche in (mock.patch.object(AJUSTES, "ruta", os.path.join(tmp.name, "ajustes.json")),
                       mock.patch.dict(AJUSTES.valores)):        # los ajustes de verdad no se tocan
            parche.start()
            self.addCleanup(parche.stop)
        AJUSTES.valores["puertos_usuario"] = {}
        self.ajustes = AJUSTES

    @staticmethod
    def textos(raiz):
        """Los textos de todas las etiquetas, botones y casillas visibles."""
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
        recorrer(raiz)
        return salida


@CON_PANTALLA
class PruebasDialogo(GtkBase):
    """El diálogo «Describir los puertos»."""

    def setUp(self):
        from gi.repository import Gtk

        from confusb import editorpuertos
        super().setUp()
        self.fin = []
        self.ventana = Gtk.Window()
        self.crear = lambda: editorpuertos.PuertosDialogo(
            Gtk.Overlay(), lambda: None, al_terminar=lambda: self.fin.append(1), leer=self.leer)
        self.dialogo = self.crear()
        self.ventana.set_child(self.dialogo)
        self.addCleanup(self._parar)

    def _parar(self):
        if self.dialogo._temporizador:
            GLib.source_remove(self.dialogo._temporizador)
            self.dialogo._temporizador = 0

    def test_hay_una_fila_por_puerto_de_usuario_con_lo_que_tiene_enchufado(self):
        d = self.dialogo
        self.assertEqual(list(d.filas), [P2, P3, P5])                  # ni el interno ni los de un hub
        self.assertEqual({k: f["hay"].get_label() for k, f in d.filas.items()},
                         {P2: "Free", P3: "Portable SSD", P5: "USB Keyboard"})
        self.assertTrue(all(f["fisico"].get_active() for f in d.filas.values()))     # por defecto, todos físicos
        self.assertTrue(all(f["ubicacion"].get_selected() == 0 for f in d.filas.values()))
        textos = self.textos(d.panel)
        self.assertIn("USB 3.1 · Bus 1, port 2", textos)
        self.assertIn("Physical port", textos)
        self.assertIn("Close", textos)

    def test_quitar_la_casilla_lo_guarda_y_apaga_la_ubicacion(self):
        d = self.dialogo
        d.filas[P2]["fisico"].set_active(False)
        self.assertEqual(self.ajustes.puertos_usuario, {P2: {"fisico": False}})
        self.assertFalse(d.filas[P2]["ubicacion"].get_sensitive())
        self.assertTrue(d.filas[P3]["ubicacion"].get_sensitive())
        d.filas[P2]["fisico"].set_active(True)
        self.assertEqual(self.ajustes.puertos_usuario, {})
        self.assertTrue(d.filas[P2]["ubicacion"].get_sensitive())

    def test_elegir_delante_o_detras_se_guarda(self):
        d = self.dialogo
        d.filas[P3]["ubicacion"].set_selected(1)
        d.filas[P5]["ubicacion"].set_selected(2)
        self.assertEqual(self.ajustes.puertos_usuario, {P3: {"lugar": "front"}, P5: {"lugar": "back"}})
        d.filas[P3]["ubicacion"].set_selected(0)
        self.assertEqual(self.ajustes.puertos_usuario, {P5: {"lugar": "back"}})

    def test_al_abrir_se_ven_los_ajustes_guardados(self):
        self.ajustes.valores["puertos_usuario"] = {P2: {"fisico": False}, P5: {"lugar": "back"}}
        d = self.crear()
        self.addCleanup(lambda: d._temporizador and GLib.source_remove(d._temporizador))
        self.assertFalse(d.filas[P2]["fisico"].get_active())
        self.assertFalse(d.filas[P2]["ubicacion"].get_sensitive())
        self.assertEqual(d.filas[P5]["ubicacion"].get_selected(), 2)
        self.assertTrue(d.filas[P3]["fisico"].get_active())

    def test_un_puerto_que_no_es_fisico_sigue_en_la_lista_para_poder_volver_a_marcarlo(self):
        d = self.dialogo
        d.filas[P2]["fisico"].set_active(False)
        self.assertIn("USB 3.1 · Bus 1, port 2", self.textos(d.panel))

    def test_restablecer_borra_lo_dicho(self):
        d = self.dialogo
        d.filas[P2]["fisico"].set_active(False)
        d.filas[P3]["ubicacion"].set_selected(1)
        d._restablecer()
        self.assertEqual(self.ajustes.puertos_usuario, {})
        self.assertTrue(d.filas[P2]["fisico"].get_active())
        self.assertEqual(d.filas[P3]["ubicacion"].get_selected(), 0)

    def test_al_enchufar_algo_se_ve_en_que_puerto_cae(self):
        d = self.dialogo
        enchufar(self.s, "usb1", 2, "1-2", "Flash drive")
        self.assertTrue(d._sondear())
        self.assertEqual(d.filas[P2]["hay"].get_label(), "Flash drive")

    # ----------------------------------------------------- «Identificar un puerto»
    def _identificar(self):
        self.dialogo.identificar.emit("clicked")

    def test_identificar_espera_y_dice_que_hacer(self):
        d = self.dialogo
        self.assertFalse(d.estado.get_visible())
        self._identificar()
        self.assertTrue(d.buscando)
        self.assertEqual(d.identificar.get_label(), "Cancel")
        self.assertTrue(d.estado.get_visible())
        self.assertIn("Plug a device", d.estado.get_label())
        self.assertTrue(d._sondear())                      # sin cambios sigue esperando
        self.assertTrue(d.buscando)
        self.assertEqual(d.encontrado, "")

    def test_al_enchufar_algo_marca_la_fila_de_ese_puerto_y_dice_cual_es(self):
        d = self.dialogo
        self._identificar()
        enchufar(self.s, "usb1", 2, "1-2", "Flash drive")
        d._sondear()
        self.assertFalse(d.buscando)
        self.assertEqual(d.encontrado, P2)
        self.assertTrue(d.filas[P2]["caja"].has_css_class("encontrada"))
        self.assertFalse(d.filas[P3]["caja"].has_css_class("encontrada"))
        self.assertEqual(d.estado.get_label(), "That port is USB 3.1 · Bus 1, port 2.")
        self.assertTrue(d.estado.get_visible())
        self.assertEqual(d.identificar.get_label(), "Identify a port")

    def test_al_desenchufar_algo_tambien_lo_identifica(self):
        d = self.dialogo
        self._identificar()
        desenchufar(self.s, "usb1", 5)
        d._sondear()
        self.assertEqual(d.encontrado, P5)
        self.assertEqual(d.filas[P5]["hay"].get_label(), "Free")

    def test_lo_que_ya_estaba_enchufado_no_cuenta_y_tras_encontrar_ya_no_busca(self):
        d = self.dialogo
        self._identificar()
        d._sondear()
        self.assertEqual(d.encontrado, "")                 # el SSD y el teclado ya estaban: no es un cambio
        enchufar(self.s, "usb1", 2, "1-2", "Flash drive")
        d._sondear()
        desenchufar(self.s, "usb1", 5)
        d._sondear()
        self.assertEqual(d.encontrado, P2)                 # el segundo cambio llega con la búsqueda ya terminada

    def test_un_cambio_en_un_puerto_interno_no_se_toma_por_el_buscado(self):
        d = self.dialogo
        self._identificar()
        enchufar(self.s, "usb1", 1, "1-1", "Bluetooth")     # el 1 es el cableado por dentro: no está en la lista
        d._sondear()
        self.assertTrue(d.buscando)
        self.assertEqual(d.encontrado, "")

    def test_cancelar_deja_el_boton_y_el_texto_como_estaban(self):
        d = self.dialogo
        self._identificar()
        self._identificar()
        self.assertEqual((d.buscando, d.identificar.get_label(), d.estado.get_visible()),
                         (False, "Identify a port", False))
        enchufar(self.s, "usb1", 2, "1-2")
        d._sondear()
        self.assertEqual(d.encontrado, "")                 # ya no se estaba buscando

    def test_buscar_otra_vez_quita_la_marca_anterior(self):
        d = self.dialogo
        self._identificar()
        enchufar(self.s, "usb1", 2, "1-2")
        d._sondear()
        self.assertTrue(d.filas[P2]["caja"].has_css_class("encontrada"))
        self._identificar()
        self.assertFalse(d.filas[P2]["caja"].has_css_class("encontrada"))
        self.assertEqual(d.encontrado, "")
        desenchufar(self.s, "usb1", 3)
        d._sondear()
        self.assertEqual(d.encontrado, P3)
        self.assertTrue(d.filas[P3]["caja"].has_css_class("encontrada"))

    def test_si_un_puerto_estaba_sin_marcar_como_fisico_tambien_se_identifica(self):
        d = self.dialogo
        d.filas[P2]["fisico"].set_active(False)
        self._identificar()
        enchufar(self.s, "usb1", 2, "1-2")
        d._sondear()
        self.assertEqual(d.encontrado, P2)
        self.assertFalse(d.filas[P2]["fisico"].get_active())          # identificarlo no cambia lo que se dijo
        self.assertEqual(self.ajustes.puertos_usuario, {P2: {"fisico": False}})

    def test_si_leer_los_puertos_falla_mientras_se_busca_no_se_rompe(self):
        d = self.dialogo
        self._identificar()
        d.leer = mock.Mock(side_effect=OSError("sin sysfs"))
        self.assertTrue(d._sondear())
        self.assertTrue(d.buscando)


    def test_cerrar_vuelve_a_configuracion_y_para_el_reloj(self):
        d = self.dialogo
        self.assertNotEqual(d._temporizador, 0)
        d._salir()
        self.assertEqual((d._temporizador, self.fin), (0, [1]))

    def test_si_el_dialogo_ya_no_esta_en_la_ventana_el_reloj_se_para_solo(self):
        self.ventana.set_child(None)
        self.assertFalse(self.dialogo._sondear())
        self.assertEqual(self.dialogo._temporizador, 0)

    def test_si_leer_los_puertos_falla_el_dialogo_se_abre_vacio(self):
        from gi.repository import Gtk

        from confusb import editorpuertos
        d = editorpuertos.PuertosDialogo(Gtk.Overlay(), lambda: None, leer=mock.Mock(side_effect=OSError("sin sysfs")))
        self.addCleanup(lambda: d._temporizador and GLib.source_remove(d._temporizador))
        ventana = Gtk.Window()
        ventana.set_child(d)
        self.assertEqual(d.filas, {})
        self.assertTrue(d._sondear())            # sigue vivo: sin puertos, pero sin romperse


@CON_PANTALLA
class PruebasVentana(GtkBase):
    """La ventana principal: los puertos que no son físicos no se enseñan (ni se ofrecen), y se dice cuántos hay."""

    def pintar(self, datos):
        from gi.repository import Gtk

        from confusb import ui
        tarjeta = []
        ventana = SimpleNamespace(caja_mejoras=Gtk.Box(), panel=SimpleNamespace(poner_puertos=tarjeta.append))
        self.ajustes.valores["puertos_usuario"] = datos
        ui.DevicesWindow.pintar_puertos(ventana, [info("1-3", 480, "2.10", {0x08}, "Portable SSD")], self.leer())
        return ventana, tarjeta[0]

    def test_sin_datos_se_cuentan_todos_y_no_hay_nota(self):
        ventana, tarjeta = self.pintar({})
        textos = self.textos(tarjeta)
        self.assertIn("1 free of 3 · USB 3: 1 free of 1", textos)
        self.assertFalse(any(t.startswith("Hidden ports") for t in textos))
        self.assertIsNotNone(ventana.caja_mejoras.get_first_child())          # el consejo del disco

    def test_un_puerto_no_fisico_no_se_enseña_ni_se_cuenta_ni_se_ofrece_y_se_dice(self):
        ventana, tarjeta = self.pintar({P2: {"fisico": False}})
        textos = self.textos(tarjeta)
        self.assertIn("0 free of 2", textos)
        self.assertIn("Hidden ports: 1", textos)
        self.assertNotIn("Rear · Left (Bus 1, port 2)", " ".join(textos))
        self.assertNotIn("USB 3.1", textos)                              # su casilla no está
        self.assertIsNone(ventana.caja_mejoras.get_first_child())        # y el consejo que mandaba allí ya no sale

    def test_aunque_le_llegue_algo_por_dentro_un_puerto_no_fisico_sigue_sin_enseñarse(self):
        enchufar(self.s, "usb1", 2, "1-2", "Internal RGB controller")
        _ventana, tarjeta = self.pintar({P2: {"fisico": False}})
        textos = self.textos(tarjeta)
        self.assertNotIn("Internal RGB controller", textos)
        self.assertIn("Hidden ports: 1", textos)
        self.assertIn("0 free of 2", textos)

    def test_la_ubicacion_que_dice_el_usuario_sale_en_la_casilla(self):
        _ventana, tarjeta = self.pintar({P2: {"lugar": "front"}, P5: {"lugar": "back"}})
        textos = self.textos(tarjeta)
        self.assertIn("Front (Bus 1, port 2)", textos)
        self.assertIn("Rear (Bus 1, port 5)", textos)


if __name__ == "__main__":
    unittest.main()
