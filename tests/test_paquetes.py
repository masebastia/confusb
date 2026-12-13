# SPDX-License-Identifier: GPL-3.0-or-later
"""El gestor de paquetes de la distribución: cuál es, cómo se llaman allí los paquetes de Debian que cita kb.py, qué hay
instalado y cómo se instala. Las salidas de apt, rpm, dnf, pacman y zypper son de ejemplo: solo se ha usado apt de verdad."""
import os
import tempfile
import unittest
from unittest import mock

from confusb import kb, paquetes
from confusb.paquetes import APT, DNF, PACMAN, ZYPPER

OS_RELEASE = {
    "debian": 'PRETTY_NAME="Debian GNU/Linux 13 (trixie)"\nID=debian\nVERSION_ID="13"\n',
    "ubuntu": 'NAME="Ubuntu"\nID=ubuntu\nID_LIKE=debian\n',
    "mint": 'NAME="Linux Mint"\nID=linuxmint\nID_LIKE="ubuntu debian"\n',
    "fedora": "NAME=Fedora\nID=fedora\nVERSION_ID=42\n",
    "rocky": 'NAME="Rocky Linux"\nID="rocky"\nID_LIKE="rhel centos fedora"\n',
    "nobara": 'NAME="Nobara Linux"\nID=nobara\nID_LIKE="rhel centos fedora"\n',
    "arch": "NAME=\"Arch Linux\"\nID=arch\n",
    "manjaro": "NAME=\"Manjaro Linux\"\nID=manjaro\nID_LIKE=arch\n",
    "endeavour": "NAME=\"EndeavourOS\"\nID=endeavouros\nID_LIKE=arch\n",
    "tumbleweed": 'NAME="openSUSE Tumbleweed"\nID="opensuse-tumbleweed"\nID_LIKE="opensuse suse"\n',
    "leap": 'NAME="openSUSE Leap"\nID="opensuse-leap"\nID_LIKE="suse opensuse"\n',
    "rara": "NAME=\"Distro Rara\"\nID=rara\n",
}


def con_os_release(clave: str) -> str:
    f = tempfile.NamedTemporaryFile("w", suffix="-os-release", delete=False, encoding="utf-8")
    f.write(OS_RELEASE[clave])
    f.close()
    return f.name


def con(*ejecutables):
    """Un `which` que solo encuentra esos programas."""
    return lambda nombre: f"/usr/bin/{nombre}" if nombre in ejecutables else None


class PruebasDeteccion(unittest.TestCase):
    def detectar(self, clave, *ejecutables):
        ruta = con_os_release(clave)
        self.addCleanup(os.unlink, ruta)
        return paquetes.detectar(ruta, con(*ejecutables), forzado="")

    def test_cada_distribucion_con_su_gestor(self):
        for clave, esperado, programa in (
                ("debian", APT, "apt-get"), ("ubuntu", APT, "apt-get"), ("mint", APT, "apt-get"),
                ("fedora", DNF, "dnf"), ("rocky", DNF, "dnf"), ("nobara", DNF, "dnf"),
                ("arch", PACMAN, "pacman"), ("manjaro", PACMAN, "pacman"), ("endeavour", PACMAN, "pacman"),
                ("tumbleweed", ZYPPER, "zypper"), ("leap", ZYPPER, "zypper")):
            with self.subTest(clave):
                self.assertIs(self.detectar(clave, programa), esperado)

    def test_si_dice_una_cosa_pero_no_tiene_su_gestor_se_busca_el_que_haya(self):
        self.assertIs(self.detectar("rara", "pacman"), PACMAN)       # una derivada que no dice de quién es
        self.assertIs(self.detectar("fedora", "zypper"), ZYPPER)     # el ejecutable manda sobre lo que dice el archivo

    def test_sin_ningun_gestor_no_hay(self):
        self.assertIsNone(self.detectar("rara"))
        self.assertIsNone(paquetes.detectar("/no/existe", con(), forzado=""))      # ni siquiera hay os-release

    def test_sin_os_release_se_usa_lo_que_haya(self):
        self.assertIs(paquetes.detectar("/no/existe", con("dnf"), forzado=""), DNF)

    def test_se_puede_forzar_con_la_variable(self):
        with mock.patch.dict(os.environ, {"CONFUSB_GESTOR": "zypper"}):
            self.assertIs(paquetes.detectar("/no/existe", con(), forzado=None), ZYPPER)
        with mock.patch.dict(os.environ, {"CONFUSB_GESTOR": "ninguno"}):
            self.assertIsNone(paquetes.detectar("/no/existe", con("apt-get"), forzado=None))


class PruebasNombres(unittest.TestCase):
    def test_en_debian_los_nombres_son_los_de_kb(self):
        self.assertEqual(paquetes.nativos("libccid", APT), ["libccid"])
        self.assertEqual(paquetes.nativos("lo-que-sea", APT), ["lo-que-sea"])

    def test_lo_que_no_esta_en_la_tabla_se_llama_igual(self):
        self.assertEqual(paquetes.nativos("picocom", DNF), ["picocom"])
        self.assertEqual(paquetes.nativos("cups", PACMAN), ["cups"])

    def test_los_nombres_de_cada_familia(self):
        for familia, gestor in (("fedora", DNF), ("arch", PACMAN), ("suse", ZYPPER)):
            with self.subTest(familia):
                self.assertEqual(paquetes.nativos("libccid", gestor), paquetes.EQUIVALENTES["libccid"][familia])
                self.assertEqual(paquetes.nativos("adb", gestor), ["android-tools"])

    def test_la_tabla_solo_habla_de_paquetes_de_kb_y_de_familias_que_existen(self):
        usados = set(kb_paquetes())
        familias = {g.familia for g in paquetes.GESTORES.values()} - {"debian"}
        for nombre, por_familia in paquetes.EQUIVALENTES.items():
            self.assertIn(nombre, usados, f"{nombre} no sale en kb.py")
            self.assertLessEqual(set(por_familia), familias, nombre)
            for lista in por_familia.values():
                self.assertIsInstance(lista, list)
                self.assertTrue(all(paquetes.NOMBRE_VALIDO.match(n) for n in lista), lista)

    def test_nada_de_lo_que_ofrece_kb_se_pierde_sin_decirlo(self):
        """Todo paquete de kb.py tiene nombre en cada familia (el mismo, otro, o ninguno a propósito: lista vacía)."""
        for nombre in kb_paquetes():
            for gestor in (DNF, PACMAN, ZYPPER):
                self.assertIsInstance(paquetes.nativos(nombre, gestor), list)


def kb_paquetes():
    """Todos los paquetes que cita kb.py, esté la entrada donde esté."""
    salida = set()

    def recorrer(x):
        if isinstance(x, dict):
            salida.update(x.get("packages", []) if isinstance(x.get("packages"), list) else [])
            salida.update(x.get("externa", {}).get("paquetes", []) if isinstance(x.get("externa"), dict) else [])
            if isinstance(x.get("needs"), str):
                salida.add(x["needs"])
            for v in x.values():
                recorrer(v)
        elif isinstance(x, (list, tuple)):
            for v in x:
                recorrer(v)
    for nombre in dir(kb):
        if not nombre.startswith("_"):
            recorrer(getattr(kb, nombre))
    return salida


APT_POLICY = """pcscd:
  Installed: 2.0.3-1
  Candidate: 2.0.3-1
  Version table:
 *** 2.0.3-1 500
picocom:
  Installed: (none)
  Candidate: 3.1-5
  Version table:
     3.1-5 500
autofirma:
  Installed: (none)
  Candidate: (none)
"""


class PruebasEstados(unittest.TestCase):
    def estados(self, gestor, nombres, respuestas, existentes=("rpm",)):
        """Los estados con esas salidas de comando (por el nombre del programa) y esos programas instalados."""
        def ejecutar(cmd, plazo=20):
            return respuestas.get(cmd[0], "")
        with mock.patch.object(paquetes, "_ejecutar", side_effect=ejecutar), \
                mock.patch.object(paquetes.shutil, "which", side_effect=con(*existentes, "apt-cache")):
            return paquetes.estados(nombres, gestor)

    def test_apt(self):
        self.assertEqual(self.estados(APT, ["pcscd", "picocom", "autofirma"], {"apt-cache": APT_POLICY}),
                         {"pcscd": "installed", "picocom": "available", "autofirma": "missing"})

    def test_dnf_rpm_dice_lo_instalado_y_dnf_lo_que_ofrece(self):
        rpm = "pcsc-lite\npackage picocom is not installed\npackage autofirma is not installed\n"
        dnf = "picocom\npicocom\n"                  # una línea por versión o arquitectura
        self.assertEqual(self.estados(DNF, ["pcsc-lite", "picocom", "autofirma"], {"rpm": rpm, "dnf": dnf}),
                         {"pcsc-lite": "installed", "picocom": "available", "autofirma": "missing"})

    def test_dnf_sin_cache_se_deja_intentar(self):
        """Si dnf no contesta (sin metadatos descargados) no se afirma que falte: lo dirá la instalación."""
        rpm = "package picocom is not installed\n"
        self.assertEqual(self.estados(DNF, ["picocom"], {"rpm": rpm, "dnf": ""}), {"picocom": "available"})

    def test_pacman(self):
        def ejecutar(cmd, plazo=20):
            if cmd[:2] == ["pacman", "-Qq"]:
                return "pcsclite\n"                     # los que están instalados, de los pedidos
            if cmd[:2] == ["pacman", "-Si"]:
                return "Repository      : extra\nName            : picocom\nVersion         : 3.1-3\n"
            return ""
        with mock.patch.object(paquetes, "_ejecutar", side_effect=ejecutar):
            self.assertEqual(paquetes.estados(["pcsclite", "picocom", "autofirma"], PACMAN),
                             {"pcsclite": "installed", "picocom": "available", "autofirma": "missing"})

    def test_zypper(self):
        rpm = "pcsc-lite\npackage picocom is not installed\npackage autofirma is not installed\n"
        zypper = ("S  | Name      | Summary                                 | Type\n"      # la salida real de openSUSE
                  "---+-----------+-----------------------------------------+--------\n"
                  "   | picocom   | Minimal dumb-terminal emulation program | package\n")
        self.assertEqual(self.estados(ZYPPER, ["pcsc-lite", "picocom", "autofirma"], {"rpm": rpm, "zypper": zypper}),
                         {"pcsc-lite": "installed", "picocom": "available", "autofirma": "missing"})

    def test_sin_gestor_nada_esta_disponible(self):
        with mock.patch.object(paquetes, "gestor_actual", return_value=None):
            self.assertEqual(paquetes.estados(["picocom"]), {"picocom": "missing"})

    def test_un_nombre_raro_no_llega_al_comando(self):
        with mock.patch.object(paquetes, "_ejecutar") as ejecutar:
            self.assertEqual(paquetes.estados(["-o", "a b", "x;y"], APT), {})
            ejecutar.assert_not_called()

    def test_version(self):
        with mock.patch.object(paquetes, "_ejecutar", return_value="2.0.3-1\n"):
            self.assertEqual(paquetes.version("pcscd", APT), "2.0.3-1")
            self.assertEqual(paquetes.version("pcscd", DNF), "2.0.3-1")
        with mock.patch.object(paquetes, "_ejecutar", return_value="pcsclite 2.3.0-1\n"):
            self.assertEqual(paquetes.version("pcsclite", PACMAN), "2.3.0-1")
        with mock.patch.object(paquetes, "_ejecutar", return_value="package x is not installed"):
            self.assertEqual(paquetes.version("x", DNF), "")           # con espacios no es una versión
        self.assertEqual(paquetes.version("-x", APT), "")


class PruebasInstalar(unittest.TestCase):
    def test_la_orden_de_cada_gestor(self):
        self.assertEqual(paquetes.orden_instalar(["a", "b"], APT), ["apt-get", "install", "-y", "--", "a", "b"])
        self.assertEqual(paquetes.orden_instalar(["a"], DNF), ["dnf", "install", "-y", "a"])
        self.assertEqual(paquetes.orden_instalar(["a"], PACMAN), ["pacman", "-S", "--noconfirm", "--needed", "a"])
        self.assertEqual(paquetes.orden_instalar(["ModemManager"], ZYPPER),
                         ["zypper", "--non-interactive", "install", "ModemManager"])

    def test_nada_dudoso_llega_al_comando(self):
        for malo in (["; rm -rf /"], ["-y"], ["--installroot=/x"], ["a b"], ["../x"], [], [""], ["a", "-b"]):
            self.assertIsNone(paquetes.orden_instalar(malo, DNF), malo)

    def test_en_un_sistema_inmutable_no_se_ofrece(self):
        with tempfile.NamedTemporaryFile() as f, mock.patch.object(paquetes, "INMUTABLE", f.name):
            self.assertFalse(paquetes.se_puede_instalar(DNF))
            self.assertIsNone(paquetes.orden_instalar(["a"], DNF))
        self.assertTrue(paquetes.se_puede_instalar(DNF))

    def test_sin_gestor_no_se_ofrece(self):
        with mock.patch.object(paquetes, "gestor_actual", return_value=None):
            self.assertIsNone(paquetes.orden_instalar(["a"]))
            self.assertFalse(paquetes.se_puede_instalar())

    def test_el_texto_para_un_consejo_usa_los_nombres_de_la_distribucion(self):
        self.assertEqual(paquetes.texto_instalar(["adb"], APT), "sudo apt install adb")
        self.assertEqual(paquetes.texto_instalar(["adb"], DNF), "sudo dnf install android-tools")
        self.assertEqual(paquetes.texto_instalar(["adb"], PACMAN), "sudo pacman -S android-tools")
        self.assertEqual(paquetes.texto_instalar(["adb"], ZYPPER), "sudo zypper install android-tools")


if __name__ == "__main__":
    unittest.main()
