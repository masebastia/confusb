# SPDX-License-Identifier: GPL-3.0-or-later
"""Dentro de Flatpak no hay systemd del usuario con el que arrancar el servicio con la sesión: se le pide al sistema por el
portal «Background» («xdg-desktop-portal»). La primera vez el sistema pregunta al usuario si deja a confusb seguir en
segundo plano y arrancar al iniciar la sesión; recuerda la respuesta (y el usuario puede cambiarla en los ajustes del
sistema, en «Aplicaciones»)."""
from __future__ import annotations

import secrets
from collections.abc import Callable

import gi

from .i18n import _

gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib  # noqa: E402

PORTAL = "org.freedesktop.portal.Desktop"
RUTA = "/org/freedesktop/portal/desktop"
INTERFAZ = "org.freedesktop.portal.Background"
PETICION = "org.freedesktop.portal.Request"


def solicitar(orden: list[str], al_responder: Callable[[bool | None], None]) -> None:
    """Pide seguir en segundo plano y arrancar con la sesión ejecutando «orden». Llama a «al_responder» con True si el
    usuario (o lo que recordó el sistema) lo permite, False si no, y None si no hay portal que pregunte."""
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    except GLib.Error:
        al_responder(None)
        return
    token = "confusb" + secrets.token_hex(6)
    remitente = bus.get_unique_name().lstrip(":").replace(".", "_")
    suscripcion = [0]

    def respuesta(_conexion, _remitente, _ruta, _interfaz, _senal, parametros):
        bus.signal_unsubscribe(suscripcion[0])
        codigo, resultados = parametros.unpack()
        al_responder(codigo == 0 and bool(resultados.get("background", False)))

    suscripcion[0] = bus.signal_subscribe(PORTAL, PETICION, "Response",
                                          f"{RUTA}/request/{remitente}/{token}", None, Gio.DBusSignalFlags.NONE, respuesta)

    def llamada_hecha(origen, resultado):
        try:
            origen.call_finish(resultado)
        except GLib.Error:                       # sin portal (otro escritorio) o sin esa interfaz
            bus.signal_unsubscribe(suscripcion[0])
            al_responder(None)

    opciones = {
        "handle_token": GLib.Variant("s", token),
        "reason": GLib.Variant("s", _("Watch the USB connections and tell you about each device you plug in.")),
        "autostart": GLib.Variant("b", True),
        "commandline": GLib.Variant("as", orden),
        "dbus-activatable": GLib.Variant("b", False),
    }
    bus.call(PORTAL, RUTA, INTERFAZ, "RequestBackground", GLib.Variant("(sa{sv})", ("", opciones)), None,
             Gio.DBusCallFlags.NONE, -1, None, llamada_hecha)
