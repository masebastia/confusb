# SPDX-License-Identifier: GPL-3.0-or-later
"""Vigila las conexiones y desconexiones USB mirando /sys/bus/usb/devices cada cierto tiempo.

Lo normal es escuchar los eventos del kernel con GUdev (app.py y servicio.py), pero esos eventos llegan por un socket
netlink que un sandbox de Flatpak sin red no recibe: el sandbox tiene su propio espacio de red y udev los reparte en el
del sistema. En vez de pedir acceso a la red solo para eso (un permiso que el usuario vería y que confusb no necesita),
dentro de Flatpak se compara la lista de dispositivos cada pocos segundos: unas decenas de entradas de sysfs."""
from __future__ import annotations

from dataclasses import dataclass

from . import udevdb, usbinfo

INTERVALO_S = 2


@dataclass(frozen=True)
class Cambio:
    accion: str          # "add" | "remove"
    ruta: str            # ruta sysfs del dispositivo
    vid: str             # fabricante (4 cifras hexadecimales), para ignorar los concentradores del equipo
    nombre: str          # cómo se llamaba (si ya no está, no se podría saber)


def _nombre(ruta: str) -> str:
    props = udevdb.propiedades(ruta)
    return (props.get("ID_MODEL_FROM_DATABASE") or props.get("ID_MODEL") or usbinfo.read(ruta + "/product") or "")


class Vigilante:
    def __init__(self, listar=usbinfo.list_usb_devices):
        self._listar = listar
        self._vistos: dict[str, tuple[str, str]] = {}      # ruta → (vid, nombre)
        self._vistos = self._instantanea()

    def _instantanea(self) -> dict[str, tuple[str, str]]:
        ahora: dict[str, tuple[str, str]] = {}
        for ruta in self._listar():
            vid, nombre = self._vistos.get(ruta) or ((usbinfo.read(ruta + "/idVendor") or "").lower(), "")
            if not nombre:       # al enchufarlo udev aún no lo ha reconocido: se vuelve a intentar en la siguiente pasada
                nombre = _nombre(ruta)
            ahora[ruta] = (vid, nombre)
        return ahora

    def sondear(self) -> list[Cambio]:
        """Lo que ha cambiado desde la pasada anterior: primero las desconexiones y luego las conexiones."""
        ahora = self._instantanea()
        cambios = [Cambio("remove", r, *self._vistos[r]) for r in self._vistos if r not in ahora]
        cambios += [Cambio("add", r, *ahora[r]) for r in ahora if r not in self._vistos]
        self._vistos = ahora
        return cambios
