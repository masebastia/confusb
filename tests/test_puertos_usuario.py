# SPDX-License-Identifier: GPL-3.0-or-later
"""Lo que se sabe de los puertos (si son físicos y dónde están): la clave estable de cada puerto, cómo se aprende solo (un
puerto donde se ve algo enchufado es físico y no hay forma de decir lo contrario), la ubicación que elige el usuario en la
casilla de cada puerto, el fichero donde se guarda y lo que se deja de enseñar (todo con un sysfs falso)."""
import contextlib
import io
import json
import os
import shutil
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

from gi.repository import GLib

from confusb import i18n, preferencias, puertos, servicio

try:
    from .test_puertos import SysfsFalso, equipo, info
except ImportError:          # «unittest discover -s tests» (como en la construcción del paquete): sin paquete «tests»
    from test_puertos import SysfsFalso, equipo, info

CON_PANTALLA = unittest.skipUnless(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"),
                                   "necesita una pantalla")
P2, P3, P5 = "0000:02:00.0#2", "0000:02:00.0#3", "0000:02:00.0#5"      # claves de los puertos de «equipo()»
LEER_PUERTOS = puertos.leer_puertos      # la de verdad (hay pruebas que la sustituyen por otra)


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
        return LEER_PUERTOS(self.s.raiz)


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
    def test_un_puerto_sin_nada_enchufado_y_sin_historia_no_se_da_por_fisico(self):
        lista = puertos.ajustar(self.leer(), {})
        estado = {p.numero: p.fisico for p in lista}
        self.assertEqual(estado, {1: True, 2: False, 3: True, 5: True})      # el 1 es interno (ni se mira); el 2 está libre
        p2 = next(p for p in lista if p.clave == P2)
        self.assertFalse(p2.usable)
        self.assertFalse(p2.libre)
        r = puertos.resumir(lista)
        self.assertEqual((r.total, r.libres, r.libres_usb3, r.total_usb3), (2, 0, 0, 0))      # solo los usados

    def test_un_puerto_con_algo_enchufado_es_fisico_sin_que_nadie_lo_diga(self):
        lista = puertos.ajustar(self.leer(), {})
        self.assertTrue(all(p.fisico for p in lista if p.ocupante))

    def test_un_puerto_que_se_uso_alguna_vez_sigue_siendo_fisico_al_quedar_libre(self):
        lista = puertos.ajustar(self.leer(), {P2: {"fisico": True}})
        p2 = next(p for p in lista if p.clave == P2)
        self.assertTrue(p2.libre)
        r = puertos.resumir(lista)
        self.assertEqual((r.total, r.libres, r.libres_usb3), (3, 1, 1))

    def test_no_hay_forma_de_decir_que_un_puerto_en_uso_no_es_fisico(self):
        lista = puertos.ajustar(self.leer(), {P3: {"fisico": False}})
        self.assertTrue(next(p for p in lista if p.clave == P3).usable)
        lista = puertos.ajustar(self.leer(), {P2: {"fisico": False}})          # y uno sin usar no lo es por mucho que se diga
        self.assertFalse(next(p for p in lista if p.clave == P2).usable)

    def test_los_puertos_internos_y_los_de_un_hub_no_se_tocan(self):
        self.s.hub("1-3", 480, 2, producto="Generic Hub")
        self.s.puerto("1-3", 1)
        lista = puertos.ajustar(self.leer(), {})
        self.assertTrue(next(p for p in lista if p.interno).fisico)               # nunca se enseña igualmente
        self.assertTrue(all(p.fisico for p in lista if p.externo))                # existe porque el hub lo tiene
        self.assertTrue(all(p.usable for p in lista if p.externo))

    def test_la_ubicacion_del_usuario_sustituye_a_la_del_firmware(self):
        antes = {p.numero: p.etiqueta for p in self.leer()}
        self.assertEqual((antes[2], antes[5]), ("Rear · Left", "Front · Left"))      # lo que dice el firmware
        lista = puertos.ajustar(self.leer(), {P2: {"lugar": "front"}, P5: {"lugar": "back"}})
        etiquetas = {p.numero: p.etiqueta for p in lista}
        self.assertEqual((etiquetas[2], etiquetas[5]), ("Front", "Rear"))
        self.assertEqual(etiquetas[3], antes[3])                                       # el resto, igual
        self.assertEqual({p.numero: p.nombre_completo for p in lista}[2], "Front (Bus 1, port 2)")

    def test_datos_raros_se_ignoran(self):
        lista = puertos.ajustar(self.leer(), {P2: "no", P3: {"fisico": "no", "lugar": "arriba"}, "otro": {"fisico": True}})
        self.assertEqual({p.numero: p.fisico for p in lista}, {1: True, 2: False, 3: True, 5: True})
        self.assertEqual([p.lugar for p in lista], [p.lugar for p in self.leer()])

    def test_un_aparato_en_un_puerto_sin_usar_no_se_aconseja_mover_alli(self):
        disco = info("1-3", 480, "2.10", {0x08}, "Portable SSD")      # en el puerto 3 (solo USB 2); el 2 es USB 3 libre
        (m,) = puertos.mejoras([disco], puertos.ajustar(self.leer(), {P2: {"fisico": True}}))
        self.assertIn("Bus 1, port 2", m.texto)
        # el USB 3 libre no se ha usado nunca: no se manda allí (no queda ninguno)
        self.assertEqual(puertos.mejoras([disco], puertos.ajustar(self.leer(), {})), [])


class PruebasSituar(unittest.TestCase):
    def test_se_guarda_la_ubicacion_y_sin_indicar_la_quita(self):
        d = puertos.situar({}, P3, "front")
        self.assertEqual(d, {P3: {"lugar": "front"}})
        d = puertos.situar(d, P3, "back")
        self.assertEqual(d, {P3: {"lugar": "back"}})
        d = puertos.situar(d, P3, "")                              # sin indicar: no queda nada de ese puerto
        self.assertEqual(d, {})

    def test_no_toca_lo_que_se_le_da_y_conserva_lo_demas(self):
        antes = {P2: {"fisico": True}, P3: {"fisico": True, "lugar": "back"}}
        copia = {k: dict(v) for k, v in antes.items()}
        d = puertos.situar(antes, P3, "")
        self.assertEqual(antes, copia)
        self.assertEqual(d, {P2: {"fisico": True}, P3: {"fisico": True}})          # que se ha usado, no se olvida

    def test_un_lugar_desconocido_no_se_guarda(self):
        self.assertEqual(puertos.situar({}, P2, "arriba"), {})


class PruebasAprender(Base):
    def test_los_puertos_con_algo_enchufado_se_dan_por_fisicos(self):
        self.assertEqual(puertos.aprender(self.leer(), {}), {P3: {"fisico": True}, P5: {"fisico": True}})

    def test_lo_que_no_se_ha_usado_no_se_aprende(self):
        self.assertNotIn(P2, puertos.aprender(self.leer(), {}))

    def test_conserva_la_ubicacion_que_ya_se_habia_dicho(self):
        d = puertos.aprender(self.leer(), {P5: {"lugar": "front"}})
        self.assertEqual(d[P5], {"fisico": True, "lugar": "front"})

    def test_un_no_de_versiones_anteriores_no_impide_aprenderlo(self):
        d = puertos.aprender(self.leer(), {P3: {"fisico": False}})
        self.assertEqual(d[P3], {"fisico": True})

    def test_no_aprende_de_los_internos_ni_de_los_hubs(self):
        enchufar(self.s, "usb1", 1, "1-1", "Bluetooth")                   # el 1 está cableado por dentro
        self.s.hub("1-3", 480, 2, producto="Generic Hub")
        self.s.puerto("1-3", 1, ocupante="1-3.1")
        self.s.dispositivo("1-3.1", 480, producto="Teclado del hub")
        self.assertEqual(sorted(puertos.aprender(self.leer(), {})), [P3, P5])

    def test_si_no_hay_nada_nuevo_devuelve_el_mismo_diccionario(self):
        d = {P3: {"fisico": True}, P5: {"fisico": True}}
        self.assertIs(puertos.aprender(self.leer(), d), d)

    def test_no_toca_lo_que_se_le_da(self):
        d: dict = {P5: {"lugar": "front"}}
        puertos.aprender(self.leer(), d)
        self.assertEqual(d, {P5: {"lugar": "front"}})


class PruebasPreferencia(unittest.TestCase):
    def setUp(self):
        i18n.activar("en")
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        parche = mock.patch.object(GLib, "get_user_config_dir", return_value=self.tmp.name)
        parche.start()
        self.addCleanup(parche.stop)
        self.carpeta = os.path.join(self.tmp.name, "confusb")

    def test_por_defecto_no_hay_nada_dicho_ni_se_crea_el_fichero(self):
        p = preferencias.Preferencias()
        self.assertEqual(p.datos_puertos(), {})
        self.assertFalse(os.path.exists(p.ruta_puertos))
        self.assertEqual(os.path.dirname(p.ruta_puertos), os.path.dirname(p.ruta))        # junto a ajustes.json

    def test_se_guarda_y_se_lee_en_el_otro_proceso(self):
        preferencias.Preferencias().modificar_puertos(lambda d: puertos.situar(d, P2, "front"))
        self.assertEqual(preferencias.Preferencias().datos_puertos(), {P2: {"lugar": "front"}})

    def test_dos_procesos_no_se_pisan_lo_que_aprenden(self):
        """El servicio y la ventana escriben el mismo fichero: cada uno parte de lo que haya en el disco, no de lo que cargó."""
        s = equipo_pci()
        self.addCleanup(s.borrar)
        self.addCleanup(shutil.rmtree, s.raiz + ".dev", True)
        servicio_, ventana = preferencias.Preferencias(), preferencias.Preferencias()
        ventana.datos_puertos()                                                     # (la ventana ya lo había mirado)
        servicio_.modificar_puertos(lambda d: puertos.aprender(LEER_PUERTOS(s.raiz), d))
        ventana.modificar_puertos(lambda d: puertos.situar(d, P2, "front"))
        self.assertEqual(servicio_.datos_puertos(), {P2: {"lugar": "front"}, P3: {"fisico": True}, P5: {"fisico": True}})

    def test_cambiar_los_ajustes_no_toca_los_puertos_ni_al_reves(self):
        p = preferencias.Preferencias()
        p.modificar_puertos(lambda d: puertos.situar(d, P2, "back"))
        antes = os.path.getmtime(p.ruta_puertos)
        p.cambiar(opacidad=50)
        p.restablecer()
        self.assertEqual(os.path.getmtime(p.ruta_puertos), antes)
        self.assertEqual(p.datos_puertos(), {P2: {"lugar": "back"}})
        with open(p.ruta) as f:
            self.assertNotIn("puertos_usuario", json.load(f))

    def test_aprender_puertos_solo_escribe_si_hay_algo_nuevo(self):
        s = equipo_pci()
        self.addCleanup(s.borrar)
        self.addCleanup(shutil.rmtree, s.raiz + ".dev", True)
        lista = puertos.leer_puertos(s.raiz)
        p = preferencias.Preferencias()
        self.assertEqual(p.aprender_puertos(lista), {P3: {"fisico": True}, P5: {"fisico": True}})
        antes = os.stat(p.ruta_puertos).st_mtime_ns
        self.assertEqual(p.aprender_puertos(lista), {P3: {"fisico": True}, P5: {"fisico": True}})
        self.assertEqual(os.stat(p.ruta_puertos).st_mtime_ns, antes)

    def test_un_fichero_con_basura_se_ignora(self):
        p = preferencias.Preferencias()
        os.makedirs(self.carpeta, exist_ok=True)
        casos = [
            (3, {}), ("x", {}), ([P2], {}),
            ({P2: 3, "": {"fisico": True}, "x" * 500: {"fisico": True}}, {}),
            ({P2: {"fisico": "si", "lugar": "arriba"}}, {}),
            ({P2: {"fisico": False}, P3: {"fisico": False, "lugar": "back"}}, {P3: {"lugar": "back"}}),    # el «no» ya no existe
            ({P2: {"fisico": True, "lugar": "back", "otra": 1}, P3: {"lugar": "front"}},
             {P2: {"fisico": True, "lugar": "back"}, P3: {"lugar": "front"}}),
        ]
        for crudo, esperado in casos:
            with open(p.ruta_puertos, "w") as f:
                json.dump(crudo, f)
            self.assertEqual(p.datos_puertos(), esperado, crudo)
        with open(p.ruta_puertos, "w") as f:
            f.write("{no es json")
        self.assertEqual(p.datos_puertos(), {})

    def test_los_ajustes_de_la_version_en_desarrollo_pasan_al_fichero_nuevo(self):
        os.makedirs(self.carpeta)
        with open(os.path.join(self.carpeta, "ajustes.json"), "w") as f:
            json.dump({"puertos_usuario": {P2: {"fisico": False}, P5: {"lugar": "front"}}, "opacidad": 55}, f)
        p = preferencias.Preferencias()
        self.assertEqual(p.datos_puertos(), {P5: {"lugar": "front"}})        # el «no» de entonces ya no vale
        self.assertEqual(p.opacidad, 55)
        # y no pisa lo que ya hubiera en el fichero nuevo
        p.modificar_puertos(lambda d: puertos.situar(d, P5, "back"))
        preferencias.Preferencias().recargar()
        self.assertEqual(preferencias.Preferencias().datos_puertos()[P5], {"lugar": "back"})

    def test_un_confusb_reabierto_como_administrador_parte_de_lo_que_se_sabia(self):
        origen = os.path.join(self.tmp.name, "origen")
        os.makedirs(origen)
        with open(os.path.join(origen, "ajustes.json"), "w") as f:
            json.dump({"opacidad": 60}, f)
        with open(os.path.join(origen, "puertos.json"), "w") as f:
            json.dump({P2: {"fisico": True, "lugar": "front"}}, f)
        with mock.patch.dict(os.environ, {"CONFUSB_AJUSTES_ORIGEN": os.path.join(origen, "ajustes.json")}):
            p = preferencias.Preferencias()
        self.assertEqual((p.opacidad, p.datos_puertos()), (60, {P2: {"fisico": True, "lugar": "front"}}))


class PruebasServicio(Base):
    """El servicio aprende los puertos aunque la ventana esté cerrada."""

    def setUp(self):
        super().setUp()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        parche = mock.patch.object(GLib, "get_user_config_dir", return_value=self.tmp.name)
        parche.start()
        self.addCleanup(parche.stop)
        self.prefs = preferencias.Preferencias()
        self.srv = servicio.ServicioApp(self.prefs, mock.Mock(), mock.Mock())

    def test_apunta_los_puertos_donde_hay_algo(self):
        with mock.patch.object(puertos, "leer_puertos", self.leer):
            self.srv.aprender_puertos()
        self.assertEqual(self.prefs.datos_puertos(), {P3: {"fisico": True}, P5: {"fisico": True}})

    def test_al_enchufar_algo_se_apunta_su_puerto(self):
        with mock.patch.object(puertos, "leer_puertos", self.leer):
            self.srv.aprender_puertos()
            enchufar(self.s, "usb1", 2, "1-2", "Flash drive")
            self.srv.aprender_puertos()
        self.assertEqual(set(self.prefs.datos_puertos()), {P2, P3, P5})

    def test_si_no_se_pueden_leer_los_puertos_el_servicio_sigue(self):
        with mock.patch.object(puertos, "leer_puertos", side_effect=OSError("sin sysfs")), \
                contextlib.redirect_stdout(io.StringIO()) as salida:
            self.srv.aprender_puertos()
        self.assertIn("could not learn the ports", salida.getvalue())
        self.assertEqual(self.prefs.datos_puertos(), {})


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


def descendientes(raiz):
    """Todos los widgets que cuelgan de `raiz`."""
    hijo = raiz.get_first_child()
    while hijo is not None:
        yield hijo
        yield from descendientes(hijo)
        hijo = hijo.get_next_sibling()


def casillas(tarjeta):
    """Las casillas de los puertos de una tarjeta (la de «Puertos USB libres» o la de un dispositivo)."""
    return [w for w in descendientes(tarjeta) if w.has_css_class("puerto")]


def ubicacion_de(casilla):
    """El desplegable de la ubicación de la casilla de un puerto, o None."""
    from gi.repository import Gtk
    listas = [w for w in descendientes(casilla) if isinstance(w, Gtk.DropDown)]
    return listas[0] if listas else None


def hay_casilla_de_puerto_fisico(raiz) -> bool:
    """¿Queda algún control para decir que un puerto no es físico?"""
    from gi.repository import Gtk
    return any(isinstance(w, (Gtk.CheckButton, Gtk.Switch)) for w in descendientes(raiz))


def cada_casilla(tarjeta):
    """nombre completo del puerto («Bus 1, port 3») → su casilla."""
    salida = {}
    for c in casillas(tarjeta):
        for texto in GtkBase.textos(c):
            if "Bus " in texto and "port" in texto:
                salida[texto] = c
    return salida


@CON_PANTALLA
class PruebasCasilla(GtkBase):
    """Lo que se enseña de cada puerto: los libres, en la tarjeta «Puertos USB libres» (con su «Ubicación»), y el puerto
    ocupado, dentro de la tarjeta de su dispositivo (que un puerto sea físico se sabe usándolo: no hay nada que marcar)."""

    def tarjeta(self, datos=None):
        from confusb import vistapuertos
        self.cambios = []
        self.lista = puertos.ajustar(self.leer(), datos if datos is not None else puertos.aprender(self.leer(), {}))
        return vistapuertos.tarjeta_puertos(self.lista, lambda *a: self.cambios.append(a))

    def bloque(self, numero):
        """El bloque del puerto con ese número (el del equipo), como lo lleva la tarjeta de su dispositivo."""
        from confusb import vistapuertos
        self.cambios = []
        self.lista = puertos.ajustar(self.leer(), puertos.aprender(self.leer(), {}))
        p = next(p for p in self.lista if p.numero == numero)
        return vistapuertos.bloque_puerto(p, lambda *a: self.cambios.append(a))

    def test_la_tarjeta_solo_lleva_los_puertos_libres(self):
        tarjeta = self.tarjeta({P2: {"fisico": True}})                       # el 2, libre, ya se ha usado alguna vez
        self.assertEqual(sorted(cada_casilla(tarjeta)), ["Rear · Left (Bus 1, port 2)"])
        textos = self.textos(tarjeta)
        self.assertEqual(textos[0], "Free USB ports")
        self.assertIn("1 free of 3 · USB 3: 1 free of 1", textos)
        self.assertIn("Free", textos)
        self.assertNotIn("Front · Left (Bus 1, port 5)", textos)              # los ocupados están en su dispositivo
        self.assertFalse([t for t in textos if "Keyboard" in t or "SSD" in t])
        self.assertFalse(hay_casilla_de_puerto_fisico(tarjeta))

    def test_si_no_queda_ninguno_libre_lo_dice(self):
        tarjeta = self.tarjeta()
        self.assertEqual(casillas(tarjeta), [])
        textos = self.textos(tarjeta)
        self.assertIn("0 free of 2", textos)
        self.assertIn("Every port is in use.", textos)

    def test_la_ubicacion_sale_elegida_con_lo_que_dice_el_firmware_o_el_usuario(self):
        # el firmware dice «detrás» en el puerto 2
        c = cada_casilla(self.tarjeta({P2: {"fisico": True}}))["Rear · Left (Bus 1, port 2)"]
        self.assertEqual(ubicacion_de(c).get_selected(), 2)
        self.assertIn("Location", self.textos(c))
        # y lo del usuario manda
        c = cada_casilla(self.tarjeta({P2: {"fisico": True, "lugar": "front"}}))["Front (Bus 1, port 2)"]
        self.assertEqual(ubicacion_de(c).get_selected(), 1)

    def test_los_puertos_libres_de_un_hub_no_llevan_ubicacion_y_van_bajo_su_hub(self):
        self.s.hub("1-3", 480, 2, producto="Generic Hub")
        self.s.puerto("1-3", 1)
        tarjeta = self.tarjeta()
        (c,) = casillas(tarjeta)
        self.assertIsNone(ubicacion_de(c))
        self.assertIn("On the hub «Generic Hub»", self.textos(tarjeta))

    def test_construir_la_tarjeta_no_cambia_nada(self):
        self.tarjeta({P2: {"fisico": True}})
        self.bloque(3)
        self.assertEqual(self.cambios, [])

    def test_elegir_la_ubicacion_avisa_de_que_puerto_y_que_se_eligio(self):
        c = cada_casilla(self.tarjeta({P2: {"fisico": True}}))["Rear · Left (Bus 1, port 2)"]
        ubicacion_de(c).set_selected(1)
        ubicacion_de(c).set_selected(0)
        self.assertEqual(self.cambios, [(P2, "front"), (P2, "")])

    def test_los_puertos_sin_usar_no_se_enseñan_y_se_dice_cuantos_son(self):
        textos = self.textos(self.tarjeta())
        self.assertIn("A port is shown once something has been plugged into it. Ports not used yet: 1", textos)

    def test_sin_puertos_sin_usar_solo_se_explica_cuando_se_enseña(self):
        textos = self.textos(self.tarjeta({P2: {"fisico": True}}))
        self.assertIn("A port is shown once something has been plugged into it.", textos)

    def test_el_bloque_del_dispositivo_lleva_tipo_velocidad_ubicacion_y_el_selector(self):
        bloque = self.bloque(3)                         # el del disco: un puerto USB 2 donde el firmware dice «detrás»
        textos = self.textos(bloque)
        self.assertEqual(textos[:3], ["Plugged into", "USB 2.0", "480 Mb/s"])
        self.assertIn("Running at USB 2.0 · 480 Mb/s", textos)
        self.assertIn("Rear · Right (Bus 1, port 3)", textos)
        self.assertIn("Location", textos)
        self.assertEqual(ubicacion_de(bloque).get_selected(), 2)
        self.assertNotIn("Free", textos)
        self.assertNotIn("Portable SSD", textos)        # el nombre ya está en la tarjeta del dispositivo: no se repite

    def test_elegir_la_ubicacion_en_el_bloque_del_dispositivo_avisa(self):
        bloque = self.bloque(5)
        ubicacion_de(bloque).set_selected(2)
        self.assertEqual(self.cambios, [(P5, "back")])

    def test_el_bloque_de_un_puerto_de_un_hub_no_lleva_ubicacion(self):
        from confusb import vistapuertos
        self.s.hub("1-3", 480, 2, producto="Generic Hub")
        self.s.puerto("1-3", 2, ocupante="1-3.2")
        self.s.dispositivo("1-3.2", 480, " 2.00", "Pen drive")
        p = next(p for p in self.leer() if p.externo and p.ocupante)
        self.assertIsNone(ubicacion_de(vistapuertos.bloque_puerto(p, lambda *a: None)))


@CON_PANTALLA
class PruebasVentana(GtkBase):
    """La ventana principal con un sysfs falso: aprende sola los puertos que se usan, enseña cada puerto ocupado en la
    tarjeta de su dispositivo, deja los libres en la tarjeta de puertos y obedece a la ubicación."""

    def setUp(self):
        from gi.repository import Gtk

        from confusb import ui
        from confusb.componentes import FilaDeTarjetas
        super().setUp()
        self.tarjetas = []

        class Ventana:
            pintar = ui.DevicesWindow.pintar
            pintar_puertos = ui.DevicesWindow.pintar_puertos
            _cambiar_puerto = ui.DevicesWindow._cambiar_puerto
            tarjeta_dispositivo = ui.DevicesWindow.tarjeta_dispositivo
            arbol_en_tarjeta = ui.DevicesWindow.arbol_en_tarjeta
            pulsado_dentro = staticmethod(ui.DevicesWindow.pulsado_dentro)
            clic_en_emergente = staticmethod(ui.DevicesWindow.clic_en_emergente)
            _ultima_lectura = None
            al_abrir = staticmethod(lambda ruta: None)
        self.ventana = Ventana()
        self.ventana.pies = []
        self.ventana.fila = FilaDeTarjetas()
        self.ventana.caja_mejoras = Gtk.Box()
        self.ventana.panel = SimpleNamespace(poner_puertos=self.tarjetas.append)
        self.disco = info("1-3", 480, "2.10", {0x08}, "Portable SSD")
        self.teclado = info("1-5", 1.5, "1.10", {0x03}, "USB Keyboard")
        self.lista = [self.disco, self.teclado]

    def pintar(self, lista=None):
        """Pinta con lo que hay en el sysfs falso y devuelve la tarjeta de puertos."""
        self.ventana.pintar(self.lista if lista is None else lista, self.leer())
        return self.tarjetas[-1]

    def de(self, titulo):
        """La tarjeta del dispositivo con ese nombre, de la fila."""
        (c,) = [c for c in self.ventana.fila.items if titulo in self.textos(c)]
        return c

    def soltar(self):
        """Deja que corran las tareas que la ventana deja para después (rehacer las tarjetas tras un clic)."""
        contexto = GLib.MainContext.default()
        while contexto.pending():
            contexto.iteration(False)
        return self.tarjetas[-1]

    def datos(self):
        return self.ajustes.datos_puertos()

    def test_lo_que_esta_en_uso_aparece_solo_y_lo_que_nunca_se_uso_no(self):
        tarjeta = self.pintar()
        textos = self.textos(tarjeta)
        self.assertIn("0 free of 2", textos)                                   # el 3 y el 5; el 2 no se ha usado
        self.assertIn("A port is shown once something has been plugged into it. Ports not used yet: 1", textos)
        self.assertEqual(self.datos(), {P3: {"fisico": True}, P5: {"fisico": True}})      # y queda apuntado
        self.assertIsNone(self.ventana.caja_mejoras.get_first_child())         # el USB 3 libre no se ha usado: no se ofrece
        self.assertFalse(hay_casilla_de_puerto_fisico(tarjeta))
        self.assertEqual(casillas(tarjeta), [])                                # los dos que se usan están en su dispositivo

    def test_cada_puerto_ocupado_se_cuenta_en_la_tarjeta_de_su_dispositivo(self):
        self.pintar()
        disco, teclado = self.de("Portable SSD"), self.de("USB Keyboard")
        self.assertIn("Rear · Right (Bus 1, port 3)", self.textos(disco))
        self.assertIn("Front · Left (Bus 1, port 5)", self.textos(teclado))
        self.assertIn("Running at USB 2.0 · 480 Mb/s", self.textos(disco))
        self.assertIn("Running at USB 1.0 · 1.5 Mb/s", self.textos(teclado))
        for tarjeta in (disco, teclado):
            self.assertIn("Plugged into", self.textos(tarjeta))
            self.assertEqual(len([c for c in casillas(tarjeta)]), 1)
            self.assertIsNotNone(ubicacion_de(tarjeta))

    def test_un_puerto_libre_pasa_de_la_tarjeta_de_puertos_a_la_del_dispositivo_que_se_enchufa(self):
        os.makedirs(os.path.dirname(self.ajustes.ruta_puertos), exist_ok=True)
        with open(self.ajustes.ruta_puertos, "w") as f:
            json.dump({P2: {"fisico": True}}, f)                               # el 2 ya se había usado alguna vez
        tarjeta = self.pintar()
        self.assertEqual(list(cada_casilla(tarjeta)), ["Rear · Left (Bus 1, port 2)"])
        self.assertIn("1 free of 3 · USB 3: 1 free of 1", self.textos(tarjeta))
        self.assertEqual(len(self.ventana.fila.items), 2)
        # se enchufa algo en él
        enchufar(self.s, "usb1", 2, "1-2", "Flash drive", velocidad=5000)
        tarjeta = self.pintar(self.lista + [info("1-2", 5000, "3.00", {0x08}, "Flash drive")])
        self.assertEqual(casillas(tarjeta), [])                                # ya no está entre los libres…
        self.assertIn("0 free of 3 · USB 3: 0 free of 1", self.textos(tarjeta))
        nueva = self.de("Flash drive")                                         # …sino en la tarjeta de su dispositivo
        self.assertIn("Rear · Left (Bus 1, port 2)", self.textos(nueva))
        self.assertIn("Running at USB 3.0 · 5 Gb/s", self.textos(nueva))
        self.assertEqual(len(self.ventana.fila.items), 3)

    def test_un_puerto_usado_sigue_ahi_al_desenchufar(self):
        self.pintar()
        desenchufar(self.s, "usb1", 5)
        tarjeta = self.pintar([self.disco])
        textos = self.textos(tarjeta)
        self.assertIn("1 free of 2", textos)                                   # el 5 ahora libre, y se cuenta
        self.assertEqual(list(cada_casilla(tarjeta)), ["Front · Left (Bus 1, port 5)"])
        self.assertIn("Free", textos)
        self.assertEqual(len(self.ventana.fila.items), 1)                      # y la tarjeta del teclado ya no está

    def test_enchufar_algo_en_un_puerto_nuevo_lo_hace_aparecer(self):
        self.pintar()
        enchufar(self.s, "usb1", 2, "1-2", "Flash drive")
        tarjeta = self.pintar(self.lista + [info("1-2", 480, "2.00", {0x08}, "Flash drive")])
        self.assertEqual(set(self.datos()), {P2, P3, P5})
        self.assertFalse([t for t in self.textos(tarjeta) if "not used yet" in t])      # ya no queda ninguno sin usar
        self.assertIn("Plugged into", self.textos(self.de("Flash drive")))

    def test_aunque_algo_interno_se_comunique_con_un_puerto_aparece_como_usado(self):
        """Ya no hay forma de esconder un puerto: lo que se ve en uso es un puerto."""
        enchufar(self.s, "usb1", 2, "1-2", "Internal RGB controller")
        tarjeta = self.pintar(self.lista + [info("1-2", 480, "2.00", {0xFF}, "Internal RGB controller")])
        self.assertIn("0 free of 3 · USB 3: 0 free of 1", self.textos(tarjeta))
        self.assertIn("Plugged into", self.textos(self.de("Internal RGB controller")))

    def test_lo_que_va_en_un_puerto_cableado_por_dentro_no_lleva_el_bloque_del_puerto(self):
        enchufar(self.s, "usb1", 1, "1-1", "Integrated camera")
        self.pintar(self.lista + [info("1-1", 480, "2.00", {0x0E}, "Integrated camera")])
        self.assertNotIn("Plugged into", self.textos(self.de("Integrated camera")))
        self.assertIn("Plugged into", self.textos(self.de("Portable SSD")))

    def test_un_no_antiguo_en_los_datos_no_esconde_nada(self):
        os.makedirs(os.path.dirname(self.ajustes.ruta_puertos), exist_ok=True)
        with open(self.ajustes.ruta_puertos, "w") as f:
            json.dump({P3: {"fisico": False, "lugar": "front"}}, f)
        tarjeta = self.pintar()
        self.assertIn("0 free of 2", self.textos(tarjeta))
        self.assertIn("Front (Bus 1, port 3)", self.textos(self.de("Portable SSD")))   # y la ubicación que se eligió, se respeta
        self.assertEqual(self.datos()[P3], {"fisico": True, "lugar": "front"})

    def test_elegir_la_ubicacion_se_guarda_y_sale_en_la_tarjeta_del_dispositivo(self):
        self.pintar()
        ubicacion_de(self.de("Portable SSD")).set_selected(1)
        self.soltar()
        self.assertEqual(self.datos()[P3], {"fisico": True, "lugar": "front"})
        self.assertIn("Front (Bus 1, port 3)", self.textos(self.de("Portable SSD")))   # las tarjetas se han rehecho
        self.assertEqual(len(self.ventana.fila.items), 2)

    @staticmethod
    def clics(w):
        """Los gestos de clic de un widget."""
        from gi.repository import Gtk
        controles = w.observe_controllers()
        return [controles.get_item(i) for i in range(controles.get_n_items())
                if isinstance(controles.get_item(i), Gtk.GestureClick)]

    def test_el_clic_en_el_desplegable_de_la_tarjeta_no_abre_el_dispositivo_ni_se_le_quita(self):
        """El desplegable de la ubicación (y su lista, que es un menú emergente) vive dentro de la tarjeta, que se abre
        al pulsarla. Un gesto que reclamara el clic en el bloque cancelaría el del propio desplegable (no se podía
        elegir «Frontal»): la tarjeta, en cambio, comprueba de dónde viene el clic y no se abre si es de un emergente."""
        from gi.repository import Gtk
        abiertos = []
        self.ventana.al_abrir = abiertos.append
        ventana = Gtk.Window(default_width=1400, default_height=600, child=self.ventana.fila)
        ventana.present()
        self.addCleanup(ventana.destroy)
        self.pintar()
        bucle = GLib.MainLoop()
        GLib.timeout_add(300, bucle.quit)
        bucle.run()
        tarjeta = self.de("Portable SSD")
        for casilla in casillas(tarjeta):                     # ni la casilla ni su bloque reclaman el clic por su cuenta
            self.assertEqual(self.clics(casilla), [])
            self.assertEqual(self.clics(casilla.get_parent()), [])
        (abre,) = self.clics(tarjeta)
        abre.emit("released", 1, 5.0, 5.0)                    # un clic en la tarjeta la abre
        self.assertEqual(abiertos, ["/sys/bus/usb/devices/1-3"])

        superficie = tarjeta.get_native().get_surface()
        del_mismo_sitio = SimpleNamespace(get_current_event=lambda: SimpleNamespace(get_surface=lambda: superficie))
        de_un_emergente = SimpleNamespace(get_current_event=lambda: SimpleNamespace(get_surface=lambda: object()))
        self.assertFalse(self.ventana.clic_en_emergente(del_mismo_sitio, tarjeta, 5.0, 5.0))
        self.assertTrue(self.ventana.clic_en_emergente(de_un_emergente, tarjeta, 5.0, 5.0))      # otra superficie
        # el que cae sobre el desplegable (un emergente sin superficie propia) tampoco es de la tarjeta
        ok, caja = ubicacion_de(tarjeta).compute_bounds(tarjeta)
        self.assertTrue(ok)
        self.assertTrue(self.ventana.clic_en_emergente(
            del_mismo_sitio, tarjeta, caja.get_x() + caja.get_width() / 2, caja.get_y() + caja.get_height() / 2))

    def test_si_los_puertos_no_se_pueden_guardar_las_tarjetas_salen_igual(self):
        with mock.patch.object(preferencias.Preferencias, "_escribir_puertos", lambda *a: None):
            self.pintar()
        self.assertEqual(len(self.ventana.fila.items), 2)
        self.assertEqual(len(casillas(self.de("Portable SSD"))), 1)


if __name__ == "__main__":
    unittest.main()
