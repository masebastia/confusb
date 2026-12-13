# SPDX-License-Identifier: GPL-3.0-or-later
"""Las propiedades de udev de un dispositivo leídas sin «udevadm».

«udevadm info -q property -p RUTA» junta tres cosas: lo que el kernel dice del dispositivo (el archivo «uevent» de sysfs),
algunos datos derivados de la ruta y lo que udev ha averiguado al reconocerlo (nombre del fabricante y del modelo según
hwdb, número de serie, etiquetas…), que guarda en /run/udev/data. Dentro de un sandbox de Flatpak no hay «udevadm», pero
esa carpeta se puede conceder de solo lectura, y su formato es de texto: una línea «E:CLAVE=valor» por propiedad.
Esto da el mismo resultado sin llamar a nada."""
from __future__ import annotations

import os

BASE = "/run/udev/data"
SYS = "/sys"


def _leer(ruta: str) -> str | None:
    try:
        with open(ruta, encoding="utf-8", errors="replace") as f:
            return f.read().strip()
    except OSError:
        return None


def archivo_de(syspath: str) -> str:
    """El archivo de la base de datos de udev de ese dispositivo: «c189:2» (por su número de dispositivo, si tiene nodo
    en /dev), «b8:1» (si es de bloques) o «+usb:1-9:1.0» (subsistema y nombre, si no)."""
    real = os.path.realpath(syspath)
    sub = os.path.basename(os.path.realpath(os.path.join(real, "subsystem")))
    dev = _leer(os.path.join(real, "dev"))
    if dev:
        return os.path.join(BASE, ("b" if sub == "block" else "c") + dev)
    return os.path.join(BASE, f"+{sub}:{os.path.basename(real)}")


def propiedades(syspath: str) -> dict[str, str]:
    """Las propiedades de udev del dispositivo, como «udevadm info -q property» (vacío si el dispositivo no existe)."""
    real = os.path.realpath(syspath)
    texto = _leer(os.path.join(real, "uevent"))
    if texto is None:
        return {}
    props: dict[str, str] = {"DEVPATH": real[len(SYS):] if real.startswith(SYS + "/") else real}
    for linea in texto.splitlines():
        clave, igual, valor = linea.partition("=")
        if not igual:
            continue
        if clave == "DEVNAME" and not valor.startswith("/"):
            valor = "/dev/" + valor
        props[clave] = valor
    sub = os.path.basename(os.path.realpath(os.path.join(real, "subsystem")))
    if sub and sub != "subsystem":
        props["SUBSYSTEM"] = sub
    etiquetas: list[str] = []
    actuales: list[str] = []
    enlaces: list[str] = []
    for linea in (_leer(archivo_de(real)) or "").splitlines():
        if linea.startswith("E:") and "=" in linea:
            clave, _igual, valor = linea[2:].partition("=")
            props[clave] = valor
        elif linea.startswith("I:") and linea[2:].isdigit():
            props["USEC_INITIALIZED"] = linea[2:]
        elif linea.startswith("G:"):
            etiquetas.append(linea[2:])
        elif linea.startswith("Q:"):
            actuales.append(linea[2:])
        elif linea.startswith("S:"):
            enlaces.append("/dev/" + linea[2:])
    if enlaces:
        props["DEVLINKS"] = " ".join(enlaces)
    if etiquetas:
        props["TAGS"] = ":" + ":".join(etiquetas) + ":"
    if actuales:
        props["CURRENT_TAGS"] = ":" + ":".join(actuales) + ":"
    return props
