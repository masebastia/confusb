# SPDX-License-Identifier: GPL-3.0-or-later
"""Cuántos datos mueve cada dispositivo USB, en tiempo real. Sin GTK.

Sin permisos especiales (usbmon necesita root) se mide lo que el kernel deja leer, de lo más a lo menos preciso:

  bytes reales, con su dirección   discos (/sys/class/block/X/stat), adaptadores de red
                                   (/sys/class/net/X/statistics) y Bluetooth (contadores del HCI);
  bytes nominales de un flujo      audio: mientras un flujo está en marcha, su caudal (frecuencia × canales × bytes);
  actividad sin bytes              el contador de URB de cada dispositivo (/sys/…/urbnum): ratones, teclados,
                                   cámaras… Dice cuánto trabaja, no cuántos bytes ni hacia dónde.

La dirección es la del equipo: «salida» va del equipo al dispositivo y «entrada» del dispositivo al equipo.
"""
from __future__ import annotations

import fcntl
import glob
import os
import re
import socket
import struct
import time
from dataclasses import dataclass, field

from .usbinfo import DeviceInfo, read

SECTOR = 512
BYTES_POR_MUESTRA = {"S8": 1, "U8": 1, "S16_LE": 2, "S16_BE": 2, "S24_LE": 4, "S24_3LE": 3, "S32_LE": 4, "FLOAT_LE": 4}


@dataclass
class Lectura:
    """Contadores acumulados (None = no se sabe) y caudales nominales (bytes/s) de los flujos en marcha."""
    entrada: int | None = None
    salida: int | None = None
    urbs: int | None = None
    nominal_entrada: float = 0.0
    nominal_salida: float = 0.0


@dataclass
class Tasa:
    entrada: float = 0.0        # bytes/s del dispositivo al equipo
    salida: float = 0.0         # bytes/s del equipo al dispositivo
    urbs: float = 0.0           # peticiones/s (siempre disponible)
    con_bytes: bool = False     # ¿entrada/salida son bytes (reales o nominales) o solo hay actividad?

    @property
    def activa(self) -> bool:
        return self.entrada > 0 or self.salida > 0 or self.urbs > 0


# ----------------------------------------------------------------- fuentes
def _entero(texto: str | None) -> int | None:
    return int(texto) if texto and texto.strip().isdigit() else None


def disco(nombre: str) -> tuple[int, int] | None:
    """(bytes leídos, bytes escritos) de un disco, de /sys/class/block/NOMBRE/stat."""
    campos = (read(f"/sys/class/block/{nombre}/stat") or "").split()
    if len(campos) < 7:
        return None
    return int(campos[2]) * SECTOR, int(campos[6]) * SECTOR


def red(iface: str) -> tuple[int, int] | None:
    """(bytes recibidos, bytes enviados) de un adaptador de red."""
    rx = _entero(read(f"/sys/class/net/{iface}/statistics/rx_bytes"))
    tx = _entero(read(f"/sys/class/net/{iface}/statistics/tx_bytes"))
    return (rx, tx) if rx is not None and tx is not None else None


def bluetooth(dev_id: int) -> tuple[int, int] | None:
    """(bytes recibidos, bytes enviados) de un adaptador Bluetooth: los contadores de HCIGETDEVINFO, el mismo
    dato que muestra «hciconfig» y que se puede leer sin permisos."""
    try:
        s = socket.socket(31, socket.SOCK_RAW, 1)               # AF_BLUETOOTH, BTPROTO_HCI
    except OSError:
        return None
    try:
        info = fcntl.ioctl(s, 0x800448D3, struct.pack("H", dev_id) + b"\0" * 90)     # HCIGETDEVINFO
        return struct.unpack_from("I I", info, 84)              # hci_dev_stats.byte_rx, byte_tx
    except OSError:
        return None
    finally:
        s.close()


def caudal_audio(estado: str, parametros: str) -> float:
    """Bytes/s de un flujo de audio en marcha, de /proc/asound/…/status y hw_params (0 si no está en marcha)."""
    if not re.match(r"state:\s*RUNNING", estado):
        return 0.0
    f = re.search(r"format:\s*(\S+)", parametros)
    c = re.search(r"channels:\s*(\d+)", parametros)
    r = re.search(r"rate:\s*(\d+)", parametros)
    if not (f and c and r):
        return 0.0
    return float(int(r.group(1)) * int(c.group(1)) * BYTES_POR_MUESTRA.get(f.group(1), 2))


def leer(info: DeviceInfo) -> Lectura:
    """Todo lo medible de un dispositivo en este instante."""
    lec = Lectura(urbs=_entero(read(f"{info.syspath}/urbnum")))
    entrada = salida = None

    def sumar(par):
        nonlocal entrada, salida
        if par:
            entrada, salida = (entrada or 0) + par[0], (salida or 0) + par[1]

    for _s, nodo in info.nodes:
        if _s == "block":
            nombre = os.path.basename(nodo)
            if os.path.exists(f"/sys/class/block/{nombre}") and not os.path.exists(f"/sys/class/block/{nombre}/partition"):
                sumar(disco(nombre))
    for ruta in glob.glob(glob.escape(info.syspath) + "/*/net/*"):
        sumar(red(os.path.basename(ruta)))
    for ruta in glob.glob(glob.escape(info.syspath) + "/*/bluetooth/hci*"):
        m = re.search(r"hci(\d+)$", ruta)
        if m:
            sumar(bluetooth(int(m.group(1))))
    lec.entrada, lec.salida = entrada, salida
    for ruta in glob.glob(glob.escape(info.syspath) + "/*/sound/card*"):
        tarjeta = os.path.basename(ruta)[4:]
        for sub in glob.glob(f"/proc/asound/card{tarjeta}/pcm*/sub0"):
            caudal = caudal_audio(read(f"{sub}/status") or "", read(f"{sub}/hw_params") or "")
            if os.path.basename(os.path.dirname(sub)).endswith("p"):
                lec.nominal_salida += caudal              # reproducción: del equipo al dispositivo
            else:
                lec.nominal_entrada += caudal             # captura: del dispositivo al equipo
    return lec


# ------------------------------------------------------------------- tasas
@dataclass
class Seguimiento:
    """Convierte las lecturas sucesivas de cada dispositivo en caudales."""
    leer: object = leer
    reloj: object = time.monotonic
    _previo: dict = field(default_factory=dict)

    def actualizar(self, infos: list[DeviceInfo]) -> dict[str, Tasa]:
        ahora = self.reloj()
        tasas: dict[str, Tasa] = {}
        vistos = set()
        for info in infos:
            vistos.add(info.syspath)
            lec = self.leer(info)
            t = Tasa(entrada=lec.nominal_entrada, salida=lec.nominal_salida, con_bytes=bool(lec.nominal_entrada or lec.nominal_salida))
            previo = self._previo.get(info.syspath)
            if previo:
                dt = max(1e-3, ahora - previo[0])
                p = previo[1]
                if lec.entrada is not None and p.entrada is not None:
                    t.entrada += max(0, lec.entrada - p.entrada) / dt
                    t.con_bytes = True
                if lec.salida is not None and p.salida is not None:
                    t.salida += max(0, lec.salida - p.salida) / dt
                    t.con_bytes = True
                if lec.urbs is not None and p.urbs is not None:
                    t.urbs = max(0, lec.urbs - p.urbs) / dt
            self._previo[info.syspath] = (ahora, lec)
            tasas[info.syspath] = t
        for k in set(self._previo) - vistos:                  # dispositivos que se han ido
            del self._previo[k]
        return tasas


# --------------------------------------------------------------- para dibujar
def particulas_por_segundo(bytes_ps: float) -> float:
    """Cuántas partículas por segundo se dibujan para un caudal: logarítmico, para que se vean tanto 1 KB/s como
    100 MB/s (de 1 a unas 12 por segundo; 0 si no hay caudal)."""
    if bytes_ps < 1:
        return 0.0
    import math
    return min(12.0, max(1.0, 1.5 * (math.log10(bytes_ps) - 1)))


def particulas_por_peticion(urbs_ps: float) -> float:
    if urbs_ps <= 0:
        return 0.0
    import math
    return min(10.0, 1.0 + 3.0 * math.log10(1 + urbs_ps) / 2)


def bezier(p0, p1, p2, p3, t: float) -> tuple[float, float]:
    """Punto de una curva de Bézier cúbica."""
    u = 1 - t
    return tuple(u**3 * a + 3 * u * u * t * b + 3 * u * t * t * c + t**3 * d for a, b, c, d in zip(p0, p1, p2, p3))
