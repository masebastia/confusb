# SPDX-License-Identifier: GPL-3.0-or-later
"""El servicio de confusb: vigila las conexiones USB y decide qué hacer (ver «conexion.py»).

Es un proceso aparte de la ventana y no carga GTK, así que ocupa poco: la ventana («app.py») se abre cuando
hace falta, con «confusb --devices» o «--show», y se va de la memoria al cerrarla; el servicio sigue en marcha.
Se arranca con la sesión gráfica (unidad de usuario de systemd) con «confusb» sin argumentos.

El servicio ofrece estas acciones por D-Bus (las usan las notificaciones y la ventana):
  detalle(ruta)    abre la ventana con el dispositivo (la acepta la notificación)
  retirar([ids])   retira notificaciones del sistema (la ventana lo pide al abrirse o al descartar avisos)
  probar()         diagnóstico: ofrece el primer dispositivo conectado como si acabara de enchufarse, para
                   comprobar que la notificación llega, que se ve el aviso y que se puede quitar:
    gdbus call --session --dest es.masebastia.confusb.servicio \\
      --object-path /es/masebastia/confusb/servicio --method org.gtk.Actions.Activate probar [] {}
"""
from __future__ import annotations

import os
import subprocess
import sys
import threading

import gi

gi.require_version("GUdev", "1.0")
from gi.repository import Gio, GLib, GUdev  # noqa: E402

from . import APP_ID, almacenamiento, avisos, camara, conexion, puertos, sandbox, segundoplano, usbinfo, vigilante  # noqa: E402
from .i18n import _  # noqa: E402
from .preferencias import Preferencias  # noqa: E402

SERVICE_ID = APP_ID + ".servicio"
RUTA_OBJETO = "/" + SERVICE_ID.replace(".", "/")
SETTLE_MS = 1500          # esperar a que el kernel enlace drivers e interfaces
IGNORED_VIDS = {"1d6b"}   # root hubs de Linux Foundation
CAMARA_AL_ARRANCAR_S = 25   # tras arrancar la sesión: que PipeWire, WirePlumber y el portal de cámaras estén listos
CAMARA_AL_CONECTAR_S = 8    # tras conectar una cámara: lo mismo para que el kernel y WirePlumber la den de alta


UNIDAD = "confusb.service"


def _id_camara(ruta: str) -> str:
    """El identificador de la notificación sobre la cámara de esa ruta (otra por cámara)."""
    return "camara-" + ruta


def esta_en_marcha() -> bool:
    """¿Hay un servicio atendiendo en el bus de esta sesión?"""
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        dueno = bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                              "NameHasOwner", GLib.Variant("(s)", (SERVICE_ID,)), GLib.VariantType("(b)"),
                              Gio.DBusCallFlags.NONE, 1000, None)
        return bool(dueno.unpack()[0])
    except GLib.Error:
        return False


def llamar(accion: str, *argumentos: GLib.Variant) -> bool:
    """Pide al servicio, si está en marcha, que ejecute una de sus acciones. False si no está."""
    if not esta_en_marcha():
        return False
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        bus.call_sync(SERVICE_ID, RUTA_OBJETO, "org.gtk.Actions", "Activate",
                      GLib.Variant("(sava{sv})", (accion, list(argumentos), {})), None,
                      Gio.DBusCallFlags.NONE, 1000, None)
        return True
    except GLib.Error:
        return False


def arrancar_si_hace_falta() -> bool:
    """Arranca el servicio si está activado en systemd pero no en marcha. Es lo que pasa justo tras instalar el
    paquete: se activa, pero no arranca hasta el siguiente inicio de sesión, y sin él no hay notificaciones.
    Si el usuario lo ha desactivado (o no está instalado como unidad) no se toca. True si ha pedido el arranque."""
    if os.environ.get("CONFUSB_APP_ID") or os.geteuid() == 0:   # ni una copia de pruebas ni root (reabierto como
        return False                                            # administrador) deben tocar el servicio del usuario
    if esta_en_marcha():
        return False
    try:
        estado = subprocess.run(["systemctl", "--user", "is-enabled", UNIDAD], capture_output=True, text=True,
                                timeout=5).stdout.strip()
        if estado not in ("enabled", "enabled-runtime"):
            return False
        subprocess.run(["systemctl", "--user", "start", "--no-block", UNIDAD], capture_output=True, timeout=5,
                       check=True)
    except (OSError, subprocess.SubprocessError):
        return False
    print("confusb: the service was not running; asked systemd to start it", flush=True)
    return True


def lanzar() -> bool:
    """Arranca el servicio como proceso propio, sin systemd (lo que se hace dentro de Flatpak)."""
    try:
        hijo = subprocess.Popen([sys.executable, "-m", "confusb"], start_new_session=True, stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        return False
    GLib.child_watch_add(GLib.PRIORITY_DEFAULT, hijo.pid, lambda *_: None)      # recoge su estado al terminar
    return True


def arrancar_en_flatpak() -> None:
    """Dentro de Flatpak: pide al sistema que deje a confusb seguir en segundo plano y arrancar con la sesión (la primera
    vez le pregunta al usuario) y, si lo permite, arranca el servicio. Si el usuario dijo que no, no se toca."""
    if os.environ.get("CONFUSB_APP_ID") or os.geteuid() == 0 or esta_en_marcha():
        return

    def respuesta(permitido: bool | None):
        if permitido is False:
            print("confusb: background activity is not allowed; the service is not started", flush=True)
        elif not esta_en_marcha() and lanzar():
            print("confusb: the service was not running; started it", flush=True)

    segundoplano.solicitar(["confusb"], respuesta)


class ServicioApp(Gio.Application):
    def __init__(self, prefs: Preferencias | None = None, registro: conexion.Registro | None = None,
                 almacen: avisos.Almacen | None = None):
        super().__init__(application_id=SERVICE_ID, flags=Gio.ApplicationFlags.FLAGS_NONE)
        self.prefs = prefs or Preferencias()
        self.registro = registro or conexion.REGISTRO
        self.avisos = almacen or avisos.Almacen()
        self.client: GUdev.Client | None = None
        self.vigilante: vigilante.Vigilante | None = None
        self._token: str | None = None       # permiso para que la ventana que se abra tome el foco
        self._comprobando: set[str] = set()  # cámaras que se están comprobando (ajuste «camara_auto»)
        self._avisos_camara: set[str] = set()   # notificaciones sobre cámaras enviadas y aún sin retirar
        for nombre, tipo, fn in (("detalle", "s", self._al_detalle), ("retirar", "as", self._al_retirar),
                                 ("probar", None, self._al_probar)):
            accion = Gio.SimpleAction.new(nombre, GLib.VariantType.new(tipo) if tipo else None)
            accion.connect("activate", fn)
            self.add_action(accion)

    # --------------------------------------------------------- ciclo de vida
    def do_startup(self):
        Gio.Application.do_startup(self)
        self.hold()                          # sigue en marcha sin ventanas
        if sandbox.en_flatpak():             # sin red, el sandbox no recibe los eventos del kernel: se mira sysfs
            self.vigilante = vigilante.Vigilante()
            GLib.timeout_add_seconds(vigilante.INTERVALO_S, self._sondear)
        else:
            self.client = GUdev.Client(subsystems=["usb"])
            self.client.connect("uevent", self.on_uevent)
        if not self.registro.existe:         # primer arranque: lo que ya está conectado cuenta como conocido
            self.registro.sembrar(usbinfo.list_usb_devices())
        self.avisos.podar()                  # fuera los avisos de dispositivos que ya no están
        threading.Thread(target=self.aprender_puertos, daemon=True).start()     # los puertos que ya se están usando
        GLib.timeout_add_seconds(CAMARA_AL_ARRANCAR_S, self.revisar_camaras)
        print("confusb: watching USB connections…", flush=True)

    def do_activate(self):
        pass                                 # ya está en marcha; no hay ventana que abrir

    def do_before_emit(self, plataforma):
        """El sistema entrega con cada acción (clic en una notificación) un permiso para tomar el foco."""
        try:
            datos = plataforma.unpack() if plataforma is not None else {}
            self._token = datos.get("activation-token") or datos.get("desktop-startup-id")
        except Exception:  # noqa: BLE001
            self._token = None

    # ---------------------------------------------------------------- eventos
    def on_uevent(self, _client, action: str, device: GUdev.Device):
        if device.get_devtype() != "usb_device":
            return
        self.al_cambio(action, device.get_sysfs_path(),
                       device.get_property("ID_VENDOR_ID") or device.get_sysfs_attr("idVendor") or "")

    def _sondear(self) -> bool:
        for c in self.vigilante.sondear():
            self.al_cambio(c.accion, c.ruta, c.vid)
        return True

    def al_cambio(self, action: str, path: str, vid: str):
        """Un dispositivo se ha conectado («add») o desconectado («remove»)."""
        if vid in IGNORED_VIDS:
            return
        if action == "add":
            GLib.timeout_add(SETTLE_MS, self.conectado, path)
        elif action == "remove":
            self.desconectado(path)

    def desconectado(self, path: str):
        """Ya no está: su oferta caduca."""
        aviso = self.avisos.quitar(path)
        if aviso:
            self.withdraw_notification(aviso.notificacion)
        if path in self._avisos_camara:
            self._avisos_camara.discard(path)
            self.withdraw_notification(_id_camara(path))

    def conectado(self, path: str):
        """Un dispositivo nuevo, con el kernel ya asentado: decidir qué hacer."""
        if not os.path.exists(path):
            return False

        def trabajo():
            try:
                res = (usbinfo.collect(path, with_lsusb=False), conexion.sesion_activa(), almacenamiento.automount_open())
            except Exception as e:  # noqa: BLE001
                res = e
            self.aprender_puertos()          # el puerto donde se acaba de enchufar es un conector de verdad
            GLib.idle_add(hecho, res)

        def hecho(res):
            if isinstance(res, Exception):
                print(f"confusb: error reading {path}: {res}", flush=True)
                return False
            info, activa, gnome_abre = res
            self.prefs.recargar()            # la ventana (otro proceso) puede haberlos cambiado
            self.registro.recargar()
            previo = self.registro.buscar(info)
            dec = conexion.decidir(info, activa=activa, previo=previo, modo=self.prefs.al_conectar,
                                   solo_nuevos=self.prefs.solo_nuevos,
                                   abrir_almacenamiento=self.prefs.abrir_almacenamiento and not sandbox.en_flatpak(),
                                   automount_open=gnome_abre)
            print(f"confusb: {info.usb_id} {info.title}: {dec.accion} ({dec.motivo})", flush=True)
            if activa and not info.is_hub:
                self.registro.anotar(info)   # ya ha estado conectado: la próxima vez no es nuevo
            if dec.accion == "ventana":
                self.abrir_ventana("--show", path)
            elif dec.accion == "notificar":
                self.notificar(info, path)
            elif dec.accion == "almacenamiento":
                self.abrir_almacenamiento(info, path, nuevo=previo is None)
            if activa and camara.es_camara(info) and self.prefs.camara_auto:
                GLib.timeout_add_seconds(CAMARA_AL_CONECTAR_S, lambda: self.vigilar_camara(path) or False)
            return False

        threading.Thread(target=trabajo, daemon=True).start()
        return False

    def aprender_puertos(self):
        """Da por físicos los puertos donde hay algo enchufado (ver «puertos.aprender»), aunque la ventana esté cerrada: así
        se saben los que se usan sin que haga falta abrirla justo entonces. Corre en un hilo."""
        try:
            self.prefs.aprender_puertos(puertos.leer_puertos())
        except Exception as e:  # noqa: BLE001 - es un añadido: si falla, el servicio sigue
            print(f"confusb: could not learn the ports: {e}", flush=True)

    # ------------------------------------------------------------ reacciones
    def notificar(self, info: usbinfo.DeviceInfo, path: str):
        """Ofrece abrir la información del dispositivo: botón «Ver información» (o pulsar la notificación).
        La oferta queda además apuntada para que la ventana la muestre en su tarjeta «Avisos»."""
        aviso = self.avisos.anadir(path, info.title, info.usb_id)
        destino = GLib.Variant.new_string(path)
        n = Gio.Notification.new(_("USB device connected"))
        n.set_body(f"{info.title} · {info.usb_id}")
        n.set_icon(Gio.ThemedIcon.new(APP_ID))
        n.set_default_action_and_target("app.detalle", destino)
        n.add_button_with_target(_("View information"), "app.detalle", destino)
        self.send_notification(aviso.notificacion, n)

    # ----------------------------------------------------- cámaras (opcional)
    def revisar_camaras(self):
        """Al arrancar la sesión: las cámaras que ya están conectadas (si el usuario ha activado «camara_auto»)."""
        self.prefs.recargar()
        if not self.prefs.camara_auto:
            return False

        def trabajo():
            try:
                infos = [usbinfo.collect(ruta, with_lsusb=False) for ruta in usbinfo.list_usb_devices()]
            except Exception as e:  # noqa: BLE001
                print(f"confusb: error listing the cameras: {e}", flush=True)
                infos = []
            GLib.idle_add(hecho, infos)

        def hecho(infos):
            for info in infos:
                if info.vid not in IGNORED_VIDS and camara.es_camara(info):
                    self.vigilar_camara(info.syspath, info)
            return False

        threading.Thread(target=trabajo, daemon=True).start()
        return False

    def vigilar_camara(self, path: str, info: usbinfo.DeviceInfo | None = None):
        """Comprueba que la cámara llega a las aplicaciones y, si no, aplica el arreglo inofensivo («camara.py»).
        Solo avisa si ha tenido que arreglar algo o no ha podido: si todo va bien no se entera nadie."""
        self.prefs.recargar()
        if not self.prefs.camara_auto or path in self._comprobando or not os.path.exists(path):
            return
        self._comprobando.add(path)

        def trabajo():
            try:
                actual = usbinfo.collect(path, with_lsusb=False) if info is None else info
                res = (actual, camara.comprobar_y_arreglar(actual))
            except Exception as e:  # noqa: BLE001
                res = e
            GLib.idle_add(hecho, res)

        def hecho(res):
            self._comprobando.discard(path)
            if isinstance(res, Exception):
                print(f"confusb: error checking the camera {path}: {res}", flush=True)
            elif os.path.exists(path):
                self.avisar_camara(res[0], path, res[1])
            return False

        threading.Thread(target=trabajo, daemon=True).start()

    def avisar_camara(self, info: usbinfo.DeviceInfo, path: str, res: camara.Resultado):
        print(f"confusb: camera {info.usb_id} {info.title}: {res.estado}"
              + (f" ({res.arreglo})" if res.arreglo else ""), flush=True)
        if res.estado == camara.BIEN:
            return
        if res.estado == camara.ARREGLADA:
            titulo = _("Camera fixed")
            cuerpo = (_("{camera}: PipeWire and WirePlumber were not running. confusb started them and now the "
                        "camera works.") if res.arreglo == "servicios" else
                      _("{camera}: the applications could not see it. confusb restarted WirePlumber and now they "
                        "can."))
        elif res.estado == camara.NO_SE_TOCA:
            titulo = _("The camera does not work")
            cuerpo = _("{camera}: the applications cannot see it. Restarting WirePlumber would fix it, but it would "
                       "interrupt the sound that is playing. Open the information to do it when you want.")
        else:
            titulo = _("The camera does not work")
            cuerpo = _("{camera}: it is connected but the applications cannot use it. Open the information to see "
                       "why and how to fix it.")
        destino = GLib.Variant.new_string(path)
        n = Gio.Notification.new(titulo)
        n.set_body(cuerpo.format(camera=info.title))
        n.set_icon(Gio.ThemedIcon.new(APP_ID))
        n.set_default_action_and_target("app.detalle", destino)
        n.add_button_with_target(_("View information"), "app.detalle", destino)
        self._avisos_camara.add(path)
        self.send_notification(_id_camara(path), n)

    def abrir_almacenamiento(self, info: usbinfo.DeviceInfo, path: str, nuevo: bool):
        """Espera a que se monte la unidad y la abre con la aplicación predeterminada. Si no se monta (sin
        formato, cifrada, montaje automático desactivado…) y es la primera vez, se ofrece ver su información."""
        def al_agotar():
            if nuevo:
                self.notificar(info, path)

        almacenamiento.EsperaMontaje(path, almacenamiento.abrir, al_agotar)

    def abrir_ventana(self, *args: str):
        """Lanza la ventana como proceso aparte («confusb --show RUTA»): al cerrarla se va de la memoria."""
        entorno = dict(os.environ)
        if self._token:
            entorno["XDG_ACTIVATION_TOKEN"] = entorno["DESKTOP_STARTUP_ID"] = self._token
            self._token = None
        try:
            hijo = subprocess.Popen([sys.executable, "-m", "confusb", *args], env=entorno, start_new_session=True,
                                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError as e:
            print(f"confusb: could not open the window: {e}", flush=True)
            return
        GLib.child_watch_add(GLib.PRIORITY_DEFAULT, hijo.pid, lambda *_: None)   # recoge su estado al terminar

    # ------------------------------------------------------ acciones de D-Bus
    def _al_detalle(self, _accion, valor):
        path = valor.get_string()
        self.desconectado(path)              # se acepta la oferta: aviso atendido
        self.abrir_ventana("--show", path)

    def _al_retirar(self, _accion, valor):
        for notificacion in valor.get_strv():
            self.withdraw_notification(notificacion)

    def _al_probar(self, _accion, _valor):
        for ruta in usbinfo.list_usb_devices():
            info = usbinfo.collect(ruta, with_lsusb=False)
            if not info.is_hub and info.vid not in IGNORED_VIDS:
                print(f"confusb: probando la notificación con {info.usb_id} {info.title}", flush=True)
                self.notificar(info, ruta)
                return
