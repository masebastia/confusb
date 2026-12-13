# SPDX-License-Identifier: GPL-3.0-or-later
"""El icono (un emoji) de cada dispositivo. Sin GTK: lo usan la ventana y la interfaz web, para que se vean igual."""
from __future__ import annotations

from . import kb, sondas
from .usbinfo import DeviceInfo


def emoji_de(info: DeviceInfo) -> str:
    n = f"{info.product} {info.vendor}".lower()
    c = info.classes
    if "mouse" in n or "ratón" in n:
        return "🖱️"
    if "keyboard" in n or "teclado" in n:
        return "⌨️"
    if sondas.es_mtp(info) or sondas.tiene_adb(info):      # teléfonos y tabletas (MTP o ADB)
        return "📱"
    for clase, e in ((0x0B, "💳"), (0x0E, "📷"), (0x08, "💾"), (0x07, "🖨️"), (0xE0, "📶"), (0x01, "🔊"),
                     (0x09, "🔀"), (0x03, "🕹️")):
        if clase in c:
            return e
    if info.vid in kb.CONTROLADOR_ESPECIAL or any(f.clave == "video" for f in info.funciones):
        return "🖥️"
    if any(f.clave == "red" for f in info.funciones):
        return "🌐"
    return "🔌"
