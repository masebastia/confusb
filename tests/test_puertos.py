# SPDX-License-Identifier: GPL-3.0-or-later
"""Puertos USB libres, su tipo y los dispositivos que podrían ir mejor conectados (con un sysfs falso)."""
import os
import shutil
import tempfile
import unittest
from unittest import mock

from gi.repository import GLib

from confusb import i18n, preferencias, puertos
from confusb.usbinfo import DeviceInfo


def escribir(ruta, texto):
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    with open(ruta, "w") as f:
        f.write(texto + "\n")


class SysfsFalso:
    """Un árbol mínimo de /sys/bus/usb/devices: hubs con sus puertos, parejas USB 2 / USB 3 y dispositivos."""

    def __init__(self):
        self.raiz = tempfile.mkdtemp()

    def borrar(self):
        shutil.rmtree(self.raiz, ignore_errors=True)

    def hub(self, nombre, velocidad, puertos_n, producto=None):
        escribir(f"{self.raiz}/{nombre}/speed", str(velocidad))
        escribir(f"{self.raiz}/{nombre}/maxchild", str(puertos_n))
        if producto:
            escribir(f"{self.raiz}/{nombre}/product", producto)

    def puerto(self, hub, n, conexion="hotplug", pareja=None, ocupante=None, lugar=None):
        base = f"{self.raiz}/{hub}/{self._interfaz(hub)}/{hub}-port{n}"
        escribir(f"{base}/connect_type", conexion)
        if pareja:
            os.symlink(f"../../../{pareja[0]}/{self._interfaz(pareja[0])}/{pareja[0]}-port{pareja[1]}", f"{base}/peer")
        if ocupante:
            os.symlink(f"../../{ocupante}", f"{base}/device")
        for clave, valor in zip(("panel", "horizontal_position", "vertical_position"), lugar or ()):
            escribir(f"{base}/physical_location/{clave}", valor)

    def dispositivo(self, nombre, velocidad, version=" 2.00", producto=""):
        escribir(f"{self.raiz}/{nombre}/speed", str(velocidad))
        escribir(f"{self.raiz}/{nombre}/version", version)
        if producto:
            escribir(f"{self.raiz}/{nombre}/product", producto)

    @staticmethod
    def _interfaz(hub):
        return f"{hub[3:]}-0:1.0" if hub.startswith("usb") else f"{hub}:1.0"


def equipo():
    """Un equipo de sobremesa parecido al real: un conector con USB 2 y 3 libre, otro ocupado por un disco a velocidad
    USB 2, uno solo USB 2, uno cableado por dentro y otro sin usar."""
    s = SysfsFalso()
    s.hub("usb1", 480, 5)
    s.hub("usb2", 10000, 2)
    s.puerto("usb1", 1, conexion="hardwired", pareja=("usb2", 1))
    s.puerto("usb1", 2, pareja=("usb2", 2), lugar=("back", "left", "center"))
    s.puerto("usb1", 3, ocupante="1-3", lugar=("back", "right", "center"))
    s.puerto("usb1", 4, conexion="not used")
    s.puerto("usb1", 5, ocupante="1-5", lugar=("front", "left", "center"))
    s.puerto("usb2", 1, conexion="hardwired", pareja=("usb1", 1))
    s.puerto("usb2", 2, pareja=("usb1", 2))
    s.dispositivo("1-3", 480, " 2.10", "Portable SSD")
    s.dispositivo("1-5", 1.5, " 1.10", "USB Keyboard")
    return s


class PruebasPuertos(unittest.TestCase):
    def setUp(self):
        i18n.activar("en")
        self.s = equipo()
        self.addCleanup(self.s.borrar)
        self.puertos = puertos.leer_puertos(self.s.raiz)

    def test_el_usb_2_y_el_usb_3_de_un_conector_son_un_solo_puerto(self):
        # 5 puertos USB 2 + 2 USB 3 = 5 conectores, menos el «no usado»
        self.assertEqual([(p.hub, p.numero) for p in self.puertos], [("usb1", 1), ("usb1", 2), ("usb1", 3), ("usb1", 5)])
        usb3 = next(p for p in self.puertos if p.numero == 2)
        self.assertEqual((usb3.tipo, usb3.velocidad_texto, len(usb3.enlaces)), ("USB 3.1", "10 Gb/s", 2))

    def test_los_puertos_solo_usb_2_se_dicen_usb_2(self):
        p = next(p for p in self.puertos if p.numero == 3)
        self.assertEqual((p.tipo, p.velocidad_texto, p.es_usb3), ("USB 2.0", "480 Mb/s", False))

    def test_libres_ocupados_e_internos(self):
        estado = {p.numero: (p.libre, p.interno, p.ocupante) for p in self.puertos}
        self.assertEqual(estado[1], (False, True, ""))              # cableado por dentro: no se puede usar
        self.assertEqual(estado[2], (True, False, ""))
        self.assertEqual(estado[3], (False, False, "1-3"))
        r = puertos.resumir(self.puertos)
        self.assertEqual((r.total, r.libres, r.total_usb3, r.libres_usb3), (3, 1, 1, 1))

    def test_la_ubicacion_solo_se_dice_si_distingue_los_puertos(self):
        etiquetas = {p.numero: p.etiqueta for p in self.puertos}
        self.assertEqual(etiquetas[2], "Rear · Left")
        self.assertEqual(etiquetas[5], "Front · Left")
        # todos con la misma ubicación (el firmware no distingue): se usa el bus y el número
        s = SysfsFalso()
        self.addCleanup(s.borrar)
        s.hub("usb3", 480, 2)
        s.puerto("usb3", 1, lugar=("top", "left", "upper"))
        s.puerto("usb3", 2, lugar=("top", "left", "upper"))
        p = puertos.leer_puertos(s.raiz)[0]
        self.assertEqual((p.ubicacion, p.etiqueta), ("", "Bus 3, port 1"))

    def test_los_hubs_externos_tienen_sus_puertos(self):
        s = SysfsFalso()
        self.addCleanup(s.borrar)
        s.hub("usb1", 480, 1)
        s.puerto("usb1", 1, ocupante="1-1")
        s.hub("1-1", 480, 2, producto="Generic Hub")
        s.puerto("1-1", 1, ocupante="1-1.1")
        s.puerto("1-1", 2)
        s.dispositivo("1-1.1", 12, producto="Mouse")
        lista = puertos.leer_puertos(s.raiz)
        self.assertEqual([(p.hub, p.numero, p.libre, p.externo) for p in lista],
                         [("usb1", 1, False, False), ("1-1", 1, False, True), ("1-1", 2, True, True)])
        self.assertEqual(lista[1].nombre_hub, "Generic Hub")
        self.assertEqual((lista[1].ocupante, lista[1].velocidad, lista[1].producto), ("1-1.1", 12.0, "Mouse"))

    def test_sin_sysfs_no_hay_puertos(self):
        self.assertEqual(puertos.leer_puertos("/no/existe"), [])


def info(nombre, velocidad, version="2.00", clases=(), titulo="Dispositivo", hub=False):
    d = DeviceInfo(syspath=f"/sys/bus/usb/devices/{nombre}", product=titulo, velocidad=velocidad,
                   usb_version=version, classes=set(clases), dev_class=0x09 if hub else 0)
    return d


class PruebasMejoras(unittest.TestCase):
    def setUp(self):
        i18n.activar("en")
        self.s = equipo()
        self.addCleanup(self.s.borrar)
        self.puertos = puertos.leer_puertos(self.s.raiz)

    def test_disco_que_parece_usb_3_en_un_puerto_usb_2_con_usb_3_libre(self):
        (m,) = puertos.mejoras([info("1-3", 480, "2.10", {0x08}, "Portable SSD")], self.puertos)
        self.assertEqual(m.titulo, "Portable SSD")
        self.assertIn("may be a USB 3 device", m.texto)
        self.assertIn("port or hub that only supports USB 2.0", m.texto)
        self.assertIn("Rear · Left (Bus 1, port 2)", m.texto)       # el puerto USB 3 libre

    def test_disco_usb_3_a_480_en_un_puerto_que_admite_usb_3_apunta_al_cable(self):
        otro = SysfsFalso()
        self.addCleanup(otro.borrar)
        otro.hub("usb1", 480, 1)
        otro.hub("usb2", 5000, 1)
        otro.puerto("usb1", 1, pareja=("usb2", 1), ocupante="1-1")
        otro.puerto("usb2", 1, pareja=("usb1", 1))
        otro.dispositivo("1-1", 480, " 2.10")
        (m,) = puertos.mejoras([info("1-1", 480, "2.10", {0x08})], puertos.leer_puertos(otro.raiz))
        self.assertIn("cable", m.texto)

    def test_un_disco_usb_2_normal_no_genera_consejo(self):
        self.assertEqual(puertos.mejoras([info("1-3", 480, "2.00", {0x08}, "Flash Disk")], self.puertos), [])

    def test_el_nombre_tambien_delata_un_usb_3(self):
        (m,) = puertos.mejoras([info("1-3", 480, "2.00", {0x08}, "SuperSpeed USB 3.0 Drive")], self.puertos)
        self.assertIn("USB 3", m.texto)

    def test_ratones_y_teclados_no_generan_consejos_aunque_declaren_2_10(self):
        self.assertEqual(puertos.mejoras([info("1-5", 12, "2.10", {0x03}, "Gaming Mouse")], self.puertos), [])

    def test_sin_puertos_usb_3_no_hay_nada_que_aconsejar(self):
        s = SysfsFalso()
        self.addCleanup(s.borrar)
        s.hub("usb1", 480, 1)
        s.puerto("usb1", 1, ocupante="1-1")
        s.dispositivo("1-1", 480, " 2.10")
        self.assertEqual(puertos.mejoras([info("1-1", 480, "2.10", {0x08})], puertos.leer_puertos(s.raiz)), [])

    def test_un_disco_a_velocidad_usb_1_se_avisa(self):
        (m,) = puertos.mejoras([info("1-3", 12, "2.00", {0x08}, "Old disk")], self.puertos)
        self.assertIn("USB 1.1 · 12 Mb/s", m.texto)
        self.assertIn("cable", m.texto)

    def test_los_hubs_no_se_aconsejan(self):
        # la mitad USB 2 de un hub USB 3 aparece siempre como un hub a 480 Mb/s con versión 2.10: es lo normal
        self.assertEqual(puertos.mejoras([info("1-3", 480, "2.10", {0x09}, "USB3.0 Hub", hub=True)], self.puertos), [])

    def test_si_todos_los_usb_3_estan_ocupados_se_dice(self):
        s = SysfsFalso()
        self.addCleanup(s.borrar)
        s.hub("usb1", 480, 2)
        s.hub("usb2", 5000, 1)
        s.puerto("usb1", 1, pareja=("usb2", 1), ocupante="1-1")
        s.puerto("usb2", 1, pareja=("usb1", 1))
        s.puerto("usb1", 2, ocupante="1-2")
        s.dispositivo("1-1", 12, " 2.00")
        s.dispositivo("1-2", 480, " 2.10")
        # el de la 1-2 está en un puerto solo USB 2 y el único USB 3 lo ocupa otro dispositivo (aunque a 12 Mb/s)
        dispositivos = [info("1-1", 12, "2.00", {0x03}, "Mouse"), info("1-2", 480, "2.10", {0x08}, "Disk")]
        (m,) = puertos.mejoras(dispositivos, puertos.leer_puertos(s.raiz))
        self.assertIn("All the USB 3 ports are in use", m.texto)


@unittest.skipUnless(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"), "necesita una pantalla")
class PruebasTarjetas(unittest.TestCase):
    """Las tarjetas se construyen con puertos libres, ocupados, de un hub externo y con consejos."""

    @classmethod
    def setUpClass(cls):
        import gi
        gi.require_version("Gtk", "4.0")
        from gi.repository import Gtk
        Gtk.init()

    def setUp(self):
        i18n.activar("en")

    def test_las_tarjetas_se_construyen_y_cuentan_los_puertos_libres(self):
        from confusb import vistapuertos
        s = equipo()
        self.addCleanup(s.borrar)
        s.hub("1-3", 480, 2, producto="Generic Hub")
        s.puerto("1-3", 1)
        s.puerto("1-3", 2, ocupante="1-3.2")
        s.dispositivo("1-3.2", 480, " 2.00", "Pen drive")
        lista = puertos.leer_puertos(s.raiz)
        tarjeta = vistapuertos.tarjeta_puertos(lista, {"1-5": "Keyboard"})
        self.assertIsNotNone(tarjeta)
        mejoras = puertos.mejoras([info("1-3", 480, "2.10", {0x08}, "Portable SSD")], lista)
        self.assertEqual(len(mejoras), 1)
        self.assertIsNotNone(vistapuertos.tarjeta_mejoras(mejoras))


class PruebasAjustePuertos(unittest.TestCase):
    def setUp(self):
        i18n.activar("en")
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        parche = mock.patch.object(GLib, "get_user_config_dir", return_value=self.tmp.name)
        parche.start()
        self.addCleanup(parche.stop)

    def test_por_defecto_se_muestran_y_se_puede_ocultar(self):
        self.assertTrue(preferencias.Preferencias().puertos)
        preferencias.Preferencias().cambiar(puertos=False)
        self.assertFalse(preferencias.Preferencias().puertos)

    def test_restablecer_los_vuelve_a_mostrar(self):
        p = preferencias.Preferencias()
        p.cambiar(puertos=False)
        p.restablecer()
        self.assertTrue(p.puertos)


class PruebasNombres(unittest.TestCase):
    def test_nombres_de_velocidad(self):
        self.assertEqual([puertos.nombre_velocidad(v) for v in (1.5, 12, 480, 5000, 10000, 20000)],
                         ["USB 1.0 · 1.5 Mb/s", "USB 1.1 · 12 Mb/s", "USB 2.0 · 480 Mb/s", "USB 3.0 · 5 Gb/s",
                          "USB 3.1 · 10 Gb/s", "USB 3.2 · 20 Gb/s"])


if __name__ == "__main__":
    unittest.main()
