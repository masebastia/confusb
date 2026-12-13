# SPDX-License-Identifier: GPL-3.0-or-later
"""El árbol de hubs y lo que ofrece cada dispositivo: jerarquia.py y funciones.py, con un sysfs falso anidado como el
de verdad (cada dispositivo es una carpeta dentro de la de su hub)."""
import contextlib
import io
import os
import shutil
import tempfile
import unittest
from unittest import mock

from confusb import cli, funciones, i18n, jerarquia, puertos, resolver, usbinfo
from confusb.usbinfo import DeviceInfo, Interface, nombre_generico, read


def escribir(ruta, texto):
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    with open(ruta, "w") as f:
        f.write(texto + "\n")


def dispositivo(ruta, velocidad=480, removable="removable", clase=0, vid="1234", pid="0001", producto=""):
    """Un DeviceInfo sin pasar por sysfs (para probar solo el árbol)."""
    return DeviceInfo(syspath=ruta, vid=vid, pid=pid, product=producto or os.path.basename(ruta), velocidad=velocidad,
                      dev_class=clase, removable=removable)


def hub(ruta, velocidad=480, removable="removable"):
    return dispositivo(ruta, velocidad, removable, clase=0x09)


class ArbolFalso:
    """/sys/devices/…/usb1/1-2/1-2.3 con /bus/usb/devices/<nombre> enlazando a cada uno."""

    def __init__(self):
        self.raiz = tempfile.mkdtemp()
        self.devices = f"{self.raiz}/devices"
        self.bus = f"{self.raiz}/bus/usb/devices"
        os.makedirs(self.bus)

    def borrar(self):
        shutil.rmtree(self.raiz, ignore_errors=True)

    def ruta(self, nombre):
        return os.path.realpath(f"{self.bus}/{nombre}")

    def añadir(self, padre, nombre, vid="1234", pid="0001", clase="00", velocidad="480", removable="removable",
               producto=""):
        base = f"{self.devices}/usb1/{nombre}" if padre is None else f"{self.ruta(padre)}/{nombre}"
        for fichero, valor in (("idVendor", vid), ("idProduct", pid), ("bDeviceClass", clase), ("speed", velocidad),
                               ("removable", removable), ("product", producto or nombre)):
            escribir(f"{base}/{fichero}", valor)
        os.symlink(base, f"{self.bus}/{nombre}")
        return base

    def interfaz(self, nombre, numero="1.0", driver=None):
        base = f"{self.ruta(nombre)}/{nombre}:{numero}"
        os.makedirs(base, exist_ok=True)
        if driver:
            os.makedirs(f"{self.raiz}/drivers/{driver}", exist_ok=True)
            os.symlink(f"{self.raiz}/drivers/{driver}", f"{base}/driver")
        return base


def recoger_falso(ruta):
    d = DeviceInfo(syspath=os.path.realpath(ruta))
    d.vid, d.pid, d.product = (read(f"{ruta}/{f}") for f in ("idVendor", "idProduct", "product"))
    d.dev_class = int(read(f"{ruta}/bDeviceClass"), 16)
    d.velocidad = float(read(f"{ruta}/speed"))
    d.removable = read(f"{ruta}/removable")
    return d


class PruebasArbol(unittest.TestCase):
    def setUp(self):
        i18n.activar("en")

    def test_los_hijos_cuelgan_de_su_hub_y_van_por_puerto(self):
        h = hub("/s/usb1/1-2")
        raices = jerarquia.construir([
            dispositivo("/s/usb1/1-5"), dispositivo("/s/usb1/1-2/1-2.3"), h, dispositivo("/s/usb1/1-2/1-2.1"),
            hub("/s/usb1/1-2/1-2.2"), dispositivo("/s/usb1/1-2/1-2.2/1-2.2.4")])
        self.assertEqual([os.path.basename(n.info.syspath) for n in raices], ["1-2", "1-5"])
        self.assertEqual([os.path.basename(n.info.syspath) for n in raices[0].hijos], ["1-2.1", "1-2.2", "1-2.3"])
        self.assertEqual([os.path.basename(n.info.syspath) for n in raices[0].hijos[1].hijos], ["1-2.2.4"])
        self.assertEqual(raices[0].total(), 4)
        self.assertEqual(raices[1].total(), 0)

    def test_un_dispositivo_cuyo_hub_no_esta_en_la_lista_es_una_raiz(self):
        # los hubs raíz del kernel (usb1…) no van en la lista: lo enchufado al equipo es una raíz
        raices = jerarquia.construir([dispositivo("/s/usb1/1-5"), dispositivo("/s/usb2/2-3")])
        self.assertEqual(len(raices), 2)

    def test_las_ramas_se_dibujan_como_un_arbol(self):
        raices = jerarquia.construir([hub("/s/1-2"), hub("/s/1-2/1-2.1"), dispositivo("/s/1-2/1-2.1/1-2.1.1"),
                                      dispositivo("/s/1-2/1-2.1/1-2.1.2"), dispositivo("/s/1-2/1-2.2")])
        dibujo = [(os.path.basename(n.info.syspath), rama) for n, rama in jerarquia.ramas(raices[0])]
        self.assertEqual(dibujo, [("1-2.1", "├─ "), ("1-2.1.1", "│  ├─ "), ("1-2.1.2", "│  └─ "), ("1-2.2", "└─ ")])

    def test_las_dos_mitades_de_un_hub_usb3_son_un_solo_nodo(self):
        # El hub USB 3 aparece en el bus USB 2 (1-2) y en el USB 3 (2-1): lo que cuelga de cada mitad es del mismo hub
        alto, bajo = hub("/s/usb2/2-1", 5000), hub("/s/usb1/1-2", 480)
        teclado, disco = dispositivo("/s/usb1/1-2/1-2.2", 12), dispositivo("/s/usb2/2-1/2-1.3", 5000)
        raices = jerarquia.construir([bajo, teclado, alto, disco, dispositivo("/s/usb1/1-6")],
                                     {"1-2": "2-1", "2-1": "1-2"})
        self.assertEqual([os.path.basename(n.info.syspath) for n in raices], ["2-1", "1-6"])
        nodo = raices[0]
        self.assertIs(nodo.info, alto)           # la mitad rápida da la cara
        self.assertIs(nodo.gemelo, bajo)
        self.assertEqual([os.path.basename(h.info.syspath) for h in nodo.hijos], ["1-2.2", "2-1.3"])

    def test_solo_se_juntan_los_hubs(self):
        # dos dispositivos que no son hubs nunca son dos mitades de uno
        raices = jerarquia.construir([dispositivo("/s/usb1/1-2"), dispositivo("/s/usb2/2-1", 5000)],
                                     {"1-2": "2-1", "2-1": "1-2"})
        self.assertEqual(len(raices), 2)

    def test_gemelos_son_los_hubs_de_las_dos_velocidades_de_un_conector(self):
        e = puertos.Enlace
        ps = [puertos.Puerto("usb1", 2, "hotplug", [e("usb2-port2", 10000, "2-1"), e("usb1-port2", 480, "1-2")]),
              puertos.Puerto("usb1", 3, "hotplug", [e("usb1-port3", 480, "1-3")]),
              puertos.Puerto("usb1", 4, "hotplug", [e("usb2-port4", 10000, ""), e("usb1-port4", 480, "1-4")])]
        self.assertEqual(jerarquia.gemelos(ps), {"2-1": "1-2", "1-2": "2-1"})

    def test_lo_integrado_es_lo_fijo_hasta_donde_llega_la_cadena(self):
        h = hub("/s/usb1/1-2")
        h.descendientes = [
            dispositivo("/s/usb1/1-2/1-2.1", removable="fixed"),                       # la tarjeta de red de la base
            hub("/s/usb1/1-2/1-2.2", removable="fixed"),                               # un hub interno
            dispositivo("/s/usb1/1-2/1-2.2/1-2.2.1", removable="fixed"),               # lo que lleva ese hub interno
            dispositivo("/s/usb1/1-2/1-2.3"),                                          # un ratón enchufado
            hub("/s/usb1/1-2/1-2.4"),                                                  # otro hub enchufado…
            dispositivo("/s/usb1/1-2/1-2.4/1-2.4.1", removable="fixed")]               # …con algo fijo: es de ese hub
        self.assertEqual([os.path.basename(d.syspath) for d in jerarquia.integrados(h)],
                         ["1-2.1", "1-2.2", "1-2.2.1"])

    def test_completar_lee_lo_que_cuelga_del_hub_y_de_su_gemelo(self):
        a = ArbolFalso()
        self.addCleanup(a.borrar)
        a.añadir(None, "1-2", clase="09", velocidad="480", producto="USB2.0 Hub")
        a.añadir("1-2", "1-2.2", vid="05ac", producto="Keyboard")
        a.añadir(None, "2-1", clase="09", velocidad="5000", producto="USB3.0 Hub")
        a.añadir("2-1", "2-1.1", vid="0bda", producto="Dock Ethernet", removable="fixed")
        e = puertos.Enlace
        ps = [puertos.Puerto("usb1", 2, "hotplug", [e("usb2-port1", 10000, "2-1"), e("usb1-port2", 480, "1-2")])]
        info = recoger_falso(a.ruta("1-2"))
        jerarquia.completar(info, ps, raiz=a.bus, recoger=recoger_falso)
        self.assertEqual(info.gemelo.syspath, a.ruta("2-1"))
        self.assertEqual(sorted(os.path.basename(d.syspath) for d in info.descendientes), ["1-2.2", "2-1.1"])
        self.assertEqual([d.product for d in jerarquia.integrados(info)], ["Dock Ethernet"])
        nodo = jerarquia.arbol_de(info)
        self.assertEqual(nodo.total(), 2)
        self.assertEqual(os.path.basename(nodo.info.syspath), "2-1")

    def test_un_dispositivo_que_no_es_hub_no_se_completa(self):
        d = dispositivo("/s/usb1/1-5")
        self.assertIs(jerarquia.completar(d), d)
        self.assertEqual(d.descendientes, [])


class PruebasNombre(unittest.TestCase):
    def test_nombres_genericos(self):
        for n in ("USB2.0 Hub", "Generic USB Hub", "USB 3.0 Hub", "4-Port USB 2.0 Hub", "Hub", "Generic USB Device",
                  "USB Composite Device", "xHCI Host Controller", ""):
            self.assertTrue(nombre_generico(n), n)

    def test_nombres_concretos(self):
        for n in ("Dell Universal Dock D6000", "AX88179 Gigabit Ethernet", "Anker 7-in-1 Hub", "Gaming Mouse"):
            self.assertFalse(nombre_generico(n), n)


# ------------------------------------------------------------------ funciones

def edid(nombre="DELL U2720Q", ancho=3840, alto=2160, fabricante="DEL"):
    """Un EDID de 128 bytes: cabecera, fabricante, un descriptor de imagen y otro con el nombre del monitor."""
    b = bytearray(128)
    b[:8] = b"\x00\xff\xff\xff\xff\xff\xff\x00"
    a, c, d = (ord(x) - 64 for x in fabricante)
    b[8], b[9] = ((a << 2) | (c >> 3)), (((c & 7) << 5) | d)
    b[54:56] = b"\x01\x01"                                 # reloj de píxel ≠ 0: descriptor de imagen
    b[56] = ancho & 0xFF
    b[58] = (ancho >> 8) << 4
    b[59] = alto & 0xFF
    b[61] = (alto >> 8) << 4
    b[72:77] = b"\x00\x00\x00\xfc\x00"
    b[77:90] = (nombre + "\n").ljust(13).encode()
    b[127] = (256 - sum(b[:127]) % 256) % 256
    return bytes(b)


class PruebasFunciones(unittest.TestCase):
    def setUp(self):
        i18n.activar("en")
        self.a = ArbolFalso()
        self.addCleanup(self.a.borrar)
        self.a.añadir(None, "1-2", clase="09", producto="Dock")
        self.a.añadir("1-2", "1-2.1", producto="Dock Ethernet", removable="fixed")

    def info(self, nombre="1-2.1"):
        d = recoger_falso(self.a.ruta(nombre))
        d.interfaces = []
        return d

    def red(self, estado="up", velocidad="1000", driver="r8152", nombre="enx001122334455"):
        interfaz = self.a.interfaz("1-2.1", "1.0", driver)
        base = f"{interfaz}/net/{nombre}"
        escribir(f"{base}/address", "00:11:22:33:44:55")
        escribir(f"{base}/operstate", estado)
        if velocidad is not None:
            escribir(f"{base}/speed", velocidad)

    def test_ethernet_con_cable(self):
        self.red()
        f, = funciones.funciones_de(self.info())
        self.assertEqual((f.clave, f.titulo, f.resumen, f.estado), ("red", "Ethernet", "Connected · 1 Gb/s", "Active driver"))
        self.assertIn(("MAC address", "00:11:22:33:44:55"), f.filas)
        self.assertIn(("Driver", "r8152"), f.filas)

    def test_ethernet_sin_cable_no_inventa_velocidad(self):
        self.red(estado="down", velocidad=None)
        f, = funciones.funciones_de(self.info())
        self.assertEqual(f.resumen, "Disconnected")
        self.assertNotIn("Speed", [k for k, _v in f.filas])

    def test_wifi_se_distingue_de_ethernet(self):
        self.red(nombre="wlx001122334455")
        os.makedirs(f"{self.a.ruta('1-2.1')}/1-2.1:1.0/net/wlx001122334455/wireless")
        self.assertEqual(funciones.funciones_de(self.info())[0].titulo, "Wi-Fi")

    def test_velocidades_de_red(self):
        self.assertEqual([funciones.velocidad_red(v) for v in (10, 100, 1000, 2500, 10000)],
                         ["10 Mb/s", "100 Mb/s", "1 Gb/s", "2.5 Gb/s", "10 Gb/s"])

    def conector(self, nombre="card1-HDMI-A-1", estado="connected", datos=None, modos="1920x1080\n1280x720"):
        interfaz = self.a.interfaz("1-2.1", "1.0", "udl")
        base = f"{interfaz}/drm/card1/{nombre}"
        escribir(f"{base}/status", estado)
        escribir(f"{base}/modes", modos.strip())
        if datos is not None:
            with open(f"{base}/edid", "wb") as f:
                f.write(datos)

    def test_salida_hdmi_con_monitor(self):
        self.conector(datos=edid())
        f, = funciones.funciones_de(self.info())
        self.assertEqual((f.clave, f.titulo, f.estado), ("video", "HDMI", "Active driver"))
        self.assertEqual(f.resumen, "Connected · DELL U2720Q · 3840×2160")
        self.assertIn(("Connector", "HDMI-A-1"), f.filas)
        self.assertIn(("Monitor", "DELL U2720Q"), f.filas)

    def test_salida_sin_monitor(self):
        self.conector(nombre="card1-VGA-1", estado="disconnected", modos="")
        f, = funciones.funciones_de(self.info())
        self.assertEqual((f.titulo, f.resumen), ("VGA", "Disconnected"))
        self.assertEqual(f.filas, [("Connector", "VGA-1")])

    def test_los_conectores_se_llaman_como_los_conoce_el_usuario(self):
        for kernel, usuario in (("card1-DP-2", "DisplayPort"), ("card1-DVI-D-1", "DVI"), ("card1-HDMI-A-3", "HDMI")):
            self.setUp()
            self.conector(nombre=kernel, estado="disconnected", modos="")
            self.assertEqual(funciones.funciones_de(self.info())[0].titulo, usuario)

    def test_sin_edid_vale_la_resolucion_del_modo(self):
        self.conector()
        self.assertEqual(funciones.funciones_de(self.info())[0].resumen, "Connected · 1920×1080")

    def test_edid(self):
        self.assertEqual(funciones.leer_edid(edid()), ("DELL U2720Q", "3840×2160"))
        self.assertEqual(funciones.leer_edid(edid(nombre="", fabricante="LEN")), ("LEN", "3840×2160"))

    def test_un_edid_corrupto_no_se_inventa(self):
        malo = bytearray(edid())
        malo[60] ^= 0xFF
        self.assertEqual(funciones.leer_edid(bytes(malo)), ("", ""))
        self.assertEqual(funciones.leer_edid(b""), ("", ""))
        self.assertEqual(funciones.leer_edid(b"\x00" * 128), ("", ""))

    def test_audio_con_el_nombre_de_la_tarjeta(self):
        interfaz = self.a.interfaz("1-2.1", "1.0", "snd-usb-audio")
        escribir(f"{interfaz}/sound/card3/id", "Dock")
        proc = os.path.join(self.a.raiz, "proc")
        escribir(f"{proc}/asound/cards", " 3 [Dock           ]: USB-Audio - Dell Dock Audio\n"
                                         "                      Dell Dock Audio at usb-0000:00:14.0-2.1, high speed")
        f, = funciones.funciones_de(self.info(), proc)
        self.assertEqual((f.clave, f.titulo, f.resumen), ("audio", "Audio", "Dell Dock Audio"))

    def test_hub_no_tiene_funciones_propias(self):
        self.assertEqual(funciones.funciones_de(self.info("1-2")), [])

    def test_displaylink_sin_controlador_dice_que_hace_falta(self):
        d = self.info()
        d.vid = "17e9"
        d.interfaces = [Interface("1-2.1:1.0", "0", 0xFF, 0, 0, None, None, None, [], [])]
        f, = funciones.funciones_de(d)
        self.assertEqual((f.clave, f.titulo, f.resumen, f.estado),
                         ("controlador", "Video outputs (DisplayLink)", "Needs the DisplayLink driver", "No driver"))

    def test_displaylink_con_su_controlador_en_espacio_de_usuario(self):
        d = self.info()
        d.vid = "17e9"
        d.drivers = ["usbfs"]
        f, = funciones.funciones_de(d)
        self.assertEqual((f.estado, f.resumen), ("User space", "Driver: usbfs"))

    def test_algo_fijo_sin_modulo_pide_un_controlador_que_el_kernel_no_trae(self):
        d = self.info()
        d.interfaces = [Interface("1-2.1:1.0", "0", 0xFF, 0, 0, None, None, None, [], [])]
        f, = funciones.funciones_de(d)
        self.assertEqual((f.clave, f.estado), ("controlador", "No driver"))
        d.removable = "removable"          # el adb de un móvil enchufado no «necesita un controlador»
        self.assertEqual(funciones.funciones_de(d), [])


class PruebasNombreReal(unittest.TestCase):
    """Un aparato de calidad dice cómo se llama; usb.ids solo conoce el nombre genérico de su chip."""

    def setUp(self):
        i18n.activar("en")
        self.a = ArbolFalso()
        self.addCleanup(self.a.borrar)

    def leer(self, nombre_usb_ids, descriptor):
        a = ArbolFalso()                       # uno nuevo en cada lectura: un mismo test lee varios dispositivos
        self.addCleanup(a.borrar)
        a.añadir(None, "1-2", producto=descriptor)
        udev = f"ID_MODEL_FROM_DATABASE={nombre_usb_ids}\nID_VENDOR_FROM_DATABASE=Genesys Logic, Inc.\n"
        with mock.patch.object(usbinfo, "run", return_value=udev):
            return usbinfo.collect(a.ruta("1-2"), with_lsusb=False)

    def test_el_nombre_del_descriptor_vale_mas_que_el_generico_de_usb_ids(self):
        self.assertEqual(self.leer("USB2.0 Hub", "Dell Universal Dock D6000").title, "Dell Universal Dock D6000")

    def test_si_los_dos_son_genericos_se_queda_usb_ids(self):
        self.assertEqual(self.leer("USB2.0 Hub", "USB Hub").title, "USB2.0 Hub")

    def test_un_nombre_concreto_de_usb_ids_no_se_toca(self):
        self.assertEqual(self.leer("AX88179 Gigabit Ethernet", "AX88179B").title, "AX88179 Gigabit Ethernet")

    def test_una_sola_palabra_de_usb_ids_que_el_descriptor_concreta(self):
        self.assertEqual(self.leer("Camera", "HD Web Camera").title, "HD Web Camera")
        self.assertEqual(self.leer("Camera", "USB2.0 PC CAMERA").title, "USB2.0 PC CAMERA")

    def test_no_se_pierde_un_nombre_que_dice_que_es_por_otro_que_no(self):
        # «Bluetooth Dongle» dice qué es; «CSR8510 A10» es solo el chip
        self.assertEqual(self.leer("Bluetooth Dongle (HCI mode)", "CSR8510 A10").title, "Bluetooth Dongle (HCI mode)")
        self.assertEqual(self.leer("Keyboard K120", "USB Keyboard").title, "Keyboard K120")

    def test_se_lee_si_va_dentro_del_hub_y_cuantos_puertos_tiene(self):
        self.a.añadir(None, "1-2", clase="09", removable="fixed")
        escribir(f"{self.a.ruta('1-2')}/maxchild", "4")
        with mock.patch.object(usbinfo, "run", return_value=""):
            info = usbinfo.collect(self.a.ruta("1-2"), with_lsusb=False)
        self.assertEqual((info.removable, info.n_puertos), ("fixed", 4))


class PruebasResolver(unittest.TestCase):
    """Un hub que lleva dentro un adaptador de vídeo DisplayLink: el controlador que hace falta se ofrece en el hub."""

    def setUp(self):
        i18n.activar("en")

    def grupos(self, hijo_con_driver=False):
        hub_ = DeviceInfo(syspath="/s/usb1/1-2", vid="1234", pid="0001", product="Dock", dev_class=9, classes={9})
        driver = "udl" if hijo_con_driver else None
        dl = DeviceInfo(syspath="/s/usb1/1-2/1-2.2", vid="17e9", pid="6000", product="Video adapter",
                        removable="fixed", classes={0xFF}, drivers=[driver] if driver else [],
                        interfaces=[Interface("1-2.2:1.0", "0", 0xFF, 0, 0, None, driver, None, [], [])])
        raton = DeviceInfo(syspath="/s/usb1/1-2/1-2.3", vid="046d", pid="c31c", product="Mouse", classes={3})
        hub_.descendientes = [dl, raton]
        salida: list[resolver.Group] = []
        estados = {"evdi-dkms": "available", "displaylink-driver": "missing"}
        with mock.patch.object(resolver.shutil, "which", return_value=None), \
                mock.patch.dict(os.environ, {"CONFUSB_GESTOR": "apt"}), \
                mock.patch.object(resolver, "pkg_states", return_value=estados):
            resolver.resolve(hub_, salida.append)
        return salida

    def test_lo_integrado_tiene_su_estado_de_controlador_y_lo_enchufado_no(self):
        g = self.grupos()
        del_hijo = [x for x in g if x.subtitle == "Built into the hub: Video adapter"]
        self.assertEqual([x.title for x in del_hijo[:1]], ["Kernel driver status"])
        self.assertEqual(del_hijo[0].items[0].status, "No driver")
        self.assertFalse([x for x in g if "Mouse" in x.subtitle])           # un ratón enchufado no es del hub

    def test_displaylink_ofrece_su_controlador(self):
        g = self.grupos()
        oferta = next(x for x in g if x.title == "Recommended for the manufacturer (17e9)")
        self.assertEqual(oferta.subtitle, "Built into the hub: Video adapter")
        acciones = [(a.kind, a.payload) for a in oferta.items[0].actions]
        self.assertIn(("pkg", ["evdi-dkms"]), acciones)
        self.assertTrue(any(k == "url" and "displaylink" in p for k, p in acciones))

    def test_un_hub_sin_nada_dentro_solo_tiene_lo_suyo(self):
        hub_ = DeviceInfo(syspath="/s/usb1/1-2", vid="1234", pid="0001", product="Hub", dev_class=9, classes={9})
        salida: list[resolver.Group] = []
        with mock.patch.object(resolver.shutil, "which", return_value=None):
            resolver.resolve(hub_, salida.append)
        self.assertFalse([x for x in salida if x.subtitle.startswith("Built into")])


class PruebasCli(unittest.TestCase):
    def test_list_enseña_lo_que_cuelga_de_cada_hub(self):
        i18n.activar("en")
        raiz = dispositivo("/s/usb1", vid="1d6b", clase=9)
        base = hub("/s/usb1/1-2")
        red = dispositivo("/s/usb1/1-2/1-2.1", removable="fixed", producto="Dock Ethernet")
        raton = dispositivo("/s/usb1/1-2/1-2.2", producto="Mouse")
        por_ruta = {d.syspath: d for d in (raiz, base, red, raton)}
        salida = io.StringIO()
        with mock.patch.object(usbinfo, "list_usb_devices", return_value=sorted(por_ruta)), \
                mock.patch.object(usbinfo, "collect", side_effect=lambda r, with_lsusb=True: por_ruta[r]), \
                mock.patch.object(puertos, "leer_puertos", return_value=[]), \
                mock.patch("confusb.preferencias.Preferencias"), contextlib.redirect_stdout(salida):   # sin el idioma del usuario
            self.assertEqual(cli.main(["confusb", "--list"]), 0)
        lineas = salida.getvalue().splitlines()
        self.assertTrue(lineas[0].startswith("usb1"))
        self.assertTrue(lineas[1].startswith("└─ 1-2 "))
        self.assertTrue(lineas[2].startswith("   ├─ 1-2.1 ") and lineas[2].endswith("(built into the hub)"))
        self.assertTrue(lineas[3].startswith("   └─ 1-2.2 ") and "built into" not in lineas[3])


@unittest.skipUnless(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"), "necesita una pantalla")
class PruebasVista(unittest.TestCase):
    """El árbol dibujado: una fila por dispositivo y un bloque con sangría por cada hub que lleva algo."""

    def setUp(self):
        import gi
        gi.require_version("Gtk", "4.0")
        from gi.repository import Gtk
        Gtk.init()
        self.Gtk = Gtk
        i18n.activar("en")

    def contar(self, w, clase):
        n = 1 if w.has_css_class(clase) else 0
        h = w.get_first_child()
        while h is not None:
            n += self.contar(h, clase)
            h = h.get_next_sibling()
        return n

    def test_filas_y_sangrias(self):
        from confusb import vistaarbol
        raices = jerarquia.construir([hub("/s/1-2"), hub("/s/1-2/1-2.1"), dispositivo("/s/1-2/1-2.1/1-2.1.1"),
                                      dispositivo("/s/1-2/1-2.2", removable="fixed")])
        w = vistaarbol.arbol(raices[0], lambda i: "🔌", lambda ruta: None)
        self.assertEqual(self.contar(w, "arbol-fila"), 3)
        self.assertEqual(self.contar(w, "arbol-hijos"), 1)


if __name__ == "__main__":
    unittest.main()
