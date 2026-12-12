# SPDX-License-Identifier: GPL-3.0-or-later
"""El reparto en paquetes de Debian (confusb-common, confusb y confusb-web): lo que va en el paquete sin ventanas no
puede necesitar GTK ni módulos de la ventana, y no puede quedar ningún módulo sin repartir. Se salta si no hay debian/
(el tarball «orig» no lo lleva)."""
import ast
import os
import re
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEBIAN = os.path.join(RAIZ, "debian")
CARPETA = os.path.join(RAIZ, "confusb")
GUI = {"Gtk", "Gdk", "Adw", "GUdev", "Gst", "Graphene", "Gsk", "Pango", "GdkPixbuf", "PangoCairo"}
# Lo que el comando puede cargar a demanda aunque viva en otro paquete (y avisa si ese paquete no está instalado)
A_DEMANDA = {"cli": {"app", "servicio", "webservicio"}}


def modulos_de(paquete: str) -> set[str]:
    with open(os.path.join(DEBIAN, paquete + ".install"), encoding="utf-8") as f:
        return {m.group(1) for m in re.finditer(r"/confusb/([A-Za-z0-9_]+)\.py\s*$", f.read(), re.M)}


def importaciones(modulo: str) -> tuple[set[str], set[str]]:
    """(módulos locales, espacios de nombres de gi.repository) que importa, en cualquier parte del archivo."""
    with open(os.path.join(CARPETA, modulo + ".py"), encoding="utf-8") as f:
        arbol = ast.parse(f.read())
    locales, gi = set(), set()
    for n in ast.walk(arbol):
        if isinstance(n, ast.ImportFrom):
            if n.level == 1:
                locales.update([n.module] if n.module else [a.name for a in n.names])
            elif n.module == "gi.repository":
                gi.update(a.name for a in n.names)
    # «from . import __version__» importa un nombre del paquete, no un módulo
    return {m for m in locales if os.path.exists(os.path.join(CARPETA, m + ".py"))}, gi


@unittest.skipUnless(os.path.isdir(DEBIAN), "sin debian/")
class PruebasPaquetes(unittest.TestCase):
    def setUp(self):
        self.comun = modulos_de("confusb-common")
        self.ventana = modulos_de("confusb")
        self.web = modulos_de("confusb-web")

    def test_cada_modulo_esta_en_un_solo_paquete(self):
        todos = {f[:-3] for f in os.listdir(CARPETA) if f.endswith(".py")}
        repartidos = [*self.comun, *self.ventana, *self.web]
        self.assertEqual(sorted(todos - set(repartidos)), [], "módulos que ningún paquete instala")
        self.assertEqual(len(repartidos), len(set(repartidos)), "módulos en más de un paquete")
        self.assertEqual(sorted(set(repartidos) - todos), [], "archivos que no existen")

    def test_sin_gtk_en_comun_ni_en_web(self):
        for m in sorted(self.comun | self.web):
            self.assertEqual(sorted(importaciones(m)[1] & GUI), [], f"{m}.py carga GTK, y no va en el paquete de la ventana")

    def test_lo_comun_solo_importa_lo_comun(self):
        for m in sorted(self.comun):
            ajeno = importaciones(m)[0] - self.comun - A_DEMANDA.get(m, set())
            self.assertEqual(sorted(ajeno), [], f"{m}.py (confusb-common) importa módulos de otro paquete")

    def test_la_web_solo_importa_lo_comun_y_lo_suyo(self):
        for m in sorted(self.web):
            ajeno = importaciones(m)[0] - self.comun - self.web
            self.assertEqual(sorted(ajeno), [], f"{m}.py (confusb-web) importa módulos de la ventana")

    def test_la_ventana_depende_del_paquete_comun_y_la_web_tambien(self):
        with open(os.path.join(DEBIAN, "control"), encoding="utf-8") as f:
            control = f.read()
        for paquete in ("confusb", "confusb-web"):
            bloque = re.search(rf"^Package: {re.escape(paquete)}\n.*?(?=\n\n|\Z)", control, re.S | re.M).group(0)
            self.assertIn("confusb-common (= ${binary:Version})", bloque)
        bloque = re.search(r"^Package: confusb-web\n.*?(?=\n\n|\Z)", control, re.S | re.M).group(0)
        self.assertNotIn("gir1.2-gtk", bloque)

    def test_la_unidad_de_sistema_es_solo_del_paquete_web(self):
        self.assertTrue(os.path.exists(os.path.join(DEBIAN, "confusb-web.service")))
        for paquete in ("confusb", "confusb-common"):
            with open(os.path.join(DEBIAN, paquete + ".install"), encoding="utf-8") as f:
                self.assertNotIn("service", f.read())


if __name__ == "__main__":
    unittest.main()
