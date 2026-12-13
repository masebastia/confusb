# SPDX-License-Identifier: GPL-3.0-or-later
"""¿Corre confusb dentro de un sandbox de Flatpak? Y, si es así, dónde ve lo del sistema.

Un Flatpak ve el sistema por una ventana estrecha: sysfs (/sys/bus/usb, con los puertos y los datos de ACPI), /proc y
lo que se le conceda (la base de datos de udev, /usr del sistema en /run/host/usr…), pero no las órdenes del sistema
(udevadm, modprobe, systemctl, pkexec, el gestor de paquetes) ni las aplicaciones instaladas fuera. Lo que el resto del
programa hace distinto allí se decide con «en_flatpak()»; el programa es el mismo."""
from __future__ import annotations

import os

INFO = "/.flatpak-info"          # lo crea Flatpak en todo sandbox; la existencia de este archivo es la señal oficial
ANFITRION = "/run/host"          # donde Flatpak monta lo del sistema que se le concede (host-os, host-etc)


def en_flatpak() -> bool:
    return os.path.exists(INFO)


def usr_del_anfitrion() -> str | None:
    """El /usr del sistema, si el sandbox lo ve (permiso «host-os»)."""
    ruta = os.path.join(ANFITRION, "usr")
    return ruta if os.path.isdir(ruta) else None


def carpetas_de_aplicaciones() -> list[str]:
    """Las carpetas «share» con aplicaciones (.desktop) del sistema y del usuario que el sandbox ve además de las suyas:
    las del sistema (host-os), las de Flatpak que se concedan de solo lectura y las exportadas del usuario."""
    candidatas = [os.path.join(ANFITRION, "usr", "share"), os.path.join(ANFITRION, "user-share"),
                  "/var/lib/flatpak/exports/share", os.path.expanduser("~/.local/share/flatpak/exports/share")]
    return [c for c in candidatas if os.path.isdir(os.path.join(c, "applications"))]


def exports_de_flatpak() -> list[str]:
    """Las carpetas «share» donde Flatpak exporta las aplicaciones instaladas (del sistema y del usuario), si se ven."""
    candidatas = ["/var/lib/flatpak/exports/share", os.path.expanduser("~/.local/share/flatpak/exports/share")]
    return [c for c in candidatas if os.path.isdir(os.path.join(c, "applications"))]
