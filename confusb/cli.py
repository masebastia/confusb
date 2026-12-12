# SPDX-License-Identifier: GPL-3.0-or-later
"""Punto de entrada del comando «confusb».

  confusb                    el servicio que vigila los USB (sin GTK; lo arranca systemd con la sesión)
  confusb --devices          la ventana con los dispositivos conectados
  confusb --show DEV         la ventana de un dispositivo
  confusb --list / --dump    listados por la terminal (sin ventana)
  confusb --web [ACCIÓN]     el acceso web para servidores (ver web.py y webconf.py): sin acción, el servicio que
                             arranca confusb-web.service; con ella, lo configura (status, enable, disable, token…)

La ventana y el servicio son procesos distintos: GTK solo se carga cuando se pide una ventana.
"""
from __future__ import annotations

import argparse
import os
import sys

from . import __version__, webconf
from .i18n import _


def _servir_web() -> int:
    try:
        from .webservicio import servir
    except ModuleNotFoundError as e:
        if e.name in ("confusb.webservicio", "confusb.web"):
            return webconf.falta_paquete("confusb-web")
        raise
    return servir()


def main(argv: list[str]) -> int:
    if argv[1:] == ["--web"]:       # el servicio de sistema (confusb-web.service): en reposo no necesita nada más
        return _servir_web()
    from .preferencias import Preferencias      # trae GLib: el servicio de sistema en reposo no lo carga
    Preferencias()      # fija el idioma (el elegido o el del sistema) antes de generar la ayuda
    ap = argparse.ArgumentParser(
        prog="confusb",
        description=_("Shows the information of a USB device when it is connected and looks for its driver "
                      "and the applications to use it."),
        epilog=_("Without arguments it runs as a service that watches the USB connections according to the settings."))
    ap.add_argument("--devices", action="store_true", help=_("show the window with the connected devices"))
    ap.add_argument("--show", metavar="DEV", help=_("open the details of a device (1-5, VID:PID or sysfs path)"))
    ap.add_argument("--list", action="store_true", help=_("list the USB devices and exit"))
    ap.add_argument("--dump", metavar="DEV",
                    help=_("print all the information of a device and exit (1-5, VID:PID or sysfs path)"))
    ap.add_argument("--web", nargs="?", const="serve", metavar="ACTION", choices=("serve", *webconf.ACCIONES),
                    help=_("web access for servers: without an action it runs the service; the actions are "
                           "{actions}").format(actions=", ".join(webconf.ACCIONES)))
    ap.add_argument("--listen", metavar="ADDRESS", help=_("with «--web enable»: the IP address to listen on "
                                                         "(default 127.0.0.1, only this computer)"))
    ap.add_argument("--port", metavar="PORT", type=int, help=_("with «--web enable»: the port (default 8420)"))
    ap.add_argument("--lang", metavar="CODE", help=_("with «--web enable»: the language of the web page (es, en…)"))
    ap.add_argument("--version", action="store_true", help=_("show the version and exit"))
    args, rest = ap.parse_known_args(argv[1:])
    if args.version:
        print(f"confusb {__version__}")
        return 0
    if args.web:
        if args.web == "serve":
            return _servir_web()
        return webconf.orden(args.web, args.listen, args.port, args.lang)
    if args.list or args.dump:
        from . import configuracion, sondas, usbinfo
    if args.list:
        from . import jerarquia, puertos
        infos = [usbinfo.collect(p, with_lsusb=False) for p in usbinfo.list_usb_devices()]
        try:
            pares = jerarquia.gemelos(puertos.leer_puertos())
        except OSError:
            pares = {}
        for raiz in jerarquia.construir(infos, pares):       # cada hub con lo que hay enchufado en él
            for nodo, rama in [(raiz, ""), *jerarquia.ramas(raiz)]:
                i = nodo.info
                marca = "  " + _("(built into the hub)") if nodo.integrado else ""
                print(f"{rama + os.path.basename(i.syspath):<16} {i.usb_id}  {i.vendor} — {i.product}{marca}")
        return 0
    if args.dump:
        p = usbinfo.resolve_target(args.dump)
        if not p:
            print(_("Device «{name}» not found").format(name=args.dump))
            return 1
        from . import jerarquia, puertos
        info = sondas.completar(jerarquia.completar(usbinfo.collect(p), puertos.leer_puertos()))
        print(info.as_text() + "\n\n" + "\n".join(configuracion.texto(info)))
        return 0
    if args.devices or args.show:   # la ventana: estas dos las trata GApplication (y las reenvía si ya hay una abierta)
        try:
            from .app import ConfusbApp
        except ModuleNotFoundError as e:
            if e.name == "confusb.app":
                return webconf.falta_paquete("confusb")
            raise
        if args.devices:
            rest = ["--devices", *rest]
        if args.show:
            rest = ["--show", args.show, *rest]
        return ConfusbApp().run([argv[0], *rest])
    try:
        from .servicio import ServicioApp
    except ModuleNotFoundError as e:
        if e.name == "confusb.servicio":
            return webconf.falta_paquete("confusb")
        raise
    return ServicioApp().run([argv[0], *rest])


def cli() -> None:
    sys.exit(main(sys.argv))
