# SPDX-License-Identifier: GPL-3.0-or-later
"""Datos del equipo que se enseñan en la cabecera: si se ejecuta como administrador, el procesador y la RAM. Sin GTK.

Todo se lee de /proc (y, si hace falta, de lscpu), sin permisos especiales. Las funciones aceptan la ruta del archivo
para poder probarlas con datos de ejemplo."""
from __future__ import annotations

import glob
import os
import platform
import re
import subprocess

CPUINFO = "/proc/cpuinfo"
MEMINFO = "/proc/meminfo"

# Claves de /proc/cpuinfo con el nombre del procesador, de la más a la menos descriptiva: x86 («model name»), ARM de 32
# bits («Processor»), algunos SoC («Hardware», «cpu model»), POWER («cpu»)
_CLAVES_CPU = ("model name", "cpu model", "Model Name", "Processor", "Hardware", "cpu")


def es_administrador() -> bool:
    """¿Se ejecuta con permisos de administrador (root)?"""
    return os.geteuid() == 0


def pcsc_instalado(raiz: str = "/") -> bool:
    """¿Está la pila de lectores de tarjetas inteligentes (el demonio pcscd y el controlador libccid)? Es lo que hace
    de «controlador» de un lector CCID, que no usa ningún módulo del kernel."""
    def hay(*rutas: str) -> bool:
        return any(glob.glob(os.path.join(raiz, r.lstrip("/"))) for r in rutas)

    demonio = hay("/usr/sbin/pcscd", "/usr/bin/pcscd", "/sbin/pcscd", "/usr/local/sbin/pcscd")
    controlador = hay("/usr/lib/pcsc/drivers/ifd-ccid.bundle", "/usr/lib*/pcsc/drivers/ifd-ccid.bundle",
                      "/usr/lib/*/pcsc/drivers/ifd-ccid.bundle")
    return demonio and controlador


def _limpiar(nombre: str) -> str:
    """«Intel(R) Core(TM) i5-8250U CPU @ 1.60GHz» → «Intel Core i5-8250U CPU @ 1.60GHz»."""
    nombre = re.sub(r"\((?:R|TM|tm|r)\)", "", nombre)
    return re.sub(r"\s+", " ", nombre).strip()


def _de_lscpu() -> str:
    """El «Model name» de lscpu: en ARM, /proc/cpuinfo no trae el nombre del procesador, pero lscpu sí."""
    try:
        r = subprocess.run(["lscpu"], capture_output=True, text=True, timeout=3, env={**os.environ, "LC_ALL": "C"})
    except (OSError, subprocess.SubprocessError):
        return ""
    for linea in r.stdout.splitlines():
        clave, _, valor = linea.partition(":")
        if clave.strip() == "Model name" and valor.strip() not in ("", "-"):
            return valor.strip()
    return ""


def procesador(ruta: str = CPUINFO) -> str:
    """El nombre del procesador («AMD Ryzen 7 5700G with Radeon Graphics»), o «» si no se puede saber."""
    valores: dict[str, str] = {}
    try:
        with open(ruta, encoding="utf-8", errors="replace") as f:
            for linea in f:
                clave, sep, valor = linea.partition(":")
                if sep and valor.strip():
                    valores.setdefault(clave.strip(), valor.strip())   # el primer núcleo basta: todos suelen ser iguales
    except OSError:
        pass
    for clave in _CLAVES_CPU:
        if valores.get(clave):
            return _limpiar(valores[clave])
    return _limpiar(_de_lscpu() or platform.processor() or platform.machine())


def memoria(ruta: str = MEMINFO) -> tuple[int, int]:
    """(usada, total) de la RAM, en bytes; (0, 0) si no se puede leer. «Usada» es el total menos lo disponible, que
    es lo que cuentan free y los monitores del sistema (la caché de disco no cuenta como usada)."""
    datos: dict[str, int] = {}
    try:
        with open(ruta, encoding="utf-8", errors="replace") as f:
            for linea in f:
                clave, _sep, resto = linea.partition(":")
                trozos = resto.split()
                if trozos and trozos[0].isdigit():
                    datos[clave.strip()] = int(trozos[0]) * 1024        # /proc/meminfo da kB
    except OSError:
        return 0, 0
    total = datos.get("MemTotal", 0)
    if total <= 0:
        return 0, 0
    if "MemAvailable" in datos:
        libre = datos["MemAvailable"]
    else:                                   # kernels muy antiguos: lo libre más lo que se puede recuperar
        libre = datos.get("MemFree", 0) + datos.get("Buffers", 0) + datos.get("Cached", 0)
    return max(0, min(total, total - libre)), total
