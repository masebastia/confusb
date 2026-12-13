# SPDX-License-Identifier: GPL-3.0-or-later
"""¿Qué puertos USB son conectores de verdad? Sin GTK.

El controlador USB declara todas las líneas que tiene, y el firmware suele marcarlas todas como «enchufables» aunque la
placa no las cablee a ningún conector (el chipset A320, por ejemplo, tiene 9 líneas USB 2 y una placa pequeña no
lleva tantos conectores). Desde sysfs no se puede distinguir un puerto que existe de otro que no, así que se averigua
mirando: si el usuario enchufa algo en cada conector que tiene, los puertos donde nunca aparece nada son los que no
existen.

`Deteccion` lleva la cuenta (la ventana la alimenta con lo que lee de «puertos.leer_puertos()» cada pocos
instantes): un puerto queda «visto» en cuanto tiene algo enchufado y así se queda aunque se desenchufe después, que es lo
que permite probar los conectores de uno en uno con un solo aparato. Lo que se marca como «no real» se guarda en los
ajustes (`puertos_no_reales`) con la clave estable de cada puerto (`Puerto.clave`).
"""
from __future__ import annotations

from typing import Iterable

from .puertos import Puerto

UNO_A_UNO = "uno_a_uno"      # un aparato, conector tras conector
TODOS = "todos"              # un aparato en cada conector libre, a la vez
MODOS = (UNO_A_UNO, TODOS)


def candidatos(puertos: list[Puerto]) -> list[Puerto]:
    """Los puertos que se pueden probar: los conectores del propio equipo (no los de un hub externo, que existen porque
    el hub los tiene) que no están cableados por dentro, y con clave para poder recordarlos."""
    return [p for p in puertos if p.clave and not p.externo and not p.interno]


class Deteccion:
    """Una prueba en marcha: qué puertos ya se ha visto que son reales y cuáles faltan por ver."""

    def __init__(self, puertos: list[Puerto], no_reales: Iterable[str] = ()):
        self.no_reales = frozenset(no_reales)
        self.puertos: dict[str, Puerto] = {p.clave: p for p in candidatos(puertos)}    # en orden
        self.vistos: dict[str, str] = {}              # clave → lo que había enchufado cuando se vio
        self.ultimo: Puerto | None = None             # el último que se ha visto durante la prueba
        self.actualizar(puertos)
        self.ultimo = None                            # lo que ya estaba enchufado al empezar no cuenta como «último»

    def actualizar(self, puertos: list[Puerto]) -> list[Puerto]:
        """Mira una lectura nueva de los puertos y devuelve los que se han visto ocupados por primera vez."""
        nuevos = []
        for p in puertos:
            if p.clave not in self.puertos:
                continue
            self.puertos[p.clave] = p                 # el último estado: lo que enseña la lista
            if p.ocupante and p.clave not in self.vistos:
                self.vistos[p.clave] = p.producto or p.ocupante
                nuevos.append(p)
        if nuevos:
            self.ultimo = nuevos[-1]
        return nuevos

    def lo_visto(self, p: Puerto) -> str:
        """Lo que había enchufado en el puerto cuando se vio («» si aún no se ha visto nada)."""
        return self.vistos.get(p.clave, "")

    @property
    def pendientes(self) -> list[Puerto]:
        """Los puertos en los que todavía no ha aparecido nada."""
        return [p for k, p in self.puertos.items() if k not in self.vistos]

    @property
    def hechos(self) -> int:
        return len(self.vistos)

    @property
    def total(self) -> int:
        return len(self.puertos)

    def resultado(self) -> frozenset[str]:
        """Los puertos que quedarían marcados como no reales: los que no se han visto ocupados. Los que se habían marcado
        antes y ahora se han visto con algo enchufado se desmarcan (es lo que pasa si se repite la prueba). Las
        marcas de puertos que ya no se leen (un controlador que no está) se conservan."""
        sin_ver = {p.clave for p in self.pendientes}
        ausentes = self.no_reales - set(self.puertos)
        return frozenset(sin_ver | ausentes)
