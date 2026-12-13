# SPDX-License-Identifier: GPL-3.0-or-later
"""Qué módulos del kernel atienden un dispositivo, leyendo «modules.alias» sin «modprobe».

«modprobe --resolve-alias usb:v046DpC31Cd…» busca el alias del dispositivo en /lib/modules/VERSIÓN/modules.alias, un
archivo de texto con líneas «alias PATRÓN módulo» (el patrón lleva comodines de shell). Dentro de un sandbox de Flatpak
no hay «modprobe», pero ese archivo se ve en /run/host/usr si se concede «host-os» de solo lectura."""
from __future__ import annotations

import fnmatch
import os
from functools import lru_cache

from . import sandbox


def archivo_de_alias(version: str | None = None) -> str | None:
    version = version or os.uname().release
    carpetas = ["/lib/modules", "/usr/lib/modules"]
    if (usr := sandbox.usr_del_anfitrion()):
        carpetas.append(os.path.join(usr, "lib", "modules"))
    for carpeta in carpetas:
        ruta = os.path.join(carpeta, version, "modules.alias")
        if os.path.isfile(ruta):
            return ruta
    return None


@lru_cache(maxsize=1)
def _tabla(ruta: str) -> tuple[tuple[str, str], ...]:
    entradas = []
    try:
        with open(ruta, encoding="utf-8", errors="replace") as f:
            for linea in f:
                trozos = linea.split()
                if len(trozos) == 3 and trozos[0] == "alias":
                    entradas.append((trozos[1], trozos[2]))
    except OSError:
        return ()
    return tuple(entradas)


def resolver(modalias: str | None, ruta: str | None = None) -> list[str]:
    """Los módulos que declaran atender ese alias («usb:v…», «pci:v…»), sin repetir y en el orden del archivo."""
    ruta = ruta or archivo_de_alias()
    if not modalias or not ruta:
        return []
    bus = modalias.split(":", 1)[0] + ":"
    encontrados = [m for patron, m in _tabla(ruta) if patron.startswith(bus) and fnmatch.fnmatchcase(modalias, patron)]
    return list(dict.fromkeys(encontrados))
