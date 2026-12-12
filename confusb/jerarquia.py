# SPDX-License-Identifier: GPL-3.0-or-later
"""El árbol de los dispositivos USB: qué hay enchufado en cada hub.

En sysfs un dispositivo es una carpeta dentro de la de su hub («…/usb1/1-2/1-2.3»), así que el árbol sale de las
rutas. Un hub USB 3 es, para el sistema, dos hubs: uno en el bus USB 2 y otro en el USB 3. Su puerto físico los
enlaza («peer», ver puertos.py) y aquí se juntan en uno, con lo que cuelga de las dos mitades.

Un hub que lleva cosas dentro (una base de conexión con Ethernet, salidas de vídeo, audio…) las tiene como
dispositivos que cuelgan de él y que el propio hub declara «fixed» (no se pueden quitar): son lo que el hub ofrece,
a diferencia de lo que el usuario enchufa en sus puertos.

Sin GTK: se prueba con un árbol de sysfs falso (ver tests/test_jerarquia.py).
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from typing import Callable, Iterator

from . import funciones, usbinfo
from .puertos import RAIZ, Puerto, _clave_natural
from .usbinfo import DeviceInfo


@dataclass
class Nodo:
    info: DeviceInfo
    hijos: list["Nodo"] = field(default_factory=list)
    gemelo: DeviceInfo | None = None      # la otra mitad de un hub USB 3 (el hub del bus USB 2)

    @property
    def integrado(self) -> bool:
        """¿Va dentro del hub (una base de conexión) y no enchufado por el usuario?"""
        return self.info.removable == "fixed"

    def total(self) -> int:
        """Cuántos dispositivos cuelgan de él, contando los de los hubs que cuelgan de él."""
        return sum(1 + h.total() for h in self.hijos)


def ramas(nodo: Nodo) -> Iterator[tuple[Nodo, str]]:
    """Los descendientes de un nodo, en orden, con las ramas que los unen a él: «├─ », «└─ », «│  └─ »…"""
    def bajar(n: Nodo, prefijo: str) -> Iterator[tuple[Nodo, str]]:
        for i, h in enumerate(n.hijos):
            ultimo = i == len(n.hijos) - 1
            yield h, prefijo + ("└─ " if ultimo else "├─ ")
            yield from bajar(h, prefijo + ("   " if ultimo else "│  "))
    yield from bajar(nodo, "")


def _numero_de_puerto(nombre: str) -> int:
    """El último número del nombre de un dispositivo: «1-2.3» es el puerto 3 de su hub."""
    n = re.split(r"[-.]", nombre)[-1]
    return int(n) if n.isdigit() else 0


def _orden(nodo: Nodo) -> tuple:
    nombre = os.path.basename(nodo.info.syspath)
    return _numero_de_puerto(nombre), _clave_natural(nombre)


def gemelos(puertos: list[Puerto]) -> dict[str, str]:
    """Las dos mitades de cada hub USB 3: dos hubs distintos en un mismo conector físico. {«1-2»: «2-1», «2-1»: «1-2»}."""
    res: dict[str, str] = {}
    for p in puertos:
        ocupantes = [e.ocupante for e in p.enlaces if e.ocupante]
        if len(ocupantes) == 2:
            res[ocupantes[0]], res[ocupantes[1]] = ocupantes[1], ocupantes[0]
    return res


def construir(infos: list[DeviceInfo], pares: dict[str, str] | None = None) -> list[Nodo]:
    """Los dispositivos de la lista como un árbol: los que no cuelgan de otro de la lista (los enchufados al equipo,
    pues los hubs raíz no van en ella) son las raíces. Las dos mitades de un hub USB 3 (``pares``, de ``gemelos()``)
    se juntan en un nodo, el del bus USB 3, que lleva lo que cuelga de las dos."""
    pares = pares or {}
    nodos = {i.syspath: Nodo(i) for i in infos}
    por_nombre = {os.path.basename(r): n for r, n in nodos.items()}
    redirige: dict[str, str] = {}              # ruta de la mitad que desaparece → ruta de la que queda
    for a, b in pares.items():
        na, nb = por_nombre.get(a), por_nombre.get(b)
        if (na is None or nb is None or not (na.info.is_hub and nb.info.is_hub)
                or _clave_natural(a) > _clave_natural(b)):
            continue
        principal, otro = (na, nb) if na.info.velocidad >= nb.info.velocidad else (nb, na)
        principal.gemelo = otro.info
        redirige[otro.info.syspath] = principal.info.syspath
        del nodos[otro.info.syspath]
    raices: list[Nodo] = []
    for ruta, nodo in nodos.items():
        padre = os.path.dirname(ruta)
        padre = redirige.get(padre, padre)
        (nodos[padre].hijos if padre in nodos else raices).append(nodo)
    for nodo in nodos.values():
        nodo.hijos.sort(key=_orden)
    raices.sort(key=_orden)
    return raices


def _hijos_directos(syspath: str) -> list[str]:
    """Los dispositivos USB que cuelgan directamente de otro (las carpetas con «idVendor» que tiene dentro)."""
    try:
        nombres = os.listdir(syspath)
    except OSError:
        return []
    return sorted((os.path.join(syspath, n) for n in nombres
                   if os.path.exists(os.path.join(syspath, n, "idVendor"))), key=lambda r: _clave_natural(r))


def _descendientes(syspath: str, recoger: Callable[[str], DeviceInfo]) -> list[DeviceInfo]:
    res: list[DeviceInfo] = []
    for ruta in _hijos_directos(syspath):
        res.append(recoger(ruta))
        res += _descendientes(ruta, recoger)
    return res


def completar(info: DeviceInfo, puertos: list[Puerto] | None = None, raiz: str = RAIZ,
              recoger: Callable[[str], DeviceInfo] | None = None) -> DeviceInfo:
    """Si es un hub, le pone lo que cuelga de él (``descendientes``) y las funciones de lo que lleva dentro. Para un hub
    USB 3 cuelga también lo de su otra mitad. Si no es un hub, le pone lo que ofrece él mismo. Lee sysfs de nuevo: se
    llama al abrir el detalle, no en cada lista."""
    if not info.is_hub:
        info.funciones = funciones.funciones_de(info)
        return info
    recoger = recoger or (lambda ruta: usbinfo.collect(ruta, with_lsusb=False))
    rutas = [info.syspath]
    otro = gemelos(puertos or []).get(os.path.basename(info.syspath))
    if otro and os.path.exists(os.path.join(raiz, otro)):
        info.gemelo = recoger(os.path.realpath(os.path.join(raiz, otro)))
        rutas.append(info.gemelo.syspath)
    info.descendientes = [d for r in rutas for d in _descendientes(r, recoger)]
    for d in info.descendientes:
        d.funciones = funciones.funciones_de(d)
    info.funciones = [f for d in integrados(info) for f in d.funciones]
    return info


def integrados(info: DeviceInfo) -> list[DeviceInfo]:
    """Lo que el hub lleva dentro: los dispositivos que cuelgan de él y de los que van dentro, hasta donde llega la cadena
    de «fixed». Lo que cuelga de un hub enchufado en un puerto es de ese otro hub."""
    base = {info.syspath} | ({info.gemelo.syspath} if info.gemelo else set())
    fijos = {d.syspath: d for d in info.descendientes if d.removable == "fixed"}
    res = []
    for ruta, d in fijos.items():
        padre = os.path.dirname(ruta)
        while padre in fijos:
            padre = os.path.dirname(padre)
        if padre in base:
            res.append(d)
    return res


def arbol_de(info: DeviceInfo) -> Nodo:
    """El hub (con su otra mitad, si la tiene) y todo lo que cuelga de él, como un árbol."""
    pares = {}
    if info.gemelo:
        pares = {os.path.basename(info.syspath): os.path.basename(info.gemelo.syspath),
                 os.path.basename(info.gemelo.syspath): os.path.basename(info.syspath)}
    todos = [info, *([info.gemelo] if info.gemelo else []), *info.descendientes]
    return next(n for n in construir(todos, pares) if n.info is info or n.gemelo is info)
