# SPDX-License-Identifier: GPL-3.0-or-later
"""El reparto en paquetes (confusb-common, confusb y confusb-web): lo que va en el paquete sin ventanas no puede necesitar
GTK ni módulos de la ventana, y no puede quedar ningún módulo sin repartir. Las pruebas de Debian se saltan si no hay
debian/ (el tarball «orig» no lo lleva); las de Fedora/openSUSE (packaging/rpm) y Arch (packaging/arch) vigilan que sus
listas de módulos sigan siendo las mismas y que su versión sea la del programa."""
import ast
import os
import re
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEBIAN = os.path.join(RAIZ, "debian")
CARPETA = os.path.join(RAIZ, "confusb")
SPEC = os.path.join(RAIZ, "packaging", "rpm", "confusb.spec")
PKGBUILD = os.path.join(RAIZ, "packaging", "arch", "PKGBUILD")
FLATPAK = os.path.join(RAIZ, "packaging", "flatpak", "es.masebastia.confusb.yml")
# Los tres paquetes y cómo los llama cada formato: Debian (archivo .install), el spec (sección %files) y el PKGBUILD
# (lista de módulos)
PAQUETES = {"confusb-common": ("", "_comun"), "confusb": (None, "_ventana"), "confusb-web": ("web", "_web")}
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


def modulos_del_spec(seccion: str | None) -> set[str]:
    """Módulos que lista una sección %files del spec: «» es confusb-common (con -f), None el paquete principal (la
    ventana) y «web» el paquete confusb-web."""
    with open(SPEC, encoding="utf-8") as f:
        texto = f.read()
    cabecera = {"": r"%files common\b[^\n]*", None: r"%files\s*$", "web": r"%files web\b[^\n]*"}[seccion]
    m = re.search(rf"^{cabecera}\n(.*?)(?=^%(?:files|changelog)\b|\Z)", texto, re.S | re.M)
    assert m, f"el spec no tiene la sección {seccion!r}"
    return {x.group(1) for x in re.finditer(r"^%\{python3_sitelib\}/confusb/([A-Za-z0-9_]+)\.py\s*$", m.group(1), re.M)}


def modulos_del_pkgbuild(lista: str) -> set[str]:
    with open(PKGBUILD, encoding="utf-8") as f:
        texto = f.read()
    m = re.search(rf"^{lista}=\((.*?)\)", texto, re.S | re.M)
    assert m, f"el PKGBUILD no tiene la lista {lista}"
    return set(m.group(1).split())


@unittest.skipUnless(os.path.isfile(SPEC) and os.path.isfile(PKGBUILD), "sin packaging/")
class PruebasOtrosFormatos(unittest.TestCase):
    """El spec (Fedora, openSUSE) y el PKGBUILD (Arch) reparten los módulos igual que Debian, sin dejar ninguno fuera."""

    def test_los_dos_formatos_reparten_lo_mismo(self):
        for paquete, (seccion, lista) in PAQUETES.items():
            self.assertEqual(sorted(modulos_del_spec(seccion)), sorted(modulos_del_pkgbuild(lista)),
                             f"el spec y el PKGBUILD no reparten igual {paquete}")

    def test_no_queda_ningun_modulo_sin_repartir(self):
        todos = {f[:-3] for f in os.listdir(CARPETA) if f.endswith(".py")}
        for nombre, repartidos in (("spec", [m for s, _ in PAQUETES.values() for m in modulos_del_spec(s)]),
                                   ("PKGBUILD", [m for _, l in PAQUETES.values() for m in modulos_del_pkgbuild(l)])):
            self.assertEqual(sorted(todos - set(repartidos)), [], f"módulos que el {nombre} no instala")
            self.assertEqual(sorted(set(repartidos) - todos), [], f"archivos del {nombre} que no existen")
            self.assertEqual(len(repartidos), len(set(repartidos)), f"módulos en más de un paquete del {nombre}")

    @unittest.skipUnless(os.path.isdir(DEBIAN), "sin debian/")
    def test_el_reparto_es_el_de_debian(self):
        for paquete, (seccion, lista) in PAQUETES.items():
            esperado = modulos_de(paquete)
            self.assertEqual(sorted(modulos_del_spec(seccion)), sorted(esperado), f"el spec no reparte como Debian {paquete}")
            self.assertEqual(sorted(modulos_del_pkgbuild(lista)), sorted(esperado), f"el PKGBUILD no reparte como Debian {paquete}")

    def test_la_version_es_la_del_programa(self):
        from confusb import __version__
        with open(SPEC, encoding="utf-8") as f:
            spec = f.read()
        with open(PKGBUILD, encoding="utf-8") as f:
            pkgbuild = f.read()
        self.assertEqual(re.search(r"^Version:\s*(\S+)", spec, re.M).group(1), __version__, "Version del spec")
        self.assertEqual(re.search(r"^pkgver=(\S+)", pkgbuild, re.M).group(1), __version__, "pkgver del PKGBUILD")
        # la primera entrada del changelog del spec es de esa versión
        primera = re.search(r"^\* .* - (\S+)\s*$", spec.split("%changelog", 1)[1], re.M)
        self.assertTrue(primera and primera.group(1).startswith(__version__ + "-"), "%changelog del spec")

    def test_los_archivos_que_instalan_existen(self):
        """Lo que el spec y el PKGBUILD copian del tarball (no está en debian/, que el tarball no lleva)."""
        for ruta in ("data/confusb.1", "data/confusb.user.service", "data/confusb-web.service",
                     "data/es.masebastia.confusb.desktop", "data/es.masebastia.confusb.servicio.desktop",
                     "data/es.masebastia.confusb.metainfo.xml", "confusb/recursos/icono.svg", "LICENSE"):
            self.assertTrue(os.path.exists(os.path.join(RAIZ, ruta)), ruta)


class PruebasFlatpak(unittest.TestCase):
    """El manifiesto del Flatpak: el mismo identificador que el resto, lo que instala existe y, sobre todo, un sandbox sin
    salidas al sistema (nada de red, del directorio personal ni de los buses del sistema o de la sesión)."""

    @classmethod
    def setUpClass(cls):
        with open(FLATPAK, encoding="utf-8") as f:
            cls.texto = f.read()
        cls.permisos = re.findall(r"^  - (--\S+)", cls.texto.split("modules:")[0], re.M)

    def test_el_identificador_es_el_de_la_aplicacion(self):
        self.assertEqual(re.search(r"^app-id:\s*(\S+)", self.texto, re.M).group(1), "es.masebastia.confusb")
        with open(os.path.join(RAIZ, "data", "es.masebastia.confusb.metainfo.xml"), encoding="utf-8") as f:
            self.assertIn("<id>es.masebastia.confusb</id>", f.read())
        self.assertEqual(re.search(r"^command:\s*(\S+)", self.texto, re.M).group(1), "confusb")

    def test_no_tiene_salidas_al_sistema(self):
        """Los permisos son exactamente estos: cambiarlos (más red, el directorio personal, un bus) es una decisión que
        hay que tomar a propósito, y por eso esta prueba hay que tocarla."""
        self.assertEqual(sorted(self.permisos), sorted([
            "--share=ipc", "--socket=wayland", "--socket=fallback-x11", "--device=all",
            "--filesystem=/run/udev:ro", "--filesystem=host-os:ro",
            "--filesystem=/var/lib/flatpak/exports/share:ro", "--filesystem=xdg-data/flatpak/exports/share:ro"]))

    def test_los_archivos_que_instala_existen(self):
        for ruta in ("data/es.masebastia.confusb.desktop", "data/es.masebastia.confusb.metainfo.xml",
                     "confusb/recursos/icono.svg", "data/confusb.1", "pyproject.toml"):
            self.assertTrue(os.path.exists(os.path.join(RAIZ, ruta)), ruta)

    def test_el_runtime_trae_lo_que_el_programa_necesita(self):
        self.assertRegex(self.texto, r"(?m)^runtime: org\.gnome\.Platform$")
        self.assertRegex(self.texto, r"(?m)^separate-locales: false$")      # las traducciones, donde las busca i18n.py


if __name__ == "__main__":
    unittest.main()
