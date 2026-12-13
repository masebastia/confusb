# SPDX-License-Identifier: GPL-3.0-or-later
"""Los datos del equipo de la cabecera: administrador, procesador y RAM."""
import io
import os
import sys
import tempfile
import unittest
from unittest import mock

from confusb import elevar, i18n, preferencias, sistema, usbinfo

CPUINFO_X86 = """processor\t: 0
vendor_id\t: AuthenticAMD
model name\t: AMD Ryzen 7 5700G with Radeon Graphics
cpu MHz\t\t: 3800.000

processor\t: 1
model name\t: AMD Ryzen 7 5700G with Radeon Graphics
"""
CPUINFO_INTEL = "processor\t: 0\nmodel name\t: Intel(R) Core(TM) i5-8250U CPU @  1.60GHz\n"
CPUINFO_ARM32 = "processor\t: 0\nProcessor\t: ARMv7 Processor rev 4 (v7l)\nHardware\t: BCM2835\n"
CPUINFO_ARM64 = "processor\t: 0\nBogoMIPS\t: 108.00\nFeatures\t: fp asimd evtstrm\nCPU part\t: 0xd08\n"
MEMINFO = """MemTotal:       14105992 kB
MemFree:         7722396 kB
MemAvailable:   10403668 kB
Buffers:          100000 kB
Cached:          2000000 kB
"""


class Base(unittest.TestCase):
    def archivo(self, texto):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        ruta = os.path.join(d.name, "datos")
        with open(ruta, "w") as f:
            f.write(texto)
        return ruta


class PruebasProcesador(Base):
    def test_el_nombre_del_procesador_en_x86(self):
        self.assertEqual(sistema.procesador(self.archivo(CPUINFO_X86)), "AMD Ryzen 7 5700G with Radeon Graphics")

    def test_se_quitan_las_marcas_y_los_espacios_de_mas(self):
        self.assertEqual(sistema.procesador(self.archivo(CPUINFO_INTEL)), "Intel Core i5-8250U CPU @ 1.60GHz")

    def test_arm_de_32_bits_usa_processor(self):
        self.assertEqual(sistema.procesador(self.archivo(CPUINFO_ARM32)), "ARMv7 Processor rev 4 (v7l)")

    def test_sin_nombre_en_cpuinfo_se_pregunta_a_lscpu(self):
        salida = mock.Mock(stdout="Architecture:  aarch64\nModel name:    Cortex-A72\n")
        with mock.patch.object(sistema.subprocess, "run", return_value=salida):
            self.assertEqual(sistema.procesador(self.archivo(CPUINFO_ARM64)), "Cortex-A72")

    def test_si_no_hay_nada_no_falla(self):
        with mock.patch.object(sistema.subprocess, "run", side_effect=FileNotFoundError), \
                mock.patch.object(sistema.platform, "processor", return_value=""), \
                mock.patch.object(sistema.platform, "machine", return_value="riscv64"):
            self.assertEqual(sistema.procesador("/no/existe"), "riscv64")


class PruebasMemoria(Base):
    def test_usada_es_el_total_menos_lo_disponible(self):
        usada, total = sistema.memoria(self.archivo(MEMINFO))
        self.assertEqual(total, 14105992 * 1024)
        self.assertEqual(usada, (14105992 - 10403668) * 1024)

    def test_sin_memavailable_se_cuenta_lo_recuperable(self):
        texto = "MemTotal: 1000 kB\nMemFree: 100 kB\nBuffers: 50 kB\nCached: 150 kB\n"
        self.assertEqual(sistema.memoria(self.archivo(texto)), (700 * 1024, 1000 * 1024))

    def test_archivo_ilegible_o_vacio(self):
        self.assertEqual(sistema.memoria("/no/existe"), (0, 0))
        self.assertEqual(sistema.memoria(self.archivo("")), (0, 0))

    def test_lo_usado_nunca_pasa_del_total_ni_baja_de_cero(self):
        usada, total = sistema.memoria(self.archivo("MemTotal: 1000 kB\nMemAvailable: 5000 kB\n"))
        self.assertEqual((usada, total), (0, 1000 * 1024))


class PruebasAdministrador(unittest.TestCase):
    def test_es_administrador_solo_con_uid_cero(self):
        with mock.patch.object(sistema.os, "geteuid", return_value=0):
            self.assertTrue(sistema.es_administrador())
        with mock.patch.object(sistema.os, "geteuid", return_value=1000):
            self.assertFalse(sistema.es_administrador())


class PruebasPcsc(Base):
    def raiz(self, *archivos):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        for a in archivos:
            ruta = os.path.join(d.name, a.lstrip("/"))
            os.makedirs(os.path.dirname(ruta), exist_ok=True)
            open(ruta, "w").close()
        return d.name

    def test_hace_falta_el_demonio_y_el_controlador(self):
        self.assertTrue(sistema.pcsc_instalado(self.raiz("/usr/sbin/pcscd", "/usr/lib/pcsc/drivers/ifd-ccid.bundle/x")))
        self.assertFalse(sistema.pcsc_instalado(self.raiz("/usr/sbin/pcscd")))
        self.assertFalse(sistema.pcsc_instalado(self.raiz("/usr/lib/pcsc/drivers/ifd-ccid.bundle/x")))
        self.assertFalse(sistema.pcsc_instalado(self.raiz()))

    def test_el_controlador_tambien_puede_estar_en_la_carpeta_multiarquitectura(self):
        raiz = self.raiz("/usr/bin/pcscd", "/usr/lib/x86_64-linux-gnu/pcsc/drivers/ifd-ccid.bundle/x")
        self.assertTrue(sistema.pcsc_instalado(raiz))


class PruebasTieneControlador(unittest.TestCase):
    def info(self, drivers, clases):
        i = usbinfo.DeviceInfo("/x")
        i.drivers, i.classes = drivers, set(clases)
        return i

    def test_con_modulo_del_kernel(self):
        self.assertTrue(usbinfo.tiene_controlador(self.info(["usbhid"], {3})))

    def test_sin_nada_no_tiene(self):
        self.assertFalse(usbinfo.tiene_controlador(self.info([], {255})))
        self.assertFalse(usbinfo.tiene_controlador(self.info(["usbfs"], {255})))

    def test_un_lector_de_tarjetas_lo_lleva_pcscd_con_libccid(self):
        lector = self.info(["usbfs"], {0, 0x0B})
        with mock.patch.object(sistema, "pcsc_instalado", return_value=True):
            self.assertTrue(usbinfo.tiene_controlador(lector))
        with mock.patch.object(sistema, "pcsc_instalado", return_value=False):
            self.assertFalse(usbinfo.tiene_controlador(lector))      # el caso por el que nació confusb: falta pcscd

    def test_pcscd_no_vale_para_otros_dispositivos(self):
        with mock.patch.object(sistema, "pcsc_instalado", return_value=True):
            self.assertFalse(usbinfo.tiene_controlador(self.info(["usbfs"], {255})))


class PruebasElevar(Base):
    ENTORNO = {"DISPLAY": ":0", "WAYLAND_DISPLAY": "wayland-0", "XDG_RUNTIME_DIR": "/run/user/1000", "LANG": "es_ES.UTF-8",
               "LC_NUMERIC": "es_ES.UTF-8", "XDG_CONFIG_HOME": "/home/u/.config", "SECRETO": "no"}

    def test_el_comando_lleva_lo_necesario_y_no_las_carpetas_del_usuario(self):
        cmd = elevar.orden(["pkexec"], "/home/u/.config/confusb/ajustes.json", self.ENTORNO)
        self.assertEqual(cmd[0], "pkexec")
        self.assertTrue(cmd[1].endswith("env"))
        resto = cmd[2:]
        for nombre in ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME", "XDG_STATE_HOME"):
            i = resto.index(nombre)
            self.assertEqual(resto[i - 1], "-u")
        for esperado in ("WAYLAND_DISPLAY=wayland-0", "XDG_RUNTIME_DIR=/run/user/1000", "LANG=es_ES.UTF-8",
                         "LC_NUMERIC=es_ES.UTF-8", "CONFUSB_AVISAR_LISTO=1", "PYTHONDONTWRITEBYTECODE=1",
                         "CONFUSB_AJUSTES_ORIGEN=/home/u/.config/confusb/ajustes.json"):
            self.assertIn(esperado, resto)
        self.assertFalse([x for x in resto if x.startswith(("SECRETO", "XDG_CONFIG_HOME="))])   # solo lo necesario
        self.assertTrue([x for x in resto if x.startswith("HOME=/")])                           # el de root, no el del usuario
        self.assertNotIn("HOME=/home/u", resto)

    def test_el_proceso_de_root_recibe_el_tema_del_usuario_y_quien_es(self):
        """Root no ve la sesión del usuario: sin esto la ventana reabierta salía en tema claro aunque el sistema
        estuviera en oscuro."""
        oscuro = elevar.orden(["sudo", "-n"], "/x", self.ENTORNO, esquema="dark")
        self.assertIn(f"{elevar.ESQUEMA}=dark", oscuro)
        self.assertIn(f"{elevar.USUARIO}={os.getuid()}", oscuro)
        self.assertIn(f"{elevar.ESQUEMA}=light", elevar.orden(["sudo", "-n"], "/x", self.ENTORNO, esquema="light"))
        sin = elevar.orden(["sudo", "-n"], "/x", self.ENTORNO)
        self.assertFalse([x for x in sin if x.startswith(elevar.ESQUEMA)])          # si no se sabe, no se inventa
        raro = elevar.orden(["sudo", "-n"], "/x", self.ENTORNO, esquema="morado")
        self.assertFalse([x for x in raro if x.startswith(elevar.ESQUEMA)])

    def test_esquema_forzado_solo_vale_dark_o_light(self):
        for valor, esperado in (("dark", "dark"), ("light", "light"), ("morado", None), ("", None)):
            with mock.patch.dict(os.environ, {elevar.ESQUEMA: valor}):
                self.assertEqual(elevar.esquema_forzado(), esperado, valor)
        with mock.patch.dict(os.environ):
            os.environ.pop(elevar.ESQUEMA, None)
            self.assertIsNone(elevar.esquema_forzado())

    def test_como_usuario_no_toca_el_comando_si_no_se_es_root(self):
        cmd = ["gnome-control-center", "sound"]
        with mock.patch.dict(os.environ, {elevar.USUARIO: "1000"}), mock.patch.object(elevar.os, "geteuid", return_value=1000):
            self.assertEqual(elevar.como_usuario(cmd), cmd)

    def test_como_usuario_abre_la_aplicacion_como_el_usuario_que_reabrio_confusb(self):
        cmd = ["gnome-control-center", "sound"]
        entorno = {elevar.USUARIO: "1000", "XDG_RUNTIME_DIR": "/run/user/1000"}
        quien = mock.Mock(pw_name="marcos")
        with mock.patch.dict(os.environ, entorno), mock.patch.object(elevar.os, "geteuid", return_value=0), \
                mock.patch.object(elevar.pwd, "getpwuid", return_value=quien), \
                mock.patch.object(elevar.shutil, "which", side_effect={"runuser": "/usr/sbin/runuser", "env": "/usr/bin/env"}.get):
            esperado = ["/usr/sbin/runuser", "-u", "marcos", "--", "/usr/bin/env",
                        "DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus", *cmd]
            self.assertEqual(elevar.como_usuario(cmd), esperado)

    def test_como_usuario_sin_dato_o_sin_runuser_deja_el_comando_como_estaba(self):
        cmd = ["gnome-control-center", "sound"]
        with mock.patch.object(elevar.os, "geteuid", return_value=0):
            with mock.patch.dict(os.environ):
                os.environ.pop(elevar.USUARIO, None)
                self.assertEqual(elevar.como_usuario(cmd), cmd)             # root «de verdad» (sudo confusb)
            with mock.patch.dict(os.environ, {elevar.USUARIO: "0"}):
                self.assertEqual(elevar.como_usuario(cmd), cmd)
            with mock.patch.dict(os.environ, {elevar.USUARIO: "1000"}), \
                    mock.patch.object(elevar.pwd, "getpwuid", return_value=mock.Mock(pw_name="marcos")), \
                    mock.patch.object(elevar.shutil, "which", return_value=None):
                self.assertEqual(elevar.como_usuario(cmd), cmd)

    def test_abre_la_ventana_y_no_el_servicio(self):
        cmd = elevar.orden(["pkexec"], "/x", self.ENTORNO)
        self.assertEqual(cmd[-1], "--devices")          # sin argumentos, confusb arranca el servicio, no la ventana

    def test_el_acceso_web_se_ejecuta_como_administrador_sin_nada_del_usuario(self):
        cmd = elevar.orden_web(["sudo", "-n"], ["enable", "--lang", "es"])
        self.assertEqual(cmd[:2], ["sudo", "-n"])
        self.assertEqual(cmd[-4:], ["--web", "enable", "--lang", "es"])
        resto = cmd[2:]
        for nombre in ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME", "XDG_STATE_HOME"):
            self.assertEqual(resto[resto.index(nombre) - 1], "-u")
        self.assertIn("PYTHONDONTWRITEBYTECODE=1", resto)
        self.assertTrue([x for x in resto if x.startswith("HOME=/")])
        self.assertNotIn("--devices", cmd)          # no es la ventana

    def test_ejecutar_web_devuelve_codigo_salida_y_errores(self):
        cmd = [sys.executable, "-c", "import sys; print('http://x/#token=abc'); sys.stderr.write('aviso'); sys.exit(0)"]
        self.assertEqual(elevar.ejecutar_web([], cmd=cmd), (0, "http://x/#token=abc", "aviso"))
        cmd = [sys.executable, "-c", "import sys; sys.stderr.write('Not authorized'); sys.exit(126)"]
        self.assertEqual(elevar.ejecutar_web([], cmd=cmd), (126, "", "Not authorized"))
        self.assertEqual(elevar.ejecutar_web([], cmd=["/no/existe/seguro"])[0], 127)

    def test_ejecutar_web_sin_manera_de_pedir_permisos(self):
        with mock.patch.object(elevar, "metodo", return_value=None):
            self.assertIsNone(elevar.ejecutar_web(["enable"]))

    def test_primero_sudo_sin_contrasena_y_si_no_pkexec(self):
        quien = {"sudo": "/usr/bin/sudo", "pkexec": "/usr/bin/pkexec"}
        with mock.patch.object(elevar.shutil, "which", side_effect=quien.get), \
                mock.patch.object(elevar, "_sudo_sin_clave", return_value=True):
            self.assertEqual(elevar.metodo(), ["sudo", "-n"])
        with mock.patch.object(elevar.shutil, "which", side_effect=quien.get), \
                mock.patch.object(elevar, "_sudo_sin_clave", return_value=False):
            self.assertEqual(elevar.metodo(), ["pkexec"])
        with mock.patch.object(elevar.shutil, "which", side_effect={"sudo": "/usr/bin/sudo"}.get), \
                mock.patch.object(elevar, "_sudo_sin_clave", return_value=False):
            self.assertIsNone(elevar.metodo())

    def esperar(self, cmd, plazo=10):
        import threading
        sucesos, fin = [], threading.Event()
        elevar.lanzar(lambda: (sucesos.append(("listo",)), fin.set()),
                      lambda c, t: (sucesos.append(("fallo", c, t)), fin.set()), cmd=cmd)
        self.assertTrue(fin.wait(plazo))
        return sucesos

    def test_cuando_el_proceso_avisa_se_llama_a_al_listo(self):
        cmd = [sys.executable, "-c", f"print({elevar.MARCA!r}, flush=True); import time; time.sleep(0.3)"]
        self.assertEqual(self.esperar(cmd), [("listo",)])

    def test_si_termina_sin_avisar_se_llama_a_al_fallar_con_su_error(self):
        cmd = [sys.executable, "-c", "import sys; sys.stderr.write('Not authorized'); sys.exit(126)"]
        self.assertEqual(self.esperar(cmd), [("fallo", 126, "Not authorized")])

    def test_sin_manera_de_pedir_permisos_devuelve_false(self):
        with mock.patch.object(elevar, "metodo", return_value=None):
            self.assertFalse(elevar.lanzar(lambda: None, lambda c, t: None))

    def test_avisar_listo_escribe_la_marca_una_sola_vez_y_solo_si_se_pide(self):
        antes = sys.stdout
        try:
            with mock.patch.dict(os.environ, {}, clear=False):
                os.environ.pop(elevar.AVISAR, None)
                sys.stdout = io.StringIO()
                elevar.avisar_listo()
                self.assertEqual(sys.stdout.getvalue(), "")          # nadie lo pidió
                os.environ[elevar.AVISAR] = "1"
                salida = sys.stdout = io.StringIO()
                elevar.avisar_listo()
                self.assertEqual(salida.getvalue().strip(), elevar.MARCA)
                self.assertNotIn(elevar.AVISAR, os.environ)
        finally:
            actual, sys.stdout = sys.stdout, antes
            actual.close()


class PruebasAjustesWeb(Base):
    """El texto de error que enseña la sección «Acceso web» del diálogo de ajustes."""

    def setUp(self):
        super().setUp()
        from confusb import componentes
        self.error = componentes.InterfazDialogo._error_web
        i18n.activar("en")

    def test_todo_bien_no_dice_nada(self):
        self.assertEqual(self.error((0, "", "")), "")

    def test_el_error_del_proceso(self):
        self.assertEqual(self.error((126, "", "Not authorized")), "Error: Not authorized")
        self.assertEqual(self.error((1, "", "")), "Error: 1")

    def test_sin_manera_de_pedir_permisos_dice_que_hacer(self):
        self.assertIn("sudo confusb --web enable", self.error(None))

    def test_una_excepcion(self):
        self.assertEqual(self.error(OSError("boom")), "Error: boom")


class PruebasAjustesComoAdministrador(Base):
    def setUp(self):
        self.addCleanup(i18n.activar, "en")          # crear Preferencias activa el idioma de los ajustes (global)

    def test_parte_de_una_copia_de_los_ajustes_del_usuario_sin_tocarlos(self):
        origen = self.archivo('{"idioma": "de", "cristal": true}')
        carpeta = tempfile.TemporaryDirectory()
        self.addCleanup(carpeta.cleanup)
        from gi.repository import GLib
        with mock.patch.object(GLib, "get_user_config_dir", return_value=carpeta.name), \
                mock.patch.dict(os.environ, {elevar.ORIGEN: origen}):
            p = preferencias.Preferencias()
        self.assertEqual(p.valores["idioma"], "de")
        self.assertTrue(p.valores["cristal"])
        self.assertTrue(os.path.exists(os.path.join(carpeta.name, "confusb", "ajustes.json")))   # la copia, en su sitio
        with open(origen) as f:
            self.assertIn('"idioma": "de"', f.read())                                            # el original, intacto

    def test_sin_la_variable_no_se_copia_nada(self):
        carpeta = tempfile.TemporaryDirectory()
        self.addCleanup(carpeta.cleanup)
        from gi.repository import GLib
        with mock.patch.object(GLib, "get_user_config_dir", return_value=carpeta.name), \
                mock.patch.dict(os.environ, {}):
            os.environ.pop(elevar.ORIGEN, None)
            preferencias.Preferencias()
        self.assertFalse(os.path.exists(os.path.join(carpeta.name, "confusb", "ajustes.json")))


@unittest.skipUnless(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"), "necesita una pantalla")
class PruebasInfoSistema(unittest.TestCase):
    def setUp(self):
        from confusb import componentes  # noqa: F401  (al importarlo se crean los ajustes, que activan el idioma del sistema)
        i18n.activar("en")
        from gi.repository import Gtk
        Gtk.init()

    def info(self, uid, al_reabrir=lambda: None):
        from confusb.componentes import InfoSistema
        with mock.patch.object(sistema.os, "geteuid", return_value=uid), \
                mock.patch.object(sistema, "procesador", return_value="Procesador de prueba"), \
                mock.patch.object(sistema, "memoria", return_value=(2 * 1024 ** 3, 8 * 1024 ** 3)):
            return InfoSistema(al_reabrir)

    def textos(self, w):
        out = []
        if hasattr(w, "get_text"):
            out.append(w.get_text())
        elif hasattr(w, "get_label") and w.get_label():
            out.append(w.get_label())
        h = w.get_first_child()
        while h is not None:
            out += self.textos(h)
            h = h.get_next_sibling()
        return out

    def test_sin_ser_administrador_avisa_y_lo_aconseja(self):
        info = self.info(1000)
        self.assertIsNotNone(info.aviso)
        textos = " | ".join(self.textos(info))
        self.assertIn("Not running as administrator", textos)
        self.assertIn("advisable", textos)

    def test_siendo_administrador_no_hay_aviso_ni_boton_y_lo_dice(self):
        info = self.info(0)
        self.assertIsNone(info.aviso)
        self.assertIsNone(info.boton)
        textos = " | ".join(self.textos(info))
        self.assertIn("Running as administrator", textos)
        self.assertNotIn("Not running", textos)

    def test_el_boton_de_reabrir_llama_a_quien_lo_pidio_y_se_puede_bloquear(self):
        llamadas = []
        info = self.info(1000, lambda: llamadas.append(1))
        self.assertIn("Reopen as administrator", " | ".join(self.textos(info)))
        info.boton.emit("clicked")
        self.assertEqual(llamadas, [1])
        info.esperando(True)
        self.assertFalse(info.boton.get_sensitive())
        info.esperando(False)
        self.assertTrue(info.boton.get_sensitive())

    def test_enseña_el_procesador_y_la_ram_usada_y_total(self):
        info = self.info(1000)
        self.assertEqual(info.procesador.get_text(), "Procesador de prueba")
        # el formato (separador decimal, espacio) es el de la configuración regional: se compara con el de GLib
        from gi.repository import GLib
        iec = GLib.FormatSizeFlags.IEC_UNITS
        self.assertEqual(info.ram.get_text(), "RAM {} / {}".format(GLib.format_size_full(2 * 1024 ** 3, iec),
                                                                   GLib.format_size_full(8 * 1024 ** 3, iec)))
        self.assertIn("GiB", info.ram.get_text())

    def test_no_ensancha_la_cabecera_en_una_ventana_estrecha(self):
        from gi.repository import Gtk
        minimo = self.info(1000).measure(Gtk.Orientation.HORIZONTAL, -1)[0]
        self.assertLess(minimo, 250)         # el aviso se acorta o se parte en líneas, no fija un ancho mínimo grande

    def test_sin_datos_no_se_enseñan_las_lineas_vacias(self):
        from confusb.componentes import InfoSistema
        with mock.patch.object(sistema, "procesador", return_value=""), \
                mock.patch.object(sistema, "memoria", return_value=(0, 0)):
            info = InfoSistema()
        self.assertFalse(info.procesador.get_visible())
        self.assertFalse(info.ram.get_visible())


if __name__ == "__main__":
    unittest.main()
