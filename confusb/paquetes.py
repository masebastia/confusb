# SPDX-License-Identifier: GPL-3.0-or-later
"""El gestor de paquetes de la distribución: ver si un paquete está instalado o se puede instalar, y cómo instalarlo.
Sin GTK.

confusb sabe de paquetes por sus nombres de Debian (kb.py), que es la distribución en la que se desarrolla. Aquí se traducen
a los de la distribución del usuario (`nativos`) y se habla con su gestor: apt (Debian, Ubuntu, Mint…), dnf (Fedora, RHEL y
derivadas), pacman (Arch, Manjaro…) o zypper (openSUSE). Si no se reconoce ninguno, no se ofrece instalar nada: el resto de
confusb no depende de la distribución.

Se averigua por /etc/os-release (ID e ID_LIKE) y, si dice algo desconocido, por el ejecutable que haya. La variable
CONFUSB_GESTOR (apt, dnf, pacman, zypper o «ninguno») lo fuerza, para quien use una derivada rara y para las pruebas."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from typing import Callable

OS_RELEASE = "/etc/os-release"
INMUTABLE = "/run/ostree-booted"            # Silverblue, Kinoite, Bazzite…: los paquetes del sistema no se instalan en caliente
ENV = {**os.environ, "LC_ALL": "C"}         # las salidas de los gestores salen traducidas: se leen en su forma original
NOMBRE_VALIDO = re.compile(r"^[A-Za-z0-9][A-Za-z0-9+._@-]*$")     # un nombre de paquete: nunca empieza por «-» ni lleva espacios


@dataclass(frozen=True)
class Gestor:
    clave: str          # apt | dnf | pacman | zypper
    familia: str        # debian | fedora | arch | suse: de qué familia son los nombres de sus paquetes
    ejecutable: str     # el programa que lo delata


APT = Gestor("apt", "debian", "apt-get")
DNF = Gestor("dnf", "fedora", "dnf")
PACMAN = Gestor("pacman", "arch", "pacman")
ZYPPER = Gestor("zypper", "suse", "zypper")
GESTORES = {g.clave: g for g in (APT, DNF, PACMAN, ZYPPER)}

# ID o ID_LIKE de /etc/os-release → gestor
POR_ID = {"debian": APT, "ubuntu": APT, "fedora": DNF, "rhel": DNF, "centos": DNF, "arch": PACMAN,
          "suse": ZYPPER, "opensuse": ZYPPER, "opensuse-leap": ZYPPER, "opensuse-tumbleweed": ZYPPER, "sles": ZYPPER}


def _ids(ruta: str) -> list[str]:
    """ID y luego los de ID_LIKE de /etc/os-release (en minúsculas); vacío si no se puede leer."""
    valores: dict[str, str] = {}
    try:
        with open(ruta, encoding="utf-8") as f:
            for linea in f:
                clave, _s, valor = linea.strip().partition("=")
                if clave in ("ID", "ID_LIKE"):
                    valores[clave] = valor.strip("\"'").lower()
    except OSError:
        return []
    return [*valores.get("ID", "").split(), *valores.get("ID_LIKE", "").split()]


def detectar(ruta: str = OS_RELEASE, hay: Callable[[str], str | None] = shutil.which,
             forzado: str | None = None) -> Gestor | None:
    """El gestor de paquetes de esta distribución, o None si no se reconoce."""
    if forzado is None:
        forzado = os.environ.get("CONFUSB_GESTOR", "").strip().lower()
    if forzado:
        return GESTORES.get(forzado)                    # «ninguno» (o lo que no sea un gestor): no hay
    for ident in _ids(ruta):
        g = POR_ID.get(ident)
        if g and hay(g.ejecutable):
            return g
    for g in (APT, DNF, ZYPPER, PACMAN):                # una derivada que no dice de quién es: por lo que tiene instalado
        if hay(g.ejecutable):
            return g
    return None


def gestor_actual() -> Gestor | None:
    return detectar()


def se_puede_instalar(gestor: Gestor | None = None) -> bool:
    """¿Puede confusb ofrecer instalar paquetes? No en un sistema inmutable (se instalan de otra manera) ni sin gestor."""
    gestor = gestor or gestor_actual()
    return gestor is not None and not os.path.exists(INMUTABLE)


# ------------------------------------------------------------------ nombres

# Cómo se llama en cada familia lo que kb.py nombra con su nombre de Debian. Una familia que no sale: se llama igual.
# Una lista vacía: ahí no existe un paquete aparte (viene dentro de otro) y no se ofrece.
# Salen de los repositorios de Fedora (rawhide), Arch (core y extra) y openSUSE (Tumbleweed), comparados con los de Debian 13
# por Repology, no de haber instalado nada en esas distribuciones; un paquete que esa distribución no tenga (los de AUR, por
# ejemplo) se enseña como «Not in the repositories», que es verdad.
EQUIVALENTES: dict[str, dict[str, list[str]]] = {
    "adb": {"fedora": ["android-tools"], "arch": ["android-tools"], "suse": ["android-tools"]},
    "firmware-atheros": {"fedora": ["atheros-firmware"], "arch": ["linux-firmware-atheros"],
                         "suse": ["kernel-firmware-atheros"]},
    "firmware-misc-nonfree": {"fedora": ["mediatek-firmware", "mt7xxx-firmware"], "arch": ["linux-firmware-mediatek"],
                              "suse": ["kernel-firmware-mediatek"]},
    "firmware-realtek": {"fedora": ["realtek-firmware"], "arch": ["linux-firmware-realtek"],
                         "suse": ["kernel-firmware-realtek"]},
    "gnome-snapshot": {"fedora": ["snapshot"], "arch": ["snapshot"], "suse": ["snapshot"]},
    "gphoto2": {"suse": ["gphoto"]},
    "gvfs-backends": {"fedora": ["gvfs-mtp"], "arch": ["gvfs-mtp"]},      # lo que se usa de él: acceso MTP a los teléfonos
    "hplip-gui": {"arch": ["hplip"], "suse": ["hplip"]},
    "evdi-dkms": {"suse": ["evdi-kmp-default"]},
    "libccid": {"fedora": ["pcsc-lite-ccid"], "arch": ["ccid"], "suse": ["pcsc-ccid"]},
    "libimobiledevice-utils": {"arch": ["libimobiledevice"], "suse": ["imobiledevice-tools"]},
    "libpam-u2f": {"fedora": ["pam-u2f"], "arch": ["pam-u2f"], "suse": ["pam_u2f"]},
    "modemmanager": {"fedora": ["ModemManager"], "suse": ["ModemManager"]},
    "openrazer-meta": {"arch": ["openrazer-daemon", "openrazer-driver-dkms"]},
    "opensc-pkcs11": {"fedora": [], "arch": [], "suse": []},               # el módulo PKCS#11 viene dentro de opensc
    "pcscd": {"fedora": ["pcsc-lite"], "arch": ["pcsclite"], "suse": ["pcsc-lite"]},
    "printer-driver-escpr": {"fedora": ["epson-inkjet-printer-escpr"], "arch": ["epson-inkjet-printer-escpr"],
                             "suse": ["epson-inkjet-printer-escpr"]},
    "printer-driver-gutenprint": {"fedora": ["gutenprint-cups"], "arch": ["gutenprint"], "suse": ["gutenprint"]},
    "sane-utils": {"fedora": ["sane-backends"], "arch": ["sane"], "suse": ["sane-backends"]},
    "stlink-tools": {"fedora": ["stlink"], "arch": ["stlink"], "suse": ["stlink"]},
    "yubikey-personalization": {"fedora": ["ykpers"], "suse": ["ykpers"]},
}


def nativos(nombre: str, gestor: Gestor | None = None) -> list[str]:
    """Los paquetes de esta distribución que hacen lo que el paquete de Debian `nombre`."""
    gestor = gestor or gestor_actual()
    if gestor is None or gestor.familia == "debian":
        return [nombre]
    return list(EQUIVALENTES.get(nombre, {}).get(gestor.familia, [nombre]))


# ------------------------------------------------------------------- estados

def _ejecutar(cmd: list[str], plazo: float = 20) -> str:
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=plazo, env=ENV)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return r.stdout


def _estados_apt(nombres: list[str]) -> dict[str, str]:
    estados = {p: "missing" for p in nombres}
    if not shutil.which("apt-cache"):
        return estados
    salida = _ejecutar(["apt-cache", "policy", *nombres], 15)
    actual = inst = cand = None

    def cerrar():
        if actual is None:
            return
        if inst and inst != "(none)":
            estados[actual] = "installed"
        elif cand and cand != "(none)":
            estados[actual] = "available"

    for linea in salida.splitlines():
        if linea and not linea.startswith(" ") and linea.endswith(":"):
            cerrar()
            actual, inst, cand = linea[:-1], None, None
        elif linea.strip().startswith("Installed:"):
            inst = linea.split(":", 1)[1].strip()
        elif linea.strip().startswith("Candidate:"):
            cand = linea.split(":", 1)[1].strip()
    cerrar()
    return estados


def _instalados_rpm(nombres: list[str]) -> set[str]:
    """Los instalados, según rpm: por cada nombre imprime el nombre, o «package X is not installed»."""
    if not shutil.which("rpm"):
        return set()
    salida = _ejecutar(["rpm", "-q", "--qf", "%{NAME}\\n", *nombres], 15)
    return {l.strip() for l in salida.splitlines() if l.strip() in nombres}


def _en_repositorios(gestor: Gestor, nombres: list[str]) -> set[str] | None:
    """Los nombres que ofrecen los repositorios (con lo que el equipo ya tiene descargado: no se refresca nada), o None si no
    se ha podido saber."""
    if gestor is DNF:
        salida = _ejecutar(["dnf", "-q", "--cacheonly", "repoquery", "--available", "--queryformat", "%{name}\\n", *nombres])
        encontrados = {l.strip() for l in salida.splitlines()}
    elif gestor is ZYPPER:
        salida = _ejecutar(["zypper", "--non-interactive", "--no-refresh", "-q", "search", "-x", "-t", "package", *nombres])
        encontrados = set()
        for linea in salida.splitlines():
            columnas = [c.strip() for c in linea.split("|")]       # «S | Name | Summary | Type»
            if len(columnas) >= 4 and columnas[1] in nombres and columnas[-1] == "package":
                encontrados.add(columnas[1])
    elif gestor is PACMAN:
        salida = _ejecutar(["pacman", "-Si", *nombres])
        encontrados = set(re.findall(r"^Name\s*:\s*(\S+)", salida, flags=re.M))
    else:
        return None
    return encontrados & set(nombres) or None           # nada encontrado: lo normal es que no se haya podido preguntar


def _estados_otros(gestor: Gestor, nombres: list[str]) -> dict[str, str]:
    if gestor is PACMAN:
        instalados = {l.strip() for l in _ejecutar(["pacman", "-Qq", *nombres], 15).splitlines()} & set(nombres)
    else:
        instalados = _instalados_rpm(nombres)
    pendientes = [n for n in nombres if n not in instalados]
    ofrecidos = _en_repositorios(gestor, pendientes) if pendientes else set()
    estados = {}
    for n in nombres:
        if n in instalados:
            estados[n] = "installed"
        elif ofrecidos is None or n in ofrecidos:       # si no se pudo preguntar, se deja intentarlo: el gestor dirá si falta
            estados[n] = "available"
        else:
            estados[n] = "missing"
    return estados


def estados(nombres: list[str], gestor: Gestor | None = None) -> dict[str, str]:
    """«installed», «available» (no instalado pero en los repositorios) o «missing» de cada paquete, con los nombres de esta
    distribución, en una sola consulta."""
    gestor = gestor or gestor_actual()
    nombres = [n for n in nombres if NOMBRE_VALIDO.match(n)]
    if not nombres or gestor is None:
        return {n: "missing" for n in nombres}
    if gestor is APT:
        return _estados_apt(nombres)
    return _estados_otros(gestor, nombres)


def version(nombre: str, gestor: Gestor | None = None) -> str:
    """La versión instalada de un paquete, o «» si no lo está."""
    gestor = gestor or gestor_actual()
    if gestor is None or not NOMBRE_VALIDO.match(nombre):
        return ""
    if gestor is APT:
        salida = _ejecutar(["dpkg-query", "-W", "-f=${Version}", nombre], 5).strip()
    elif gestor is PACMAN:
        partes = _ejecutar(["pacman", "-Q", nombre], 5).split()
        salida = partes[1] if len(partes) == 2 and partes[0] == nombre else ""
    else:
        salida = _ejecutar(["rpm", "-q", "--qf", "%{VERSION}-%{RELEASE}", nombre], 5).strip()
    return salida if salida and " " not in salida else ""


# ----------------------------------------------------------------- instalar

ORDENES = {
    "apt": ["apt-get", "install", "-y", "--"],
    "dnf": ["dnf", "install", "-y"],
    "pacman": ["pacman", "-S", "--noconfirm", "--needed"],
    "zypper": ["zypper", "--non-interactive", "install"],
}
TEXTO = {"apt": "sudo apt install", "dnf": "sudo dnf install", "pacman": "sudo pacman -S", "zypper": "sudo zypper install"}


def orden_instalar(nombres: list[str], gestor: Gestor | None = None) -> list[str] | None:
    """El comando (sin el permiso de administrador, que se pide aparte) que instala esos paquetes; None si no se puede
    ofrecer o algún nombre no es de fiar."""
    gestor = gestor or gestor_actual()
    if not se_puede_instalar(gestor) or not nombres or not all(NOMBRE_VALIDO.match(n) for n in nombres):
        return None
    return [*ORDENES[gestor.clave], *nombres]


def texto_instalar(nombres_debian: list[str], gestor: Gestor | None = None) -> str:
    """La orden, para enseñarla en un consejo («sudo dnf install android-tools»). Sin gestor reconocido, la de Debian."""
    gestor = gestor or gestor_actual() or APT
    return f"{TEXTO[gestor.clave]} " + " ".join(n for p in nombres_debian for n in nativos(p, gestor))
