# SPDX-License-Identifier: GPL-3.0-or-later
"""Los datos del equipo de la cabecera: administrador, procesador y RAM."""
import os
import tempfile
import unittest
from unittest import mock

from confusb import i18n, sistema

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


@unittest.skipUnless(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"), "necesita una pantalla")
class PruebasInfoSistema(unittest.TestCase):
    def setUp(self):
        i18n.activar("en")
        from gi.repository import Gtk
        Gtk.init()

    def info(self, uid):
        from confusb.componentes import InfoSistema
        with mock.patch.object(sistema.os, "geteuid", return_value=uid), \
                mock.patch.object(sistema, "procesador", return_value="Procesador de prueba"), \
                mock.patch.object(sistema, "memoria", return_value=(2 * 1024 ** 3, 8 * 1024 ** 3)):
            return InfoSistema()

    def textos(self, w):
        out = []
        if hasattr(w, "get_text"):
            out.append(w.get_text())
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

    def test_siendo_administrador_no_hay_aviso(self):
        info = self.info(0)
        self.assertIsNone(info.aviso)
        self.assertNotIn("administrator", " | ".join(self.textos(info)).replace("Procesador", ""))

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
