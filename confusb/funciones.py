# SPDX-License-Identifier: GPL-3.0-or-later
"""Lo que ofrece un dispositivo USB (o lo que lleva dentro un hub o una base de conexión): su red (Ethernet), sus salidas
de vídeo (HDMI, DisplayPort, VGA, DVI…), su audio y su almacenamiento, con el estado de cada cosa.

Todo sale de sysfs, sin permisos especiales: el kernel cuelga de la interfaz USB de cada dispositivo lo que crea
(«net», «drm», «sound»…). Lo que NO se puede saber desde USB:
  · las salidas de una base USB-C que usa DisplayPort por el propio cable: las lleva la tarjeta gráfica, no USB;
  · las de una base DisplayLink con el controlador de DisplayLink (evdi): las crea ese controlador, sin enlace al USB.
De esas se avisa en la ventana; aquí solo está lo que el kernel enlaza con el dispositivo.

Sin GTK: se prueba con un sysfs falso (ver tests/test_funciones.py).
"""
from __future__ import annotations

import glob
import os
import re
from dataclasses import dataclass, field

from . import almacenamiento, kb
from .i18n import N_, _
from .usbinfo import DeviceInfo, read

# Lo que no se puede ver desde USB: lo dice la ventana de escritorio en la tarjeta de un hub que lleva cosas dentro
NOTA_VIDEO = N_("The video outputs of a dock (HDMI, DisplayPort, VGA…) may not show up here: when they work through "
                "the USB-C cable the graphics card handles them, and the DisplayLink ones are created by their own "
                "driver. Look for them in Settings → Displays.")

# Los conectores de vídeo del kernel («HDMI-A», «DP»…) con el nombre que les da el usuario (son siglas: no se traducen)
CONECTORES = {"HDMI-A": "HDMI", "HDMI-B": "HDMI", "DP": "DisplayPort", "eDP": "eDP", "VGA": "VGA", "DVI-D": "DVI",
              "DVI-I": "DVI", "DVI-A": "DVI", "Composite": "Composite", "SVIDEO": "S-Video", "LVDS": "LVDS",
              "Component": "Component", "DSI": "DSI", "TV": "TV", "Virtual": "Virtual", "Writeback": "Writeback"}
_CONECTOR = re.compile(r"^card\d+-(?P<tipo>.+)-(?P<n>\d+)$")
_TARJETA = re.compile(r"^\s*(?P<n>\d+) \[[^\]]*\]:\s*\S+ - (?P<nombre>.*)$")


@dataclass
class Funcion:
    clave: str                    # red | video | audio | almacenamiento | controlador
    titulo: str                   # «Ethernet», «HDMI»…
    resumen: str                  # una línea: «Connected · 1 Gb/s»
    filas: list[tuple[str, str]] = field(default_factory=list)
    estado: str = ""              # texto fuente de resolver.STATUS_CLASS («Active driver», «No driver»…) o «»


def velocidad_red(mbps: int) -> str:
    """«100 Mb/s», «1 Gb/s», «2.5 Gb/s»."""
    if mbps < 1000:
        return f"{mbps} Mb/s"
    g = mbps / 1000
    return f"{g:g} Gb/s"


def _entero(texto: str | None) -> int:
    try:
        return int(texto or "")
    except ValueError:
        return 0


def _buscar(info: DeviceInfo, *partes: str) -> list[str]:
    """Las rutas ``<dispositivo>/<interfaz USB>/<partes>`` (por ejemplo ``net``, ``*`` para las interfaces de red)."""
    return sorted(glob.glob("/".join([glob.escape(info.syspath), "*:*", *partes])))


def _driver_de(ruta_interfaz: str) -> str:
    enlace = os.path.join(ruta_interfaz, "driver")
    return os.path.basename(os.path.realpath(enlace)) if os.path.islink(enlace) else ""


def _estado_driver(driver: str) -> str:
    return "User space" if driver == "usbfs" else ("Active driver" if driver else "No driver")


# ------------------------------------------------------------------------ red

def _redes(info: DeviceInfo) -> list[Funcion]:
    res = []
    for iface in _buscar(info, "net", "*"):
        interfaz_usb = os.path.dirname(os.path.dirname(iface))
        driver = _driver_de(interfaz_usb)
        inalambrica = os.path.isdir(f"{iface}/wireless") or os.path.isdir(f"{iface}/phy80211")
        velocidad = _entero(read(f"{iface}/speed"))
        arriba = read(f"{iface}/operstate") == "up"
        resumen = _("Connected") if arriba else _("Disconnected")
        if arriba and velocidad > 0:
            resumen += " · " + velocidad_red(velocidad)
        filas = [(_("Interface"), os.path.basename(iface))]
        if read(f"{iface}/address"):
            filas.append((_("MAC address"), read(f"{iface}/address")))
        if arriba and velocidad > 0:
            filas.append((_("Speed"), velocidad_red(velocidad)))
        filas.append((_("Driver"), driver or "—"))
        res.append(Funcion("red", "Wi-Fi" if inalambrica else "Ethernet", resumen, filas, _estado_driver(driver)))
    return res


# ----------------------------------------------------------------------- vídeo

def leer_edid(datos: bytes) -> tuple[str, str]:
    """(nombre del monitor, resolución «1920×1080») de un bloque EDID de 128 bytes o más; («», «») si no es válido.
    El nombre es el del descriptor «nombre del monitor» y, si no lo tiene, las tres letras del fabricante."""
    if len(datos) < 128 or datos[:8] != b"\x00\xff\xff\xff\xff\xff\xff\x00" or sum(datos[:128]) % 256:
        return "", ""
    fabricante = (datos[8] << 8) | datos[9]
    siglas = "".join(chr(((fabricante >> s) & 31) + 64) for s in (10, 5, 0))
    nombre, resolucion = "", ""
    for i in (54, 72, 90, 108):
        d = datos[i:i + 18]
        if d[:2] != b"\x00\x00":                       # un descriptor de imagen (el primero es la resolución preferida)
            if not resolucion:
                ancho = d[2] | ((d[4] & 0xF0) << 4)
                alto = d[5] | ((d[7] & 0xF0) << 4)
                if ancho and alto:
                    resolucion = f"{ancho}×{alto}"
        elif d[3] == 0xFC:                             # nombre del monitor
            nombre = d[5:18].split(b"\n")[0].decode("ascii", "replace").strip()
    return nombre or siglas, resolucion


def _salidas_de_video(info: DeviceInfo) -> list[Funcion]:
    res = []
    for conector in _buscar(info, "drm", "card*", "card*-*"):
        m = _CONECTOR.match(os.path.basename(conector))
        if not m:
            continue
        estado = read(f"{conector}/status")
        try:
            with open(f"{conector}/edid", "rb") as f:
                monitor, resolucion = leer_edid(f.read())
        except OSError:
            monitor = resolucion = ""
        modos = (read(f"{conector}/modes") or "").splitlines()
        if not resolucion and modos:
            resolucion = modos[0].replace("x", "×")
        conectado = estado == "connected"
        resumen = _("Connected") if conectado else _("Disconnected")
        if conectado and (monitor or resolucion):
            resumen += " · " + " · ".join(x for x in (monitor, resolucion) if x)
        filas = [(_("Connector"), f"{m['tipo']}-{m['n']}")]
        if conectado and monitor:
            filas.append((_("Monitor"), monitor))
        if conectado and resolucion:
            filas.append((_("Resolution"), resolucion))
        interfaz_usb = os.path.dirname(os.path.dirname(os.path.dirname(conector)))
        res.append(Funcion("video", CONECTORES.get(m["tipo"], m["tipo"]), resumen, filas,
                           _estado_driver(_driver_de(interfaz_usb))))
    return res


# ----------------------------------------------------------------------- audio

def _nombres_de_tarjetas(proc: str) -> dict[str, str]:
    """{«2»: «USB Audio Device»…}, de /proc/asound/cards."""
    texto = read(f"{proc}/asound/cards") or ""
    return {m["n"]: m["nombre"].strip() for m in map(_TARJETA.match, texto.splitlines()) if m}


def _audio(info: DeviceInfo, proc: str) -> list[Funcion]:
    res = []
    nombres = None
    for tarjeta in _buscar(info, "sound", "card*"):
        n = os.path.basename(tarjeta)[4:]
        if nombres is None:
            nombres = _nombres_de_tarjetas(proc)
        driver = _driver_de(os.path.dirname(os.path.dirname(tarjeta)))
        res.append(Funcion("audio", _("Audio"), nombres.get(n) or read(f"{tarjeta}/id") or f"card{n}",
                           [(_("Driver"), driver or "—")], _estado_driver(driver)))
    return res


# ------------------------------------------------------------- almacenamiento

def _almacenamiento(info: DeviceInfo) -> list[Funcion]:
    res = []
    for u in info.unidades:
        modelo = " ".join(x for x in (u.fabricante, u.modelo) if x).strip() or os.path.basename(u.ruta)
        tam = almacenamiento.formatear(u.tam) if u.tam else _("No media inserted")
        res.append(Funcion("almacenamiento", _("Storage"), f"{modelo} · {tam}",
                           [(_("Capacity"), tam), (_("Drive model"), modelo)], ""))
    return res


# ------------------------------------------- aparatos que necesitan otro controlador

def _controlador_especial(info: DeviceInfo) -> list[Funcion]:
    """Un aparato que el kernel no gobierna por sí solo: un adaptador de vídeo DisplayLink (se dice qué hace falta) o,
    dentro de un hub, cualquier otro cuyas interfaces no tengan módulo del kernel."""
    titulo = kb.CONTROLADOR_ESPECIAL.get(info.vid)
    if titulo:
        drivers = [d for d in info.drivers if d != "usbfs"] or info.drivers
        driver = drivers[0] if drivers else ""
        resumen = _("Driver: {driver}").format(driver=driver) if driver else _("Needs the DisplayLink driver")
        return [Funcion("controlador", _(titulo), resumen, [], _estado_driver(driver))]
    if info.removable == "fixed" and any(not i.driver and not i.modules and i.cls != 0x0B for i in info.interfaces):
        return [Funcion("controlador", info.title, _("Needs a driver that the kernel does not include"), [], "No driver")]
    return []


# ------------------------------------------------------------------------ API

def funciones_de(info: DeviceInfo, proc: str = "/proc") -> list[Funcion]:
    """Todo lo que ofrece el dispositivo, en este orden: red, vídeo, audio, almacenamiento y, si el kernel no lo gobierna,
    qué falta. Un hub no tiene funciones propias: las de lo que lleva dentro las suma ``jerarquia.completar``."""
    if info.is_hub:
        return []
    return [*_redes(info), *_salidas_de_video(info), *_audio(info, proc), *_almacenamiento(info),
            *_controlador_especial(info)]
