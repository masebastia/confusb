# SPDX-License-Identifier: GPL-3.0-or-later
"""Confusb dentro de un sandbox de Flatpak: no hay udevadm, modprobe, systemctl ni pkexec, ni se ven las aplicaciones del
sistema. Lo que sustituye a esas herramientas (leer la base de datos de udev y modules.alias, vigilar sysfs) y lo que
cambia en lo que se ofrece. Los sustitutos se comparan, en la medida de lo posible, con las herramientas de verdad."""
import os
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock

from confusb import almacenamiento, elevar, i18n, modulos, resolver, sandbox, sondas, udevdb, usbinfo, vigilante, webconf


def escribir(ruta, texto):
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    with open(ruta, "w", encoding="utf-8") as f:
        f.write(texto)


class PruebasSandbox(unittest.TestCase):
    def test_se_detecta_por_el_archivo_de_flatpak(self):
        with tempfile.TemporaryDirectory() as d:
            info = os.path.join(d, ".flatpak-info")
            with mock.patch.object(sandbox, "INFO", info):
                self.assertFalse(sandbox.en_flatpak())
                escribir(info, "[Application]\nname=es.masebastia.confusb\n")
                self.assertTrue(sandbox.en_flatpak())

    def test_las_carpetas_del_sistema_solo_si_se_ven(self):
        with tempfile.TemporaryDirectory() as d:
            with mock.patch.object(sandbox, "ANFITRION", d):
                self.assertNotIn(os.path.join(d, "usr", "share"), sandbox.carpetas_de_aplicaciones())
                self.assertIsNone(sandbox.usr_del_anfitrion())
                os.makedirs(os.path.join(d, "usr", "share", "applications"))
                self.assertIn(os.path.join(d, "usr", "share"), sandbox.carpetas_de_aplicaciones())
                self.assertEqual(sandbox.usr_del_anfitrion(), os.path.join(d, "usr"))


class PruebasBaseDeDatosDeUdev(unittest.TestCase):
    """«udevadm info -q property» sin udevadm: el uevent de sysfs más lo que udev apuntó en /run/udev/data."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.sys = os.path.join(self.tmp.name, "sys")
        self.base = os.path.join(self.tmp.name, "udev")
        os.makedirs(os.path.join(self.sys, "bus", "usb"))
        for p in (mock.patch.object(udevdb, "SYS", self.sys), mock.patch.object(udevdb, "BASE", self.base)):
            p.start()
            self.addCleanup(p.stop)

    def dispositivo(self, nombre="1-9", dev="189:2", uevent=None):
        real = os.path.join(self.sys, "devices", "pci0", "usb1", nombre)
        escribir(os.path.join(real, "uevent"), uevent or "MAJOR=189\nMINOR=2\nDEVNAME=bus/usb/001/003\nDEVTYPE=usb_device\n")
        if dev:
            escribir(os.path.join(real, "dev"), dev + "\n")
        os.symlink(os.path.join(self.sys, "bus", "usb"), os.path.join(real, "subsystem"))
        return real

    def test_junta_el_uevent_y_la_base_de_datos(self):
        real = self.dispositivo()
        escribir(os.path.join(self.base, "c189:2"),
                 "I:2171530\nE:ID_VENDOR_FROM_DATABASE=Logitech, Inc.\nE:ID_MODEL_FROM_DATABASE=Keyboard K120\n"
                 "G:seat\nG:uaccess\nQ:seat\nS:input/by-id/teclado\n")
        p = udevdb.propiedades(real)
        self.assertEqual(p["DEVPATH"], "/devices/pci0/usb1/1-9")
        self.assertEqual(p["DEVNAME"], "/dev/bus/usb/001/003")           # udev le antepone /dev
        self.assertEqual(p["DEVTYPE"], "usb_device")
        self.assertEqual(p["SUBSYSTEM"], "usb")
        self.assertEqual(p["ID_VENDOR_FROM_DATABASE"], "Logitech, Inc.")
        self.assertEqual(p["ID_MODEL_FROM_DATABASE"], "Keyboard K120")
        self.assertEqual(p["USEC_INITIALIZED"], "2171530")
        self.assertEqual(p["TAGS"], ":seat:uaccess:")
        self.assertEqual(p["CURRENT_TAGS"], ":seat:")
        self.assertEqual(p["DEVLINKS"], "/dev/input/by-id/teclado")

    def test_sin_nodo_se_busca_por_subsistema_y_nombre(self):
        real = self.dispositivo(nombre="1-9:1.0", dev=None, uevent="DEVTYPE=usb_interface\nINTERFACE=3/1/1\n")
        escribir(os.path.join(self.base, "+usb:1-9:1.0"), "E:ID_USB_INTERFACES=:030101:\n")
        self.assertEqual(udevdb.archivo_de(real), os.path.join(self.base, "+usb:1-9:1.0"))
        self.assertEqual(udevdb.propiedades(real)["ID_USB_INTERFACES"], ":030101:")

    def test_sin_base_de_datos_quedan_las_del_kernel(self):
        real = self.dispositivo()
        p = udevdb.propiedades(real)
        self.assertEqual(p["DEVTYPE"], "usb_device")
        self.assertNotIn("ID_VENDOR_FROM_DATABASE", p)

    def test_un_dispositivo_que_no_existe_no_da_nada(self):
        self.assertEqual(udevdb.propiedades(os.path.join(self.sys, "devices", "no-existe")), {})

    def test_collect_usa_la_base_de_datos_si_no_hay_udevadm(self):
        real = self.dispositivo()
        escribir(os.path.join(real, "idVendor"), "046d\n")
        escribir(os.path.join(real, "idProduct"), "c31c\n")
        escribir(os.path.join(self.base, "c189:2"), "E:ID_VENDOR_FROM_DATABASE=Logitech, Inc.\n")
        with mock.patch.object(shutil, "which", return_value=None):
            self.assertEqual(usbinfo.propiedades_udev(real)["ID_VENDOR_FROM_DATABASE"], "Logitech, Inc.")
            self.assertEqual(usbinfo.collect(real, with_lsusb=False).vendor, "Logitech, Inc.")


@unittest.skipUnless(shutil.which("udevadm") and os.path.isdir("/run/udev/data"), "sin udevadm ni base de datos de udev")
class PruebasContraUdevadm(unittest.TestCase):
    def test_da_lo_mismo_que_udevadm(self):
        rutas = usbinfo.list_usb_devices()
        if not rutas:
            self.skipTest("sin dispositivos USB")
        for ruta in rutas:
            ref = {}
            for linea in subprocess.run(["udevadm", "info", "-q", "property", "-p", ruta], capture_output=True,
                                        text=True).stdout.splitlines():
                if "=" in linea:
                    k, v = linea.split("=", 1)
                    ref[k] = v
            mio = udevdb.propiedades(ruta)
            # el orden de las listas (DEVLINKS, TAGS) varía de una ejecución a otra en udevadm
            for k, v in ref.items():
                if k in ("DEVLINKS",):
                    self.assertEqual(sorted(mio.get(k, "").split()), sorted(v.split()), (ruta, k))
                elif k in ("TAGS", "CURRENT_TAGS"):
                    self.assertEqual(sorted(mio.get(k, "").strip(":").split(":")), sorted(v.strip(":").split(":")), (ruta, k))
                else:
                    self.assertEqual(mio.get(k), v, (ruta, k))


class PruebasModulosPorAlias(unittest.TestCase):
    ALIAS = ("# Aliases extracted from modules themselves.\n"
             "alias usb:v046DpC31Cd*dc*dsc*dp*ic03isc01ip01in* usbhid\n"
             "alias usb:v*p*d*dc*dsc*dp*ic03isc*ip*in* usbhid\n"
             "alias usb:v05A3p9331d*dc*dsc*dp*ic*isc*ip*in* uvcvideo\n"
             "alias usb:v*p*d*dc*dsc*dp*ic0Eisc01ip00in* uvcvideo\n"
             "alias pci:v00001022d*sv*sd*bc*sc*i* snd_hda_intel\n"
             "alias tcp_diag_hola nada\n")

    def setUp(self):
        modulos._tabla.cache_clear()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.ruta = os.path.join(self.tmp.name, "modules.alias")
        escribir(self.ruta, self.ALIAS)

    def test_resuelve_por_comodines_sin_repetir(self):
        r = modulos.resolver("usb:v046DpC31Cd6402dc00dsc00dp00ic03isc01ip01in00", self.ruta)
        self.assertEqual(r, ["usbhid"])
        self.assertEqual(modulos.resolver("usb:v05A3p9331d0100dc00dsc00dp00ic0Eisc01ip00in00", self.ruta), ["uvcvideo"])

    def test_solo_los_alias_del_mismo_bus(self):
        self.assertEqual(modulos.resolver("pci:v00001022d00001457sv00001043sd000085A4bc04sc03i00", self.ruta),
                         ["snd_hda_intel"])
        self.assertEqual(modulos.resolver("usb:v0000p0000d0000dc00dsc00dp00ic09isc00ip00in00", self.ruta), [])

    def test_sin_archivo_o_sin_alias_no_da_nada(self):
        self.assertEqual(modulos.resolver(None, self.ruta), [])
        self.assertEqual(modulos.resolver("usb:v0000", os.path.join(self.tmp.name, "no-existe")), [])

    def test_se_busca_el_archivo_del_nucleo_en_ejecucion(self):
        with tempfile.TemporaryDirectory() as d:
            escribir(os.path.join(d, "usr", "lib", "modules", "6.1.0-x", "modules.alias"), self.ALIAS)
            with mock.patch.object(sandbox, "ANFITRION", d):
                self.assertEqual(modulos.archivo_de_alias("6.1.0-x"),
                                 os.path.join(d, "usr", "lib", "modules", "6.1.0-x", "modules.alias"))
                self.assertIsNone(modulos.archivo_de_alias("9.9.9-no"))

    def test_resolve_modules_lee_el_archivo_si_no_hay_modprobe(self):
        with mock.patch.object(usbinfo, "find_modprobe", return_value=None), \
                mock.patch.object(modulos, "archivo_de_alias", return_value=self.ruta):
            self.assertEqual(usbinfo.resolve_modules("usb:v046DpC31Cd6402dc00dsc00dp00ic03isc01ip01in00"), ["usbhid"])

    @unittest.skipUnless(shutil.which("modprobe") or os.path.exists("/usr/sbin/modprobe"), "sin modprobe")
    def test_da_lo_mismo_que_modprobe_en_este_equipo(self):
        alias = modulos.archivo_de_alias()
        if not alias:
            self.skipTest("sin modules.alias del núcleo en ejecución")
        modulos._tabla.cache_clear()
        comprobados = 0
        for ruta in usbinfo.list_usb_devices():
            for interfaz in sorted(os.listdir(ruta)):
                m = usbinfo.read(os.path.join(ruta, interfaz, "modalias"))
                if m and interfaz.startswith(os.path.basename(ruta) + ":"):
                    ref = usbinfo.resolve_modules(m)                  # con modprobe
                    self.assertEqual(sorted(set(modulos.resolver(m))), sorted(set(ref)), m)
                    comprobados += 1
        if not comprobados:
            self.skipTest("sin interfaces USB")


class PruebasVigilante(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.presentes: list[str] = []
        p = mock.patch.object(vigilante, "_nombre", side_effect=lambda r: "Nombre de " + os.path.basename(r))
        p.start()
        self.addCleanup(p.stop)

    def poner(self, nombre, vid="046d"):
        ruta = os.path.join(self.tmp.name, nombre)
        escribir(os.path.join(ruta, "idVendor"), vid + "\n")
        self.presentes.append(ruta)
        return ruta

    def vigilante(self):
        return vigilante.Vigilante(lambda: [r for r in self.presentes if os.path.exists(r)])

    def test_lo_que_ya_estaba_no_es_un_cambio(self):
        self.poner("1-9")
        self.assertEqual(self.vigilante().sondear(), [])

    def test_avisa_de_las_conexiones_y_las_desconexiones(self):
        v = self.vigilante()
        nueva = self.poner("1-9", "0951")
        c = v.sondear()
        self.assertEqual([(x.accion, x.ruta, x.vid, x.nombre) for x in c], [("add", nueva, "0951", "Nombre de 1-9")])
        self.assertEqual(v.sondear(), [])                 # ya no es nuevo
        shutil.rmtree(nueva)
        c = v.sondear()
        self.assertEqual([(x.accion, x.ruta, x.vid, x.nombre) for x in c], [("remove", nueva, "0951", "Nombre de 1-9")])

    def test_al_desconectar_se_sabe_como_se_llamaba_aunque_ya_no_se_pueda_leer(self):
        v = self.vigilante()
        nueva = self.poner("2-1")
        v.sondear()
        shutil.rmtree(nueva)
        with mock.patch.object(vigilante, "_nombre", side_effect=AssertionError("ya no existe")):
            self.assertEqual(v.sondear()[0].nombre, "Nombre de 2-1")

    def test_si_udev_aun_no_lo_conocia_el_nombre_se_completa_despues(self):
        v = self.vigilante()
        self.poner("2-2")
        with mock.patch.object(vigilante, "_nombre", return_value=""):
            self.assertEqual(v.sondear()[0].nombre, "")
        # (la siguiente pasada vuelve a intentarlo, para tener el nombre cuando se desconecte)
        v.sondear()
        self.assertEqual(v._vistos[self.presentes[0]][1], "Nombre de 2-2")


class PruebasAcciones(unittest.TestCase):
    def setUp(self):
        i18n.activar("en")
        self.addCleanup(i18n.activar, "en")

    def en_flatpak(self, si=True):
        p = mock.patch.object(sandbox, "en_flatpak", return_value=si)
        p.start()
        self.addCleanup(p.stop)

    def test_fuera_de_flatpak_las_acciones_quedan_como_estaban(self):
        self.en_flatpak(False)
        for tipo in ("launch", "terminal", "capture", "pkg", "flatpak"):
            a = resolver.Action("Algo", tipo, ["x"])
            self.assertIs(resolver.adaptar_al_sandbox(a), a)

    def test_lo_que_lanza_programas_del_sistema_se_desactiva_con_su_razon(self):
        self.en_flatpak()
        for tipo in ("launch", "terminal", "capture", "pkg"):
            a = resolver.adaptar_al_sandbox(resolver.Action("Abrir", tipo, ["cheese"]))
            self.assertFalse(a.enabled, tipo)
            self.assertEqual(a.tooltip, "Not available inside the Flatpak sandbox.")
            self.assertEqual((a.label, a.kind, a.payload), ("Abrir", tipo, ["cheese"]))

    def test_instalar_un_flatpak_lleva_a_su_pagina_de_flathub(self):
        self.en_flatpak()
        a = resolver.adaptar_al_sandbox(resolver.Action("Install Flatpak cc.arduino.IDE2", "flatpak", "cc.arduino.IDE2"))
        self.assertEqual((a.kind, a.payload, a.enabled), ("url", "https://flathub.org/apps/cc.arduino.IDE2", True))
        self.assertEqual(a.label, "View cc.arduino.IDE2 on Flathub")

    def test_los_enlaces_y_las_comprobaciones_siguen_igual(self):
        self.en_flatpak()
        for tipo in ("url", "revisar", "reparar"):
            a = resolver.Action("Algo", tipo, "x")
            self.assertIs(resolver.adaptar_al_sandbox(a), a)

    def test_las_aplicaciones_de_flatpak_instaladas_salen_de_lo_exportado(self):
        with tempfile.TemporaryDirectory() as d:
            escribir(os.path.join(d, "applications", "cc.arduino.IDE2.desktop"), "[Desktop Entry]\n")
            escribir(os.path.join(d, "applications", "otro.txt"), "")
            self.en_flatpak()
            with mock.patch.object(sandbox, "exports_de_flatpak", return_value=[d]):
                self.assertEqual(resolver.flatpaks_instalados(), {"cc.arduino.IDE2"})

    def test_una_aplicacion_externa_no_se_da_por_instalada_ni_por_ausente(self):
        entrada = {"title": "AutoFirma", "desc": "x", "externa": {"nombre": "AutoFirma", "url": "https://u",
                                                                      "comandos": ["AutoFirma"], "lanzar": ["AutoFirma"]}}
        self.en_flatpak()
        item = resolver.make_item_from_kb(entrada, {})
        self.assertEqual(item.status, "")
        self.assertEqual([(a.kind, a.payload) for a in item.actions], [("url", "https://u")])
        self.assertNotIn("not installed", item.desc)

    def test_no_se_ofrece_reabrir_como_administrador(self):
        self.en_flatpak()
        with mock.patch.object(shutil, "which", return_value="/usr/bin/sudo"):
            self.assertIsNone(elevar.metodo())

    def test_el_acceso_web_dice_que_no_esta_en_el_flatpak(self):
        """Nada de «ejecútalo con sudo» ni «instala el paquete»: dentro del sandbox ninguna de las dos cosas se puede."""
        self.en_flatpak()
        for accion in ("enable", "disable", "token"):
            with mock.patch("sys.stderr") as err, mock.patch.object(os, "geteuid", return_value=1000):
                self.assertEqual(webconf.orden(accion), 1)
            salida = "".join(c.args[0] for c in err.write.call_args_list)
            self.assertIn("Flatpak", salida)
            self.assertNotIn("sudo", salida)


class PruebasSondas(unittest.TestCase):
    """Lo que las sondas dicen cuando faltan las herramientas del sistema (en el sandbox no están)."""

    def info(self):
        return mock.Mock(syspath="/sys/devices/x", serial="S", interfaces=[], classes=[])

    def test_sin_udevadm_no_sale_la_seccion_de_atributos(self):
        res = sondas.Resultado()
        with mock.patch.object(shutil, "which", return_value=None):
            sondas.sonda_udev(self.info(), res)
        self.assertEqual(res.crudos, [])

    def test_sin_adb_en_el_flatpak_no_se_aconseja_instalarlo(self):
        res = sondas.Resultado()
        with mock.patch.object(sondas, "tiene_adb", return_value=True), \
                mock.patch.object(shutil, "which", return_value=None), \
                mock.patch.object(sandbox, "en_flatpak", return_value=True):
            sondas.sonda_android(self.info(), res)
        self.assertEqual(len(res.consejos), 1)
        self.assertIn("Flatpak", res.consejos[0])
        self.assertNotIn("apt", res.consejos[0])

    def test_sin_adb_fuera_del_flatpak_si_se_aconseja_instalarlo(self):
        res = sondas.Resultado()
        with mock.patch.object(sondas, "tiene_adb", return_value=True), \
                mock.patch.object(shutil, "which", return_value=None), \
                mock.patch.object(sandbox, "en_flatpak", return_value=False):
            sondas.sonda_android(self.info(), res)
        self.assertEqual(len(res.consejos), 1)
        self.assertIn("adb", res.consejos[0])
        self.assertNotIn("Flatpak", res.consejos[0])


class PruebasAlmacenamiento(unittest.TestCase):
    """Dentro del sandbox no se ven los montajes del sistema: ni se inventan («sin montar») ni se enseñan los del propio sandbox."""
    LSBLK = ('{"blockdevices": [{"name": "sdd", "path": "/dev/sdd", "size": 16000000000, "type": "disk", "model": "DataTraveler",'
             ' "vendor": "Kingston", "ro": false, "rm": true, "children": [{"name": "sdd1", "path": "/dev/sdd1", "size": 15999000000,'
             ' "type": "part", "fstype": null, "mountpoints": ["/usr", "/etc/hosts"], "fsavail": "100", "fsused": "200"}]}]}')
    UDEV = {"sdd": {"ID_PART_TABLE_TYPE": "dos"},
            "sdd1": {"ID_FS_TYPE": "vfat", "ID_FS_LABEL": "LLAVERO", "ID_FS_UUID": "1234-ABCD"}}

    def unidades(self, en_flatpak):
        u = almacenamiento.analizar(self.LSBLK)
        if en_flatpak:
            with mock.patch.object(udevdb, "propiedades", side_effect=lambda r: self.UDEV.get(os.path.basename(r), {})):
                return almacenamiento._con_lo_que_sabe_udev(u)
        return u

    def test_el_sistema_de_ficheros_sale_de_la_base_de_datos_de_udev(self):
        disco = self.unidades(True)[0]
        self.assertEqual(disco.tabla, "dos")
        part = disco.particiones[0]
        self.assertEqual((part.fstype, part.etiqueta, part.uuid), ("vfat", "LLAVERO", "1234-ABCD"))

    def test_no_se_dice_ni_montado_ni_sin_montar(self):
        texto = " ".join(v for _k, v in almacenamiento.filas(self.unidades(True)))
        self.assertNotIn("not mounted", texto)
        self.assertNotIn("mounted at", texto)
        self.assertNotIn("/usr", texto)
        self.assertIn("vfat", texto)

    def test_fuera_del_sandbox_se_sigue_diciendo(self):
        texto = " ".join(v for _k, v in almacenamiento.filas(self.unidades(False)))
        self.assertIn("mounted at /usr, /etc/hosts", texto)

    def test_leer_usa_la_base_de_datos_solo_en_el_flatpak(self):
        r = mock.Mock(returncode=0, stdout=self.LSBLK)
        for dentro in (True, False):
            with mock.patch.object(subprocess, "run", return_value=r), \
                    mock.patch.object(shutil, "which", return_value="/usr/bin/lsblk"), \
                    mock.patch.object(almacenamiento, "es_particion", return_value=False), \
                    mock.patch.object(sandbox, "en_flatpak", return_value=dentro), \
                    mock.patch.object(udevdb, "propiedades", return_value={}):
                self.assertEqual(almacenamiento.leer(["/dev/sdd"])[0].montaje_conocido, not dentro)


if __name__ == "__main__":
    unittest.main()
