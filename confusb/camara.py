# SPDX-License-Identifier: GPL-3.0-or-later
"""¿Llega la cámara hasta las aplicaciones? Diagnóstico y arreglos. Sin GTK.

Que el kernel la reconozca (/dev/video0) no basta para que se pueda usar: las aplicaciones modernas (Cámara de
GNOME, Cheese, los navegadores…) no abren /dev/video0, se la piden al sistema a través del portal de cámaras, y el
portal solo les enseña lo que PipeWire ofrece y WirePlumber les deja ver. Un fallo en cualquiera de esos pasos da el
mismo síntoma («No se ha encontrado una cámara»), así que se comprueban uno a uno, de abajo arriba:

  1. nodos       el kernel ha creado /dev/videoN (controlador uvcvideo);
  2. permisos    el usuario puede abrirlos;
  3. servicios   PipeWire y WirePlumber están en marcha en la sesión;
  4. pipewire    PipeWire ofrece la cámara (un nodo «Video/Source» de ese dispositivo);
  5. portal      lo que el portal enseña a una aplicación: se pide un acceso igual al de una aplicación y se mira qué
                 cámaras ve (en un proceso aparte, «python -m confusb.camara»: usa GStreamer).

El fallo más traicionero es el último: PipeWire tiene la cámara y /dev/video0 funciona, pero WirePlumber no da acceso
a las aplicaciones y ninguna la ve hasta que se reinicia. Cada prueba que falla propone su arreglo («ARREGLOS»).
"""
from __future__ import annotations

import fcntl
import json
import os
import shutil
import struct
import subprocess
import sys
import time
from dataclasses import dataclass, field

from .i18n import N_, _
from .usbinfo import ENV, DeviceInfo

OK, MAL, DUDA = "ok", "mal", "duda"
ESTADOS = {OK: N_("OK"), MAL: N_("Problem"), DUDA: N_("Could not check")}

VIDIOC_QUERYCAP = 0x80685600
CAP_CAPTURA = 0x1                      # V4L2_CAP_VIDEO_CAPTURE
SERVICIOS = ("pipewire", "wireplumber")


@dataclass
class Arreglo:
    clave: str
    etiqueta: str                      # texto fuente (inglés), se traduce al mostrarlo
    ayuda: str = ""


ARREGLOS = {
    "servicios": Arreglo("servicios", N_("Start PipeWire and WirePlumber")),
    "wireplumber": Arreglo("wireplumber", N_("Restart WirePlumber"),
                           N_("Interrupts the sound for about a second; it resumes by itself")),
    "pipewire": Arreglo("pipewire", N_("Restart PipeWire too"),
                        N_("Interrupts the sound; some applications may need to be restarted")),
}


@dataclass
class Prueba:
    clave: str
    titulo: str
    estado: str
    detalle: str
    arreglos: list[str] = field(default_factory=list)       # claves de ARREGLOS


@dataclass
class Diagnostico:
    pruebas: list[Prueba] = field(default_factory=list)

    @property
    def estado(self) -> str:
        estados = {p.estado for p in self.pruebas}
        return MAL if MAL in estados else DUDA if DUDA in estados else OK

    @property
    def arreglos(self) -> list[str]:
        """Los arreglos de todas las pruebas, sin repetir y en orden."""
        return list(dict.fromkeys(a for p in self.pruebas if p.estado == MAL for a in p.arreglos))


# ------------------------------------------------------------------- sistema
def ejecutar(cmd: list[str], timeout: float = 15.0, solo_stdout: bool = False, env: dict | None = None) -> tuple[int, str]:
    """(código de salida, salida). 127 si no existe la orden, 124 si tarda demasiado."""
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=env or ENV)
    except FileNotFoundError:
        return 127, ""
    except subprocess.TimeoutExpired:
        return 124, ""
    except OSError as e:
        return 126, str(e)
    return r.returncode, r.stdout if solo_stdout else (r.stdout or "") + (r.stderr or "")


def es_camara(info: DeviceInfo) -> bool:
    return 0x0E in info.classes or any(sub == "video4linux" for sub, _n in info.nodes)


def nodos_video(info: DeviceInfo) -> list[str]:
    return sorted(nodo for sub, nodo in info.nodes if sub == "video4linux")


def tipo_de_nodo(ruta: str) -> str:
    """«captura» (da imagen), «otro» (metadatos…), «sin_permiso» o «error»."""
    try:
        fd = os.open(ruta, os.O_RDWR | os.O_NONBLOCK)
    except PermissionError:
        return "sin_permiso"
    except OSError:
        return "error"
    try:
        cap = fcntl.ioctl(fd, VIDIOC_QUERYCAP, b"\0" * 104)
        return "captura" if struct.unpack_from("I", cap, 88)[0] & CAP_CAPTURA else "otro"
    except OSError:
        return "error"
    finally:
        os.close(fd)


def servicios_parados() -> list[str] | None:
    """Los servicios de la sesión que no están activos (None si no se puede saber: sin systemd)."""
    if not shutil.which("systemctl"):
        return None
    parados = []
    for servicio in SERVICIOS:
        _rc, salida = ejecutar(["systemctl", "--user", "is-active", servicio], 5, solo_stdout=True)
        estado = (salida.strip().splitlines() or [""])[-1]
        if estado not in ("active", "inactive", "failed", "activating", "deactivating", "reloading"):
            return None
        if estado != "active":
            parados.append(servicio)
    return parados


def volcado_pipewire() -> list[dict] | None:
    """Todo lo que PipeWire tiene (pw-dump), o None si no se puede leer."""
    if not shutil.which("pw-dump"):
        return None
    rc, salida = ejecutar(["pw-dump"], 10, solo_stdout=True)
    if rc != 0:
        return None
    try:
        datos = json.loads(salida)
    except ValueError:
        return None
    return datos if isinstance(datos, list) else None


def _hex(valor) -> str:
    """«0x05A3» → «05a3»."""
    return str(valor).lower().removeprefix("0x").zfill(4)


def es_esta_camara(props: dict, info: DeviceInfo, rutas: list[str]) -> bool:
    """¿Un nodo de vídeo (propiedades de PipeWire o del portal) es esta cámara? Por su ruta o por VID:PID."""
    if props.get("api.v4l2.path") in rutas:
        return True
    vid, pid = props.get("device.vendor.id"), props.get("device.product.id")
    return bool(vid and pid and _hex(vid) == info.vid and _hex(pid) == info.pid)


def camaras_pipewire(volcado: list[dict], info: DeviceInfo, rutas: list[str]) -> list[str]:
    """Los nombres de los nodos «Video/Source» de PipeWire que son esta cámara."""
    nombres = []
    for objeto in volcado:
        if not isinstance(objeto, dict) or objeto.get("type") != "PipeWire:Interface:Node":
            continue
        props = (objeto.get("info") or {}).get("props") or {}
        if props.get("media.class") == "Video/Source" and es_esta_camara(props, info, rutas):
            nombres.append(props.get("node.description") or props.get("node.name") or "")
    return nombres


# -------------------------------------------------------------------- portal
def sonda_portal() -> dict:
    """Lo que ve una aplicación (se ejecuta en un proceso aparte). Pide al portal de cámaras la conexión a PipeWire,
    igual que hace la Cámara de GNOME, y mira qué cámaras le enseña.

    {"presente": ¿dice el portal que hay cámara?, "vistos": [{"nombre", "vid", "pid"}…] o None si no se pudo mirar}"""
    os.environ.setdefault("LIBCAMERA_LOG_LEVELS", "*:ERROR")
    res: dict = {"presente": None, "vistos": None}
    try:
        from gi.repository import Gio, GLib
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        prox = Gio.DBusProxy.new_sync(bus, Gio.DBusProxyFlags.NONE, None, "org.freedesktop.portal.Desktop",
                                      "/org/freedesktop/portal/desktop", "org.freedesktop.portal.Camera", None)
        presente = prox.get_cached_property("IsCameraPresent")
        res["presente"] = presente.get_boolean() if presente is not None else None
        if not res["presente"]:
            res["vistos"] = [] if res["presente"] is False else None
            return res
        import gi
        gi.require_version("Gst", "1.0")
        from gi.repository import Gst
        Gst.init(None)
        proveedor = Gst.DeviceProviderFactory.get_by_name("pipewiredeviceprovider")
        if proveedor is None:                                  # falta gstreamer1.0-pipewire
            return res
        resp = prox.call_with_unix_fd_list_sync("OpenPipeWireRemote", GLib.Variant("(a{sv})", ({},)),
                                                Gio.DBusCallFlags.NONE, -1, None, None)
        proveedor.set_property("fd", resp[1].get(resp[0].unpack()[0]))
        proveedor.start()
        dispositivos = []
        limite = time.monotonic() + 3.0
        while time.monotonic() < limite and not dispositivos:
            time.sleep(0.2)
            dispositivos = proveedor.get_devices()
        vistos = []
        for d in dispositivos:
            p = d.get_properties()
            vistos.append({"nombre": d.get_display_name(),
                           "vid": (p.get_string("device.vendor.id") if p else None) or "",
                           "pid": (p.get_string("device.product.id") if p else None) or ""})
        proveedor.stop()
        res["vistos"] = vistos
    except Exception as e:                                     # sin portal, sin GStreamer… se dirá «no se pudo mirar»
        res["error"] = str(e)
    return res


def ver_portal() -> dict | None:
    """Lanza la sonda en otro proceso (con un tiempo máximo) y devuelve su resultado."""
    raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(x for x in (raiz, os.environ.get("PYTHONPATH", "")) if x)}
    _rc, salida = ejecutar([sys.executable, "-m", "confusb.camara"], 25, solo_stdout=True, env=env)
    for linea in reversed(salida.splitlines()):
        if linea.startswith("{"):
            try:
                datos = json.loads(linea)
            except ValueError:
                return None
            return datos if isinstance(datos, dict) else None
    return None


def portal_la_ve(info: DeviceInfo, vistos: list[dict]) -> bool:
    """¿Entre lo que el portal enseña está esta cámara? Si no se sabe de quién es cada una, basta con que haya alguna."""
    if not vistos:
        return False
    if not any(v.get("vid") and v.get("pid") for v in vistos):
        return True
    return any(es_esta_camara({"device.vendor.id": v.get("vid"), "device.product.id": v.get("pid")}, info, [])
               for v in vistos)


# --------------------------------------------------------------- diagnóstico
def diagnosticar(info: DeviceInfo) -> Diagnostico:
    d = Diagnostico()

    # 1. nodos
    tipos = {ruta: tipo_de_nodo(ruta) for ruta in nodos_video(info)}
    if not tipos:
        d.pruebas.append(Prueba("nodos", _("The system has created the camera device"), MAL, _(
            "The camera has not created any /dev/video node: the uvcvideo driver is missing or does not recognise "
            "it. Try «sudo modprobe uvcvideo» or disconnect and reconnect the camera.")))
        return d
    capturas = [r for r, t in tipos.items() if t == "captura"]
    d.pruebas.append(Prueba("nodos", _("The system has created the camera device"), OK,
                            _("Capture node: {nodes}").format(nodes=", ".join(capturas or sorted(tipos)))))

    # 2. permisos
    sin = [r for r, t in tipos.items() if t == "sin_permiso"]
    if sin:
        d.pruebas.append(Prueba("permisos", _("Your user can use the camera"), MAL, _(
            "Your user cannot open {node}. It must belong to the «video» group (sudo adduser $USER video) and "
            "log in again.").format(node=sin[0])))
    else:
        d.pruebas.append(Prueba("permisos", _("Your user can use the camera"), OK,
                                _("Your user can open {node}.").format(node=(capturas or sorted(tipos))[0])))

    # 3. servicios de la sesión
    parados = servicios_parados()
    if parados is None:
        d.pruebas.append(Prueba("servicios", _("PipeWire and WirePlumber are running"), DUDA,
                                _("This step could not be checked on this system.")))
    elif parados:
        d.pruebas.append(Prueba("servicios", _("PipeWire and WirePlumber are running"), MAL, _(
            "Not running: {services}. Without them the applications cannot get the camera.").format(
                services=", ".join(parados)), ["servicios"]))
        return d
    else:
        d.pruebas.append(Prueba("servicios", _("PipeWire and WirePlumber are running"), OK,
                                _("Both services are active in your session.")))

    # 4. PipeWire
    titulo = _("PipeWire offers the camera")
    volcado = volcado_pipewire()
    if volcado is None:
        d.pruebas.append(Prueba("pipewire", titulo, DUDA,
                                _("This step could not be checked on this system.")))
    else:
        nombres = camaras_pipewire(volcado, info, list(tipos))
        if nombres:
            d.pruebas.append(Prueba("pipewire", titulo, OK,
                                    _("It is offered to the applications as «{name}».").format(name=nombres[0])))
        else:
            d.pruebas.append(Prueba("pipewire", titulo, MAL, _(
                "The camera works in the system but PipeWire does not offer it to the applications. "
                "Restarting WirePlumber usually fixes it."), ["wireplumber", "pipewire"]))
            return d

    # 5. lo que ve una aplicación
    titulo = _("The applications can see the camera")
    sonda = ver_portal()
    vistos = sonda.get("vistos") if sonda else None
    if vistos is None:
        d.pruebas.append(Prueba("portal", titulo, DUDA, _("This step could not be checked on this system.")))
    elif portal_la_ve(info, vistos):
        d.pruebas.append(Prueba("portal", titulo, OK, _(
            "The applications that ask the system for a camera (GNOME Camera, Cheese, browsers…) can see it.")))
    else:
        d.pruebas.append(Prueba("portal", titulo, MAL, _(
            "The applications that ask the system for a camera (GNOME Camera, browsers…) are not offered any: "
            "WirePlumber is not giving them access to it. Restarting WirePlumber usually fixes it."),
            ["wireplumber", "pipewire"]))
    return d


# ------------------------------------------------------------------- arreglos
ORDENES = {
    "servicios": [["systemctl", "--user", "start", "pipewire"], ["systemctl", "--user", "start", "wireplumber"]],
    "wireplumber": [["systemctl", "--user", "restart", "wireplumber"]],
    "pipewire": [["systemctl", "--user", "restart", "pipewire"], ["systemctl", "--user", "restart", "wireplumber"]],
}


def reparar(clave: str, info: DeviceInfo | None = None, espera: float = 12.0) -> tuple[bool, str]:
    """Aplica un arreglo (los de «ARREGLOS») y espera a que PipeWire vuelva a ofrecer la cámara.
    Devuelve (¿ha ido bien?, lo que han dicho las órdenes)."""
    if clave not in ORDENES:
        return False, f"?{clave}"
    todo_bien, texto = True, ""
    for orden in ORDENES[clave]:
        rc, salida = ejecutar(orden, 30)
        todo_bien &= rc == 0
        texto += f"$ {' '.join(orden)}\n{salida}"
    if not todo_bien or info is None:
        return todo_bien, texto
    rutas = nodos_video(info)
    limite = time.monotonic() + espera
    while True:                                   # WirePlumber tarda un momento en volver a enumerar los dispositivos
        volcado = volcado_pipewire()
        if volcado is None or camaras_pipewire(volcado, info, rutas):
            return True, texto
        if time.monotonic() >= limite:
            return False, texto
        time.sleep(0.5)


# ------------------------------------------------------- comprobación automática
# La hace el servicio, si el usuario lo ha pedido (ajuste «camara_auto»), al arrancar la sesión y al conectar una
# cámara. Solo aplica los arreglos que no hacen daño: arrancar los servicios si están parados y reiniciar
# WirePlumber (corta el sonido un segundo y vuelve solo). Reiniciar PipeWire se deja siempre al usuario.
BIEN, ARREGLADA, FALLO, NO_SE_TOCA = "bien", "arreglada", "fallo", "no_se_toca"
AUTOMATICOS = ("servicios", "wireplumber")


@dataclass
class Resultado:
    estado: str                        # BIEN, ARREGLADA (había un fallo y se ha arreglado), FALLO o NO_SE_TOCA
    arreglo: str = ""                  # el arreglo aplicado (o el que habría hecho falta)
    diagnostico: Diagnostico | None = None


def hay_sonido(volcado: list[dict] | None) -> bool:
    """¿Hay alguna aplicación reproduciendo o grabando sonido ahora mismo? (un flujo de audio en estado «running»)"""
    for objeto in volcado or []:
        if not isinstance(objeto, dict) or objeto.get("type") != "PipeWire:Interface:Node":
            continue
        datos = objeto.get("info") or {}
        clase = str((datos.get("props") or {}).get("media.class", ""))
        if clase.startswith("Stream/") and clase.endswith("/Audio") and datos.get("state") == "running":
            return True
    return False


def comprobar_y_arreglar(info: DeviceInfo, intentos: int = 3, pausa: float = 4.0) -> Resultado:
    """Comprueba la cámara y, si falla y el arreglo es de los inofensivos, lo aplica y vuelve a comprobar.
    Si hay sonido sonando no reinicia WirePlumber (lo cortaría): lo deja para que lo decida el usuario."""
    d = diagnosticar(info)
    if d.estado != MAL:
        return Resultado(BIEN, diagnostico=d)             # «no se ha podido comprobar» no es motivo para tocar nada
    clave = next((a for a in d.arreglos if a in AUTOMATICOS), "")
    if not clave:
        return Resultado(FALLO, diagnostico=d)
    if clave == "wireplumber" and hay_sonido(volcado_pipewire()):
        return Resultado(NO_SE_TOCA, clave, d)
    reparar(clave, info)
    for i in range(intentos):                              # tras reiniciar, el portal tarda un poco en estar listo
        if i:
            time.sleep(pausa)
        nuevo = diagnosticar(info)
        if nuevo.estado != MAL:
            return Resultado(ARREGLADA, clave, nuevo)
    return Resultado(FALLO, clave, nuevo)


if __name__ == "__main__":
    print(json.dumps(sonda_portal()), flush=True)
    os._exit(0)                                   # sin esperar a que GStreamer cierre sus hilos
