# SPDX-License-Identifier: GPL-3.0-or-later
"""Configuración del acceso web de confusb (para servidores) y órdenes «confusb --web …». Sin GTK.

El servicio de sistema «confusb-web.service» queda instalado y activado con el paquete, pero NO abre ningún puerto
hasta que alguien con permisos de administrador habilita el acceso web (aquí, o desde los ajustes de la ventana). Se
guarda en dos archivos de /etc/confusb (la carpeta se puede cambiar con CONFUSB_WEB_CARPETA, para las pruebas):

  web.json    lo que se ve: si está habilitado, en qué dirección y puerto escucha, si se permiten acciones…
              (lo puede leer cualquiera: no lleva secretos)
  web.token   la contraseña de acceso. Solo la lee root (0600): quien puede leerla puede usar el acceso web, y esa es
              la forma de que «solo el usuario con privilegios» lo use. Se exige también en local.

El servicio vuelve a leer web.json cada pocos segundos: habilitar o deshabilitar no necesita reiniciarlo.
"""
from __future__ import annotations

import ipaddress
import json
import os
import secrets
import socket
import subprocess
import sys

from . import sandbox
from .i18n import _

CARPETA = os.environ.get("CONFUSB_WEB_CARPETA") or "/etc/confusb"
UNIDAD = "confusb-web.service"
PUERTO = 8420
LOCAL = "127.0.0.1"
DEFECTOS = {
    "habilitado": False,    # el acceso web está apagado hasta que se habilita
    "direccion": LOCAL,     # solo este equipo; para la red, una dirección suya o «0.0.0.0» / «::» (todas)
    "puerto": PUERTO,
    "acciones": True,       # además de ver, instalar lo que confusb sugiere
    "idioma": "",           # "" = el del sistema
    "certificado": "",      # con certificado y clave el acceso es HTTPS; sin ellos, HTTP
    "clave": "",
}


def ruta_conf(carpeta: str | None = None) -> str:
    return os.path.join(carpeta or CARPETA, "web.json")


def ruta_token(carpeta: str | None = None) -> str:
    return os.path.join(carpeta or CARPETA, "web.token")


def es_direccion(texto) -> bool:
    if not isinstance(texto, str):
        return False
    try:
        ipaddress.ip_address(texto)
        return True
    except ValueError:
        return False


def es_local(direccion: str) -> bool:
    """¿Solo se puede llegar desde el propio equipo?"""
    try:
        return ipaddress.ip_address(direccion).is_loopback
    except ValueError:
        return False


def _interfaces_ip(salida: str | None = None) -> list:
    """Lo que dice «ip -j -4 addr show scope global» (las interfaces con sus direcciones). «salida» es lo que imprime esa
    orden; sin ella se pregunta al sistema. Vacía si no se sabe."""
    if salida is None:
        try:
            salida = subprocess.run(["ip", "-j", "-4", "addr", "show", "scope", "global"], capture_output=True, text=True,
                                    timeout=5).stdout
        except (OSError, subprocess.SubprocessError):
            return []
    try:
        interfaces = json.loads(salida or "[]")
    except ValueError:
        return []
    return interfaces if isinstance(interfaces, list) else []


def redes_locales(salida: str | None = None) -> list[str]:
    """Las redes privadas (192.168.1.0/24…) a las que está conectado este equipo, para dar la orden del cortafuegos con la
    de verdad. «salida» es lo que imprime «ip -j -4 addr»; sin ella se pregunta al sistema. Vacía si no se sabe."""
    try:
        redes = []
        for i in _interfaces_ip(salida):
            for a in i.get("addr_info", []):
                red = ipaddress.ip_interface(f"{a['local']}/{a['prefixlen']}").network
                if red.is_private and str(red) not in redes:
                    redes.append(str(red))
        return redes
    except (ValueError, KeyError, TypeError, AttributeError):
        return []


def direcciones_locales(salida: str | None = None) -> list[tuple[str, str]]:
    """Las direcciones IPv4 de este equipo, como (dirección, interfaz), las privadas primero: las que otro equipo de la red
    puede usar para llegar aquí cuando se escucha en todas («0.0.0.0»). El nombre del equipo casi nunca se resuelve desde
    otro ordenador de una red doméstica, la dirección sí. Vacía si no se sabe."""
    encontradas = []
    for i in _interfaces_ip(salida):
        try:
            for a in i.get("addr_info", []):
                if es_direccion(a.get("local")) and all(a["local"] != d for d, _i in encontradas):
                    encontradas.append((a["local"], str(i.get("ifname") or "")))
        except (TypeError, AttributeError):
            continue
    return sorted(encontradas, key=lambda d: not ipaddress.ip_address(d[0]).is_private)       # estable: privadas primero


def aviso_de_red(puerto: int, redes: list[str] | None = None) -> list[str]:
    """Qué hay que abrir en el cortafuegos para ver la página desde otro equipo. Decisión: confusb nunca lo abre ni lo cambia
    (un cortafuegos es delicado y la responsabilidad es de quien administra el servidor o la red): lo anuncia como un paso
    manual, dice el puerto y da las órdenes de ufw y firewalld con la red de este equipo como origen."""
    redes = redes_locales() if redes is None else redes
    red = redes[0] if redes else "192.168.1.0/24"
    lineas = [_("It listens on the network, on port {port}/tcp. If this server has a firewall, that port has to be opened "
                "by hand by the administrator of the server or of the network: confusb does not change firewalls "
                "because they are delicate. Allow it only for your local network ({network}).").format(
                    port=puerto, network=red)]
    if not redes:
        lineas.append(_("(That network is only an example: write the one the administrators connect from.)"))
    lineas += [
        f"    ufw:       sudo ufw allow from {red} to any port {puerto} proto tcp",
        f"    firewalld: sudo firewall-cmd --permanent --add-rich-rule='rule family=\"ipv4\" source address=\"{red}\" "
        f"port port=\"{puerto}\" protocol=\"tcp\" accept' && sudo firewall-cmd --reload",
        "    " + _("nftables, iptables or another one: a rule that accepts TCP port {port} coming from {network}.").format(
            port=puerto, network=red),
    ]
    return lineas


class Configuracion:
    def __init__(self, carpeta: str | None = None):
        self.carpeta = carpeta or CARPETA
        self.valores = dict(DEFECTOS)
        self.cargar()

    # ------------------------------------------------------------ lectura
    @property
    def ruta(self) -> str:
        return ruta_conf(self.carpeta)

    @property
    def ruta_token(self) -> str:
        return ruta_token(self.carpeta)

    def firma(self) -> tuple:
        """Cambia cuando cambia el archivo: el servicio la compara para saber si tiene que volver a leerlo."""
        try:
            e = os.stat(self.ruta)
            return (e.st_mtime_ns, e.st_size)
        except OSError:
            return (0, 0)

    def cargar(self) -> dict:
        v = dict(DEFECTOS)
        try:
            with open(self.ruta, encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError):
            d = {}
        if isinstance(d, dict):
            if isinstance(d.get("habilitado"), bool):
                v["habilitado"] = d["habilitado"]
            if isinstance(d.get("acciones"), bool):
                v["acciones"] = d["acciones"]
            if es_direccion(d.get("direccion")):
                v["direccion"] = d["direccion"]
            p = d.get("puerto")
            if isinstance(p, int) and not isinstance(p, bool) and 1 <= p <= 65535:
                v["puerto"] = p
            for k in ("idioma", "certificado", "clave"):
                if isinstance(d.get(k), str):
                    v[k] = d[k]
        self.valores = v
        return v

    def __getattr__(self, nombre):
        valores = self.__dict__.get("valores", {})
        if nombre in valores:
            return valores[nombre]
        raise AttributeError(nombre)

    @property
    def local(self) -> bool:
        return es_local(self.valores["direccion"])

    @property
    def https(self) -> bool:
        return bool(self.valores["certificado"] and self.valores["clave"])

    # ---------------------------------------------------------- escritura
    def guardar(self, **cambios):
        """Cambia valores y los escribe (hace falta ser administrador para escribir en /etc/confusb)."""
        nuevo = {**self.valores, **cambios}
        os.makedirs(self.carpeta, mode=0o755, exist_ok=True)
        tmp = self.ruta + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(nuevo, f, indent=2, ensure_ascii=False)
            f.write("\n")
        os.chmod(tmp, 0o644)
        os.replace(tmp, self.ruta)
        self.cargar()

    # -------------------------------------------------------------- token
    def token(self, crear: bool = True) -> str | None:
        """La contraseña de acceso. La primera vez se genera; solo la puede leer root."""
        try:
            with open(self.ruta_token, encoding="utf-8") as f:
                t = f.read().strip()
            if t:
                return t
        except OSError:
            pass
        return self.nuevo_token() if crear else None

    def nuevo_token(self) -> str:
        t = secrets.token_urlsafe(24)
        os.makedirs(self.carpeta, mode=0o755, exist_ok=True)
        tmp = self.ruta_token + ".tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)   # nace 0600: nunca es legible para otros
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(t + "\n")
        os.replace(tmp, self.ruta_token)
        return t

    # ---------------------------------------------------------------- URL
    @property
    def en_todas(self) -> bool:
        """¿Escucha en todas las direcciones del equipo («0.0.0.0» o «::»)?"""
        return self.valores["direccion"] in ("0.0.0.0", "::")

    def url(self, con_token: bool = False, host: str | None = None) -> str:
        """Dónde escribir en el navegador. El token va tras «#»: el navegador no lo envía al servidor ni lo deja en
        los registros ni en el encabezado Referer. Si escucha en todas las direcciones, la del equipo (la primera que
        tiene; la de su nombre solo si no se sabe ninguna) y no su nombre, que otro ordenador casi nunca resuelve."""
        direccion = self.valores["direccion"]
        if host:
            pass
        elif es_local(direccion):
            host = "localhost"
        elif self.en_todas:
            propias = direcciones_locales()
            host = propias[0][0] if propias else socket.gethostname()
        else:
            host = f"[{direccion}]" if ":" in direccion else direccion
        url = f"{'https' if self.https else 'http'}://{host}:{self.valores['puerto']}/"
        if con_token:
            url += "#token=" + (self.token() or "")
        return url

    def urls_de_la_red(self) -> list[tuple[str, str]]:
        """Todas las direcciones por las que se puede entrar, como (dirección web, interfaz), cuando escucha en todas las
        del equipo y tiene más de una. Vacía en cualquier otro caso: entonces basta con «url()»."""
        if not self.en_todas:
            return []
        propias = direcciones_locales()
        return [(self.url(host=d), i) for d, i in propias] if len(propias) > 1 else []


def servicio_instalado() -> bool:
    """¿Está instalada la unidad de systemd del acceso web (el paquete la trae)?"""
    return any(os.path.exists(os.path.join(c, UNIDAD)) for c in ("/usr/lib/systemd/system", "/lib/systemd/system",
                                                                  "/etc/systemd/system"))


def servicio_activo() -> str:
    """«active», «inactive»… según systemd; «» si no se puede preguntar."""
    try:
        r = subprocess.run(["systemctl", "is-active", UNIDAD], capture_output=True, text=True, timeout=5)
        return r.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def falta_paquete(paquete: str) -> int:
    """Una parte de confusb vive en otro paquete (confusb, confusb-common y confusb-web) que no está instalado."""
    if sandbox.en_flatpak():        # el Flatpak no lleva el acceso web: instalar el paquete de dentro no se puede
        print("confusb: " + _("The web access for servers is not available in the Flatpak version: use the package "
                              "of your distribution."), file=sys.stderr)
        return 1
    print("confusb: " + _("This needs the package {package}, which is not installed.").format(package=paquete),
          file=sys.stderr)
    return 1


def lineas_de_direcciones(c: "Configuracion") -> list[str]:
    """Si el servidor tiene varias direcciones, cuáles son (con su interfaz) para que se use la que alcanza el equipo del
    administrador. Vacía si no hay nada que elegir."""
    otras = c.urls_de_la_red()
    if not otras:
        return []
    return [_("This server has several addresses: use the one that your computer can reach:")] + [
        f"    {url}" + (f"   ({interfaz})" if interfaz else "") for url, interfaz in otras]


def _hace_falta_root() -> int:
    print(_("This needs administrator rights: run it with sudo."), file=sys.stderr)
    return 1


def orden(accion: str, direccion: str | None = None, puerto: int | None = None, idioma: str | None = None,
          carpeta: str | None = None) -> int:
    """«confusb --web ACCION»: devuelve el código de salida."""
    c = Configuracion(carpeta)
    if accion == "status":
        v = c.valores
        print(_("Web access: {state}").format(state=_("enabled") if v["habilitado"] else _("disabled")))
        print(_("Address: {url}").format(url=c.url()))
        if not c.local:
            for linea in lineas_de_direcciones(c):
                print(linea)
            print(_("It listens on the network: {how}.").format(
                how=_("encrypted (HTTPS)") if c.https else _("not encrypted (HTTP): use an SSH tunnel or a "
                                                            "certificate")))
            if v["habilitado"]:
                print("\n".join(aviso_de_red(v["puerto"])))
        print(_("Actions (install what confusb suggests): {state}").format(
            state=_("allowed") if v["acciones"] else _("not allowed")))
        if not servicio_instalado():
            print(_("The confusb-web service is not installed."))
        else:
            estado = servicio_activo()
            if estado:
                print(_("Service {unit}: {state}").format(unit=UNIDAD, state=estado))
        return 0
    if sandbox.en_flatpak():
        return falta_paquete("confusb-web")
    if os.geteuid() != 0:
        return _hace_falta_root()
    if accion == "enable" and not servicio_instalado():       # habilitarlo sin el servicio no serviría de nada
        return falta_paquete("confusb-web")
    cambios: dict = {}
    if direccion is not None:
        if not es_direccion(direccion):
            print(_("«{value}» is not an IP address.").format(value=direccion), file=sys.stderr)
            return 2
        cambios["direccion"] = direccion
    if puerto is not None:
        if not 1 <= puerto <= 65535:
            print(_("The port must be between 1 and 65535."), file=sys.stderr)
            return 2
        cambios["puerto"] = puerto
    if idioma is not None:
        cambios["idioma"] = idioma
    try:
        if accion in ("enable", "disable"):
            c.token()                      # que ya exista cuando se entre por primera vez
            c.guardar(habilitado=accion == "enable", **cambios)
            print(_("Web access enabled.") if accion == "enable" else _("Web access disabled."))
            if accion == "enable":
                print(_("Open {url} and use the password from «confusb --web token».").format(url=c.url()))
                if not c.local:
                    print("\n".join(lineas_de_direcciones(c) + aviso_de_red(c.valores["puerto"])))
            return 0
        if accion == "actions-on" or accion == "actions-off":
            c.guardar(acciones=accion == "actions-on", **cambios)
            print(_("Actions allowed.") if accion == "actions-on" else _("Actions not allowed: read only."))
            return 0
        if accion == "token":
            print(c.token())
            return 0
        if accion == "new-token":
            print(c.nuevo_token())
            return 0
        if accion == "url":
            print(c.url(con_token=True))
            return 0
    except OSError as e:
        print(_("Error: {error}").format(error=e), file=sys.stderr)
        return 1
    print(f"confusb: unknown web action {accion}", file=sys.stderr)       # no llega: argparse ya la rechaza
    return 2


ACCIONES = ("status", "enable", "disable", "actions-on", "actions-off", "token", "new-token", "url")
