# SPDX-License-Identifier: GPL-3.0-or-later
"""Las aplicaciones relacionadas con un dispositivo: las que ya están instaladas en el equipo y sirven para usarlo y, si no
hay ninguna, las que ofrece «Software» (el centro de software del sistema).

Se decide por lo que el dispositivo ES (una cámara web, un lector de tarjetas, una unidad…) y nunca por las palabras de su
nombre: buscar «web» por «HD Web Camera» traía paquetes que no tenían nada que ver. Para cada función (kb.APLICACIONES) hay
una lista de aplicaciones que se sabe que sirven y, además, las palabras clave que una aplicación instalada declara en su
propio «.desktop» («webcam», «smartcard»…).

No depende de ninguna distribución: las aplicaciones instaladas se leen de las entradas de escritorio (.desktop) del
sistema, de Flatpak y de Snap, y lo disponible, de AppStream (el catálogo que usan GNOME Software y KDE Discover). Sin GTK.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
from dataclasses import dataclass

from . import i18n, kb, sandbox
from .usbinfo import DeviceInfo

MAX_SUGERENCIAS = 3                    # lo más adecuado, no una lista
_CLASE_HID, _PROTO_TECLADO, _PROTO_RATON = 0x03, 1, 2


# ---------------------------------------------------------- qué es el dispositivo

def perfiles_de(info: DeviceInfo) -> list[str]:
    """Las funciones del dispositivo que tienen aplicaciones asociadas (claves de kb.APLICACIONES), por orden. Un hub no
    tiene ninguna: lo que lleva dentro, sí, y se resuelve aparte. Lo de una cámara web (micrófono incluido) es de la cámara."""
    if info.is_hub:
        return []
    clases = info.classes
    nombre = f"{info.product} {info.vendor}".lower()
    perfiles = []
    for clave, perfil in kb.APLICACIONES.items():
        if perfil["clases"] & clases:
            perfiles.append(clave)
    if "webcam" in perfiles and "audio" in perfiles:
        perfiles.remove("audio")
    # el nombre manda sobre las interfaces: un ratón de juegos suele llevar también una interfaz de teclado (las macros)
    es_raton, es_teclado = bool(re.search(r"mouse|ratón|raton", nombre)), bool(re.search(r"keyboard|teclado", nombre))
    hay_teclado = any(i.cls == _CLASE_HID and i.proto == _PROTO_TECLADO for i in info.interfaces)
    hay_raton = any(i.cls == _CLASE_HID and i.proto == _PROTO_RATON for i in info.interfaces)
    if es_teclado or (hay_teclado and not es_raton):
        perfiles.append("teclado")
    if es_raton or (hay_raton and not es_teclado):
        perfiles.append("raton")
    return perfiles


# --------------------------------------------------------- lo que hay instalado

@dataclass
class Entrada:
    """Una aplicación instalada, según su entrada de escritorio."""
    id: str                      # «org.gnome.Snapshot» (el nombre del .desktop sin la extensión)
    nombre: str
    ruta: str
    comentario: str = ""
    palabras: frozenset = frozenset()       # las «Keywords» en todos los idiomas, en minúsculas
    categorias: frozenset = frozenset()
    oculta: bool = False                    # NoDisplay: no sale en los menús (los paneles de Configuración, por ejemplo)
    exec: str = ""


def _idiomas() -> list[str]:
    """Los sufijos de idioma que se prueban en «Name[xx]», del más concreto al más general."""
    candidatos = []
    for fuente in (os.environ.get("LANGUAGE", "").split(":")[0], os.environ.get("LC_MESSAGES", ""),
                   os.environ.get("LANG", ""), i18n.activo()):
        base = re.split(r"[.@]", fuente)[0]
        for c in (base, base.split("_")[0]):
            if c and c not in candidatos and c not in ("C", "POSIX"):
                candidatos.append(c)
    activo = i18n.activo()
    if activo in candidatos:                 # el idioma que se ha elegido en confusb manda sobre el del sistema
        candidatos.remove(activo)
    return [activo, *candidatos]


def _lista(valor: str) -> list[str]:
    return [p.strip() for p in re.split(r"(?<!\\);", valor) if p.strip()]


def leer_entrada(ruta: str, idiomas: list[str] | None = None) -> Entrada | None:
    """Lee un .desktop. None si no es una aplicación, está borrada (Hidden) o no es para el escritorio actual."""
    idiomas = idiomas if idiomas is not None else _idiomas()
    try:
        with open(ruta, encoding="utf-8", errors="replace") as f:
            lineas = f.read().splitlines()
    except OSError:
        return None
    datos: dict[str, str] = {}
    dentro = False
    for linea in lineas:
        linea = linea.strip()
        if linea.startswith("["):
            if dentro:
                break                           # acabó la sección [Desktop Entry]
            dentro = linea == "[Desktop Entry]"
        elif dentro and "=" in linea and not linea.startswith("#"):
            clave, valor = linea.split("=", 1)
            datos[clave.strip()] = valor.strip()
    if datos.get("Type", "Application") != "Application" or datos.get("Hidden", "").lower() == "true":
        return None
    escritorios = {d for d in os.environ.get("XDG_CURRENT_DESKTOP", "").split(":") if d}
    solo, no = set(_lista(datos.get("OnlyShowIn", ""))), set(_lista(datos.get("NotShowIn", "")))
    if (solo and escritorios and not solo & escritorios) or (no and no & escritorios):
        return None

    def traducido(clave: str) -> str:
        for idioma in idiomas:
            if f"{clave}[{idioma}]" in datos:
                return datos[f"{clave}[{idioma}]"]
        return datos.get(clave, "")

    palabras = set()
    for clave, valor in datos.items():
        if clave == "Keywords" or clave.startswith("Keywords["):
            palabras.update(p.lower() for p in _lista(valor))
    nombre = traducido("Name")
    if not nombre:
        return None
    ident = os.path.basename(ruta)
    ident = ident[:-8] if ident.endswith(".desktop") else ident
    return Entrada(ident, nombre, ruta, traducido("Comment") or traducido("GenericName"), frozenset(palabras),
                   frozenset(_lista(datos.get("Categories", ""))), datos.get("NoDisplay", "").lower() == "true",
                   datos.get("Exec", ""))


def carpetas_de_aplicaciones() -> list[str]:
    """Donde están los .desktop: las del usuario, las del sistema, y las de Flatpak y Snap."""
    datos_usuario = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    sistema = (os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":")
    bases = [datos_usuario, *sistema, os.path.expanduser("~/.local/share/flatpak/exports/share"),
             "/var/lib/flatpak/exports/share", "/var/lib/snapd/desktop"]
    if sandbox.en_flatpak():                # lo que el sistema tiene instalado, visto desde el sandbox
        bases += sandbox.carpetas_de_aplicaciones()
    salida: list[str] = []
    for base in bases:
        carpeta = os.path.join(base, "applications")
        if carpeta not in salida and os.path.isdir(carpeta):
            salida.append(carpeta)
    return salida


def instaladas(carpetas: list[str] | None = None) -> dict[str, Entrada]:
    """Las aplicaciones instaladas por su id. Si una está en varias carpetas, vale la primera (la del usuario manda)."""
    idiomas = _idiomas()
    salida: dict[str, Entrada] = {}
    for carpeta in carpetas if carpetas is not None else carpetas_de_aplicaciones():
        try:
            nombres = sorted(os.listdir(carpeta))
        except OSError:
            continue
        for fichero in nombres:
            if fichero.endswith(".desktop"):
                ident = fichero[:-8]
                if ident not in salida and (e := leer_entrada(os.path.join(carpeta, fichero), idiomas)) is not None:
                    salida[ident] = e
    return salida


def _conocida(c) -> tuple[str, str]:
    """(id, VID al que se limita o «») de una entrada de «conocidas»: un id suelto o {«id», «vid»}."""
    return (c, "") if isinstance(c, str) else (c["id"], c.get("vid", ""))


def relacionadas(perfil: dict, entradas: dict[str, Entrada], vid: str = "") -> list[Entrada]:
    """Las aplicaciones instaladas que sirven para esa función: primero las que se sabe que sirven (en el orden de la
    lista; también si no salen en los menús, como los paneles de Configuración) y luego las que dicen en sus palabras clave
    que son para esto. Nada por parecerse en el nombre."""
    salida: dict[str, Entrada] = {}
    for c in perfil["conocidas"]:
        ident, solo_vid = _conocida(c)
        if (not solo_vid or solo_vid == vid) and ident in entradas:
            salida.setdefault(ident, entradas[ident])
    palabras = set(perfil.get("palabras", ()))
    if palabras:
        for e in sorted(entradas.values(), key=lambda e: e.nombre.lower()):
            if not e.oculta and "Settings" not in e.categorias and palabras & e.palabras:
                salida.setdefault(e.id, e)
    return list(salida.values())


# ---------------------------------------------------------- lo que ofrece Software

@dataclass
class Candidata:
    """Una aplicación que Software puede instalar."""
    id: str                      # el id de AppStream, con el que se abre su ficha
    nombre: str
    resumen: str = ""


def _componente(ident: str, entorno: dict | None = None) -> Candidata | None:
    """La aplicación de escritorio que AppStream conoce con ese id, o None. AppStream es el catálogo que comparten GNOME Software
    y KDE Discover, venga de donde venga la aplicación (repositorios de la distribución, Flathub…): no depende de apt ni de dnf."""
    for intento in (ident, ident + ".desktop"):
        try:
            r = subprocess.run(["appstreamcli", "get", intento], capture_output=True, text=True, timeout=20,
                               env=entorno if entorno is not None else os.environ)
        except (OSError, subprocess.TimeoutExpired):
            return None
        if r.returncode != 0:
            continue
        # «Identifier: org.gnome.Snapshot [desktop-application]», luego el nombre y el resumen (la etiqueta sale en el
        # idioma del usuario, pero el orden es fijo: por eso se lee por posición)
        lineas = r.stdout.splitlines()
        m = re.match(r"^[^:]+:\s*(\S+)\s+\[([a-z-]+)\]\s*$", lineas[0]) if lineas else None
        if not m or m.group(2) != "desktop-application":
            continue
        valores = [l.split(":", 1)[1].strip() for l in lineas[1:3] if ":" in l]
        return Candidata(m.group(1), valores[0] if valores else m.group(1), valores[1] if len(valores) > 1 else "")
    return None


def sugerencias(perfil: dict, vid: str = "", instaladas_: dict[str, Entrada] | None = None) -> list[Candidata]:
    """Las aplicaciones más adecuadas para la función que Software puede instalar (las de siempre, comprobadas contra el
    catálogo del equipo: no se ofrece lo que esta distribución no tiene). Solo las que valen para cualquier dispositivo de
    esa función: lo que es de un fabricante concreto no se sugiere."""
    if not perfil.get("sugerir", True) or not shutil.which("appstreamcli"):
        return []
    salida: list[Candidata] = []
    for c in perfil["conocidas"]:
        ident, solo_vid = _conocida(c)
        if solo_vid or (instaladas_ and ident in instaladas_):
            continue
        cand = _componente(ident)
        if cand and cand.id not in {s.id for s in salida}:
            salida.append(cand)
            if len(salida) == MAX_SUGERENCIAS:
                break
    return salida


def centro_de_software() -> str | None:
    """El centro de software del sistema, si se sabe abrir con una búsqueda: «gnome-software»."""
    return "gnome-software" if shutil.which("gnome-software") else None


def abrir_ficha(ident: str) -> list[str] | None:
    """La orden que abre la ficha de una aplicación en el centro de software (cualquiera que registre «appstream:»)."""
    if centro_de_software():
        return ["gnome-software", f"--details={ident}"]
    if shutil.which("xdg-open"):
        return ["xdg-open", f"appstream://{ident}"]
    return None


def abrir_busqueda(texto: str) -> list[str] | None:
    centro = centro_de_software()
    return [centro, f"--search={texto}"] if centro else None


def abrir_entrada(entrada: Entrada) -> list[str] | None:
    """La orden que abre una aplicación instalada (por su .desktop: lleva sus argumentos, su icono y su entorno)."""
    return ["gio", "launch", entrada.ruta] if shutil.which("gio") else None
