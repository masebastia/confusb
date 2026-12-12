# SPDX-License-Identifier: GPL-3.0-or-later
"""El servicio de sistema del acceso web («confusb --web», confusb-web.service). Sin GTK.

Está en marcha siempre (así lo deja el paquete) pero, mientras el acceso web no esté habilitado, no hace nada más que
mirar cada pocos segundos si ha cambiado /etc/confusb/web.json: no abre ningún puerto y ni siquiera carga el servidor
(«web.py»), para ocupar lo mínimo en los equipos que no lo usan. Al habilitarlo abre el puerto; al deshabilitarlo, lo
cierra: no hace falta reiniciar nada."""
from __future__ import annotations

import os
import signal
import ssl
import threading
import time

from . import i18n, webconf

INTERVALO = 2.0
REINTENTO = 15.0          # si no puede abrir el puerto (la dirección aún no está configurada, está ocupado…), cada cuánto lo vuelve a probar
ESTADO = "/var/lib/confusb"


class Servicio:
    """Abre o cierra el puerto según el archivo de configuración, que vuelve a leer cada pocos segundos."""

    def __init__(self, conf: webconf.Configuracion | None = None, carpeta_estado: str | None = None, reloj=time.monotonic):
        self.conf = conf or webconf.Configuracion()
        self.carpeta_estado = carpeta_estado or os.environ.get("CONFUSB_WEB_ESTADO") or (
            ESTADO if os.geteuid() == 0 else os.path.join(os.path.expanduser("~"), ".local", "share", "confusb", "web"))
        self.vigilante = None          # web.Vigilante, web.Aplicacion y web._HTTP: se cargan al habilitar el acceso
        self.app = None
        self.http = None
        self.firma = None
        self.abierto: tuple | None = None
        self.parar = threading.Event()
        self.reloj = reloj
        self.reintento = 0.0

    @property
    def direccion(self) -> tuple[str, int] | None:
        return self.http.server_address[:2] if self.http else None

    def _cerrar(self):
        if self.http is not None:
            self.http.shutdown()
            self.http.server_close()
            self.http = None
            self.abierto = None
            if self.app:
                self.app.sesiones.cerrar_todas()

    def aplicar(self):
        """Hace que el servicio esté como dice la configuración."""
        firma = self.conf.firma()
        if firma == self.firma and (self.http is not None or not self.conf.habilitado or self.abierto == "fallo"):
            if not (self.abierto == "fallo" and self.reloj() >= self.reintento):
                return
        self.firma = firma
        self.conf.cargar()
        v = self.conf.valores
        if not v["habilitado"]:
            if self.http is not None:
                print("confusb-web: web access disabled; closing the port", flush=True)
            self._cerrar()
            return
        i18n.activar(self.conf.idioma or i18n.idioma_del_sistema())     # (esto trae GLib: solo se carga al habilitar)
        destino = (v["direccion"], v["puerto"], v["certificado"], v["clave"])
        if self.http is not None and self.abierto == destino:
            return
        self._cerrar()
        from . import web              # hasta ahora no hacía falta: así el servicio en reposo ocupa poco
        if self.vigilante is None:
            self.vigilante = web.Vigilante(self.carpeta_estado)
            self.vigilante.arrancar()
            self.app = web.Aplicacion(self.conf, self.vigilante)
        try:
            http = web._HTTP(v["direccion"], v["puerto"], self.app)
            if self.conf.https:
                contexto = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
                contexto.load_cert_chain(v["certificado"], v["clave"])
                http.socket = contexto.wrap_socket(http.socket, server_side=True, do_handshake_on_connect=False)
        except (OSError, ssl.SSLError) as e:
            print(f"confusb-web: cannot listen on {v['direccion']}:{v['puerto']}: {e}", flush=True)
            self.abierto = "fallo"          # se vuelve a probar dentro de un rato o en cuanto cambie la configuración
            self.reintento = self.reloj() + REINTENTO
            return
        self.http, self.abierto = http, destino
        threading.Thread(target=http.serve_forever, daemon=True, name="http").start()
        print(f"confusb-web: listening on {self.conf.url()}"
              + ("" if self.conf.local else " (network: use a password and, better, HTTPS or an SSH tunnel)"), flush=True)

    def correr(self):
        for senal in (signal.SIGTERM, signal.SIGINT):
            signal.signal(senal, lambda *_a: self.parar.set())
        signal.signal(signal.SIGHUP, lambda *_a: setattr(self, "firma", None))
        print("confusb-web: started" + ("" if self.conf.habilitado else
                                        "; web access is disabled (enable it with «confusb --web enable»)"), flush=True)
        while not self.parar.is_set():
            try:
                self.aplicar()
            except Exception as e:  # noqa: BLE001
                print(f"confusb-web: error: {e}", flush=True)
            self.parar.wait(INTERVALO)
        self._cerrar()
        if self.vigilante:
            self.vigilante.parar.set()


def servir() -> int:
    Servicio().correr()
    return 0
