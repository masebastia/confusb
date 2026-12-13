# SPDX-License-Identifier: GPL-3.0-or-later
"""Los puertos USB del equipo: cuáles están libres, de qué tipo son y qué dispositivos podrían ir mejor conectados.

Todo sale de sysfs (/sys/bus/usb/devices), sin permisos especiales. Cada hub (el del equipo y los externos) tiene un
directorio por puerto con «connect_type» (si es un puerto de enchufar, uno cableado por dentro o uno sin usar),
«peer» (el puerto USB 2 y el USB 3 de un mismo conector físico son dos puertos de sysfs enlazados), «device»
(el dispositivo que hay enchufado, si lo hay) y, a veces, «physical_location» (en qué panel está).

Lo que NO se sabe sin permisos de administrador es la forma del conector (A, C…): el tipo es la velocidad que admite.
Tampoco se puede leer el descriptor BOS del dispositivo, que diría si es USB 3 de verdad; por eso los consejos
parten de pistas (versión 2.10 en el descriptor, el nombre…) y se dicen con la cautela debida.

Sin GTK: se prueba con un árbol de sysfs falso (ver tests/test_puertos.py).
"""
from __future__ import annotations

import dataclasses
import glob
import json
import os
import re
from dataclasses import dataclass, field

from .i18n import N_, _
from .usbinfo import DeviceInfo, read

RAIZ = "/sys/bus/usb/devices"

# Palabras de «physical_location» (el firmware describe dónde está el puerto): se traducen al mostrarlas
LUGARES = {
    "back": N_("Rear"), "front": N_("Front"), "top": N_("Top"), "bottom": N_("Bottom"),
    "left": N_("Left"), "right": N_("Right"),
}
POSICIONES = {"left": N_("Left"), "right": N_("Right"), "upper": N_("Upper"), "lower": N_("Lower")}

# Pistas de que un aparato es USB 3 aunque ahora funcione a velocidad USB 2
_PISTAS_USB3 = re.compile(r"usb ?3|usb-3|super ?speed|\b3\.[012]\b|\bgen ?[12]\b", re.IGNORECASE)
_HUB_EXTERNO = re.compile(r"^\d+-\d+(\.\d+)*$")
_ROOT = re.compile(r"^usb\d+$")
_PUERTO = re.compile(r"^(?P<hub>.+)-port(?P<n>\d+)$")


def _numero(texto: str | None, defecto: float = 0.0) -> float:
    try:
        return float((texto or "").strip())
    except ValueError:
        return defecto


def nombre_velocidad(mbps: float) -> str:
    """«USB 2.0 · 480 Mb/s»: la generación de USB y la velocidad, para una velocidad en Mb/s."""
    if mbps >= 20000:
        return "USB 3.2 · 20 Gb/s"
    if mbps >= 10000:
        return "USB 3.1 · 10 Gb/s"
    if mbps >= 5000:
        return "USB 3.0 · 5 Gb/s"
    if mbps >= 480:
        return "USB 2.0 · 480 Mb/s"
    if mbps >= 12:
        return "USB 1.1 · 12 Mb/s"
    return "USB 1.0 · 1.5 Mb/s"


def generacion(mbps: float) -> str:
    """Solo «USB 3.0», «USB 2.0»…: el tipo de un puerto."""
    return nombre_velocidad(mbps).split(" · ")[0]


# --------------------------------------------------------------------- puertos

@dataclass
class Enlace:
    """Un puerto de sysfs: cada conector físico con USB 3 tiene dos (el USB 2 y el USB 3), enlazados entre sí."""
    nombre: str                  # «usb1-port5»
    velocidad_max: float         # Mb/s que admite (la del hub al que pertenece)
    ocupante: str = ""           # «1-5»: el dispositivo enchufado, o «» si está libre
    velocidad: float = 0.0       # Mb/s a los que funciona el ocupante
    producto: str = ""           # su nombre según el descriptor, por si no hay otro


@dataclass
class Puerto:
    hub: str                     # «usb1» (el del equipo) o «1-3» (un hub externo)
    numero: int
    conexion: str                # hotplug / hardwired / unknown
    enlaces: list[Enlace]
    lugar: tuple[str, ...] = ()  # palabras de LUGARES / POSICIONES (vacío si el firmware no lo dice)
    nombre_hub: str = ""         # el nombre del hub, si es externo
    clave: str = ""              # «0000:02:00.0#4»: el controlador y el puerto, igual de un arranque a otro (solo en el equipo);
                                 # con una «s» al final si es un puerto solo USB 3 (sin pareja USB 2), para no confundirlo con el USB 2 del mismo número
    fisico: bool = True          # ¿hay un conector de verdad en la placa? El equipo no lo sabe: se da por cierto si el puerto ha tenido algo enchufado (ver «ajustar»)

    @property
    def velocidad_max(self) -> float:
        return max(e.velocidad_max for e in self.enlaces)

    @property
    def es_usb3(self) -> bool:
        return self.velocidad_max >= 5000

    @property
    def tipo(self) -> str:
        return generacion(self.velocidad_max)

    @property
    def velocidad_texto(self) -> str:
        return nombre_velocidad(self.velocidad_max).split(" · ")[1]

    @property
    def interno(self) -> bool:
        """Un puerto cableado por dentro (una cámara o un Bluetooth integrados): no se puede usar para enchufar."""
        return self.conexion == "hardwired"

    @property
    def externo(self) -> bool:
        return bool(_HUB_EXTERNO.match(self.hub))

    @property
    def ocupante(self) -> str:
        return next((e.ocupante for e in self.enlaces if e.ocupante), "")

    @property
    def producto(self) -> str:
        return next((e.producto for e in self.enlaces if e.ocupante), "")

    @property
    def velocidad(self) -> float:
        return next((e.velocidad for e in self.enlaces if e.ocupante), 0.0)

    @property
    def usable(self) -> bool:
        """Un conector de verdad que se puede usar: ni cableado por dentro ni marcado por el usuario como no físico."""
        return self.fisico and not self.interno

    @property
    def libre(self) -> bool:
        return not self.ocupante and self.usable

    @property
    def ubicacion(self) -> str:
        """Dónde está, como dice el firmware («Back · left»), o «» si no lo dice."""
        return " · ".join(_(p) for p in self.lugar)

    @property
    def bus_y_numero(self) -> str:
        bus = self.hub[3:] if _ROOT.match(self.hub) else self.hub
        return _("Bus {bus}, port {n}").format(bus=bus, n=self.numero)

    @property
    def etiqueta(self) -> str:
        """Cómo llamarlo: su ubicación si se sabe y, si no, el bus y el número de puerto."""
        return self.ubicacion or self.bus_y_numero

    @property
    def nombre_completo(self) -> str:
        """La ubicación y, entre paréntesis, el bus y el puerto (dos puertos pueden decir «detrás, a la izquierda»)."""
        return f"{self.ubicacion} ({self.bus_y_numero})" if self.ubicacion else self.bus_y_numero

    @property
    def identificador(self) -> str:
        return self.enlaces[0].nombre


def _clave_natural(nombre: str) -> list:
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", nombre)]


def _lugar(base: str) -> tuple[str, str, str]:
    return tuple(read(f"{base}/physical_location/{k}") or "" for k in ("panel", "horizontal_position",
                                                                          "vertical_position"))  # type: ignore


def _palabras(lugar: tuple[str, str, str]) -> tuple[str, ...]:
    panel, horizontal, vertical = lugar
    partes = []
    if panel in LUGARES:
        partes.append(LUGARES[panel])
    if horizontal in POSICIONES:
        partes.append(POSICIONES[horizontal])
    if vertical in ("upper", "lower"):
        partes.append(POSICIONES[vertical])
    return tuple(partes)


def _destino(ruta: str) -> str:
    """El nombre al que apunta un enlace simbólico de sysfs («../../1-5» → «1-5»), o «» si no existe."""
    try:
        return os.path.basename(os.readlink(ruta))
    except OSError:
        return ""


def _controlador(raiz: str, hub: str) -> str:
    """El controlador al que pertenece un hub raíz («0000:02:00.0»): su dirección PCI no cambia aunque cambie el número
    de bus («usb1»), que depende del orden en que el sistema los reconoce."""
    try:
        return os.path.basename(os.path.dirname(os.path.realpath(f"{raiz}/{hub}")))
    except OSError:
        return ""


def _hubs(raiz: str) -> list[str]:
    try:
        nombres = os.listdir(raiz)
    except OSError:
        return []
    hubs = [n for n in nombres if (_ROOT.match(n) or _HUB_EXTERNO.match(n))
            and _numero(read(f"{raiz}/{n}/maxchild")) > 0]
    return sorted(hubs, key=_clave_natural)


def leer_puertos(raiz: str = RAIZ) -> list[Puerto]:
    """Los conectores físicos del equipo y de los hubs externos, en orden. Los puertos USB 2 y USB 3 de un mismo
    conector se juntan en uno (por «peer»); los que no se usan («not used») no aparecen."""
    crudos: dict[str, dict] = {}
    raices = {h for h in _hubs(raiz) if _ROOT.match(h)}
    for hub in _hubs(raiz):
        velocidad_hub = _numero(read(f"{raiz}/{hub}/speed"))
        for ruta in glob.glob(f"{glob.escape(raiz)}/{glob.escape(hub)}/*:1.0/{glob.escape(hub)}-port*"):
            m = _PUERTO.match(os.path.basename(ruta))
            if not m or m["hub"] != hub:
                continue
            ocupante = _destino(f"{ruta}/device")
            crudos[os.path.basename(ruta)] = {
                "hub": hub, "n": int(m["n"]), "conexion": read(f"{ruta}/connect_type") or "unknown",
                "peer": _destino(f"{ruta}/peer"), "lugar": _lugar(ruta), "velocidad_hub": velocidad_hub,
                "ocupante": ocupante, "velocidad": _numero(read(f"{raiz}/{ocupante}/speed")) if ocupante else 0.0,
                "producto": (read(f"{raiz}/{ocupante}/product") or "") if ocupante else "",
            }
    # una sola pasada por conector: el puerto y su pareja
    vistos: set[str] = set()
    grupos: list[list[str]] = []
    for nombre in sorted(crudos, key=lambda n: (crudos[n]["hub"] not in raices, _clave_natural(n))):   # primero los del equipo
        if nombre in vistos:
            continue
        pareja = crudos[nombre]["peer"]
        miembros = [nombre] + ([pareja] if pareja in crudos and pareja not in vistos else [])
        vistos.update(miembros)
        grupos.append(miembros)

    lugares_de_hub: dict[str, set] = {}      # ubicaciones distintas por hub: si todas son iguales no informan
    for c in crudos.values():
        lugares_de_hub.setdefault(c["hub"], set()).add(c["lugar"])

    puertos = []
    for miembros in grupos:
        datos = sorted((crudos[m] for m in miembros), key=lambda c: c["velocidad_hub"])
        if all(c["conexion"] == "not used" for c in datos):
            continue
        base = datos[0]
        conexion = "hardwired" if any(c["conexion"] == "hardwired" for c in datos) else base["conexion"]
        enlaces = [Enlace(nombre=m, velocidad_max=crudos[m]["velocidad_hub"], ocupante=crudos[m]["ocupante"],
                          velocidad=crudos[m]["velocidad"], producto=crudos[m]["producto"])
                   for m in sorted(miembros, key=lambda m: crudos[m]["velocidad_hub"])]
        informa = len(lugares_de_hub[base["hub"]]) > 1
        controlador = _controlador(raiz, base["hub"]) if base["hub"] in raices else ""
        puertos.append(Puerto(
            hub=base["hub"], numero=base["n"], conexion=conexion, enlaces=enlaces,
            lugar=_palabras(base["lugar"]) if informa else (),
            nombre_hub=(read(f"{raiz}/{base['hub']}/product") or "") if _HUB_EXTERNO.match(base["hub"]) else "",
            clave=f"{controlador}#{base['n']}{'s' if base['velocidad_hub'] >= 5000 else ''}" if controlador else ""))
    return puertos


# ------------------------------------------- lo que se sabe de los puertos del usuario
LUGARES_USUARIO = ("front", "back")       # dónde puede decir el usuario que está un puerto (palabras de LUGARES)
_MAX_PUERTOS = 256                        # cuántos puertos se guardan como mucho (un fichero raro no crece sin límite)


def lugar_elegido(p: Puerto) -> str:
    """Dónde está el puerto, para el desplegable «Ubicación»: «front» o «back» si lleva esa palabra (la del usuario o la
    del firmware) y «» si no se sabe o es otra («arriba», «a la izquierda»…)."""
    for clave in LUGARES_USUARIO:
        if LUGARES[clave] in p.lugar:
            return clave
    return ""


def leer_datos(ruta: str) -> dict:
    """Lo que se sabe de los puertos, tal como está ahora en su fichero (``puertos.json``), ya limpio. Quien lo escribe puede
    ser otro proceso, así que no se guarda en memoria. Sin fichero o con un fichero roto, nada."""
    try:
        with open(ruta, encoding="utf-8") as f:
            return limpiar(json.load(f))
    except (OSError, ValueError):
        return {}


def escribir_datos(ruta: str, datos: dict) -> bool:
    """Guarda los datos de los puertos entero y de golpe (se escribe aparte y se renombra: nadie lee un fichero a medias).
    ``False`` si no se ha podido; lo aprendido vale entonces para esta sesión."""
    try:
        os.makedirs(os.path.dirname(ruta), exist_ok=True)
        temporal = f"{ruta}.{os.getpid()}.tmp"
        with open(temporal, "w", encoding="utf-8") as f:
            json.dump(datos, f, indent=2)
        os.replace(temporal, ruta)
        return True
    except OSError:
        return False


def es_editable(p: Puerto) -> bool:
    """¿Se puede saber si ha sido usado y dónde está? Los conectores del propio equipo (los de un hub externo existen
    porque el hub los tiene) que no están cableados por dentro."""
    return bool(p.clave) and not p.externo and not p.interno


def editables(puertos: list[Puerto]) -> list[Puerto]:
    return [p for p in puertos if es_editable(p)]


def limpiar(datos) -> dict:
    """Solo lo válido de lo que haya en el fichero de los puertos: claves razonables con «fisico» (que se ha visto algo
    enchufado: solo se guarda el sí) y/o «lugar» conocido. Lo demás se tira, también un «no» de versiones anteriores, en
    las que el usuario podía quitar un puerto: ahora lo que se ha usado es físico y no hay nada que decir en contra."""
    salida: dict = {}
    if not isinstance(datos, dict):
        return salida
    for clave, d in list(datos.items())[:_MAX_PUERTOS]:
        if not isinstance(clave, str) or not 0 < len(clave) <= 120 or not isinstance(d, dict):
            continue
        limpio = {}
        if d.get("fisico") is True:
            limpio["fisico"] = True
        if d.get("lugar") in LUGARES_USUARIO:
            limpio["lugar"] = d["lugar"]
        if limpio:
            salida[clave] = limpio
    return salida


def ajustar(puertos: list[Puerto], datos: dict) -> list[Puerto]:
    """Los puertos con lo que se sabe de ellos (clave → {«fisico», «lugar»}): si uno es un conector de verdad y dónde está.
    Todos siguen en la lista, pero los que no son físicos no se cuentan como libres ni se ofrecen en los consejos. Un
    puerto es físico si ha tenido algo enchufado, ahora o antes (el equipo declara líneas USB que no llevan conector, y
    solo se ve cuáles son usándolas); uno que no se ha usado nunca no se da por físico. La ubicación del usuario
    sustituye a la del firmware."""
    salida = []
    for p in puertos:
        if not es_editable(p):
            salida.append(p)
            continue
        d = datos.get(p.clave)
        d = d if isinstance(d, dict) else {}
        cambios: dict = {"fisico": bool(p.ocupante) or d.get("fisico") is True}
        if d.get("lugar") in LUGARES_USUARIO:
            cambios["lugar"] = (LUGARES[d["lugar"]],)        # las palabras de LUGARES (se traducen al mostrarlas)
        salida.append(dataclasses.replace(p, **cambios))
    return salida


def situar(datos: dict, clave: str, lugar: str) -> dict:
    """Los datos con la ubicación de un puerto («front», «back» o «» para dejarla sin indicar), en un diccionario nuevo (el
    que se guarda)."""
    nuevos = {k: dict(v) for k, v in datos.items() if isinstance(v, dict)}
    d = nuevos.setdefault(clave, {})
    if lugar in LUGARES_USUARIO:
        d["lugar"] = lugar
    else:
        d.pop("lugar", None)
    if not d:
        del nuevos[clave]
    return nuevos


def aprender(puertos: list[Puerto], datos: dict) -> dict:
    """Los datos con los puertos donde se ve un dispositivo dados por físicos: lo que se usa es un conector de verdad, y lo
    seguirá siendo cuando se desenchufe. Es el mismo diccionario si no hay nada que aprender."""
    for p in editables(puertos):
        if p.ocupante and (datos.get(p.clave) or {}).get("fisico") is not True:
            datos = {**datos, p.clave: {**(datos.get(p.clave) or {}), "fisico": True}}
    return datos


@dataclass
class Resumen:
    total: int = 0
    libres: int = 0
    libres_usb3: int = 0
    total_usb3: int = 0


def resumir(puertos: list[Puerto]) -> Resumen:
    """Cuántos puertos de enchufar hay, cuántos están libres y cuántos de ellos son USB 3."""
    r = Resumen()
    for p in puertos:
        if not p.usable:
            continue
        r.total += 1
        r.total_usb3 += p.es_usb3
        if p.libre:
            r.libres += 1
            r.libres_usb3 += p.es_usb3
    return r


# --------------------------------------------------------------------- consejos

@dataclass
class Mejora:
    syspath: str       # el dispositivo que podría ir mejor
    titulo: str        # su nombre
    texto: str         # qué pasa y qué se puede probar


def por_ocupante(puertos: list[Puerto]) -> dict[str, Puerto]:
    return {e.ocupante: p for p in puertos for e in p.enlaces if e.ocupante}


def _lista(puertos: list[Puerto]) -> str:
    return "; ".join(p.nombre_completo for p in puertos)


def parece_usb3(info: DeviceInfo) -> bool:
    """¿Hay indicios de que el aparato es USB 3? Un USB 3 enchufado a un puerto USB 2 funciona a velocidad USB 2 pero
    declara la versión 2.10 (la que lleva el descriptor BOS), o lo dice su nombre. No es una prueba: una pista."""
    return info.usb_version == "2.10" or bool(_PISTAS_USB3.search(f"{info.vendor} {info.product}"))


def mejoras(dispositivos: list[DeviceInfo], puertos: list[Puerto]) -> list[Mejora]:
    """Los dispositivos que podrían ir mejor conectados. Solo los que se benefician de más velocidad (discos y
    cámaras de vídeo; no un ratón ni un teclado) y con redacción cauta: no se puede comprobar del todo sin permisos."""
    en = por_ocupante(puertos)
    libres_usb3 = [p for p in puertos if p.libre and p.es_usb3]
    hay_usb3 = any(p.es_usb3 and p.usable for p in puertos)
    lista: list[Mejora] = []
    for d in dispositivos:
        if d.is_hub or not d.velocidad:
            continue
        puerto = en.get(os.path.basename(d.syspath))
        if puerto is not None and not puerto.usable:
            continue          # lo que va en un puerto que no es para el usuario (cableado por dentro o no físico) no se cambia de sitio
        v = d.velocidad
        if v <= 12 and (d.es_almacenamiento or 0x0E in d.classes):
            lista.append(Mejora(d.syspath, d.title, _(
                "It works at {speed}, much slower than USB 2.0 (480 Mb/s). A damaged or very long cable, a hub "
                "or a worn port can cause it (or the device may simply be that old). Try another cable or a port "
                "directly on the computer.").format(speed=nombre_velocidad(v))))
        elif v <= 480 and d.es_almacenamiento and parece_usb3(d) and hay_usb3:
            if puerto is not None and puerto.es_usb3:
                lista.append(Mejora(d.syspath, d.title, _(
                    "It may be a USB 3 device working at USB 2.0 speed (480 Mb/s) in a port that supports USB 3. "
                    "The cable may be the cause (USB 2.0 cables, like most charging cables, limit it): try another "
                    "one.")))
            elif libres_usb3:
                lista.append(Mejora(d.syspath, d.title, _(
                    "It may be a USB 3 device working at USB 2.0 speed (480 Mb/s) because it is connected to a "
                    "port or hub that only supports USB 2.0. These USB 3 ports are free: {ports}.").format(
                        ports=_lista(libres_usb3))))
            else:
                lista.append(Mejora(d.syspath, d.title, _(
                    "It may be a USB 3 device working at USB 2.0 speed (480 Mb/s) because of the port it is in. "
                    "All the USB 3 ports are in use: if another device does not need the speed, swap them.")))
    return lista
