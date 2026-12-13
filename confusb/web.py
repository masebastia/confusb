# SPDX-License-Identifier: GPL-3.0-or-later
"""La interfaz web de confusb para servidores («confusb --web», unidad de sistema confusb-web.service). Sin GTK.

Un servidor HTTP pequeño (solo biblioteca estándar) que enseña en el navegador lo que la ventana: los dispositivos USB
conectados y su detalle, los puertos, la actividad en vivo, el procesador y la RAM, un registro de conexiones y, si se
permite, instalar lo que confusb sugiere (paquetes de apt, aplicaciones Flatpak) o lanzar sus diagnósticos.

Seguridad (esto es una puerta a un servidor, no un adorno):
  · No abre ningún puerto hasta que se habilita el acceso web (webconf.py), y por defecto solo en 127.0.0.1.
  · Todo exige una contraseña (token) que solo root puede leer (/etc/confusb/web.token), también en local: así solo
    el usuario con privilegios puede usarlo. Se entra con ella una vez y el navegador guarda una cookie de sesión.
  · Las acciones nunca reciben una orden del navegador: solo el identificador de una acción que el propio servidor
    ofreció antes (con paquetes que salieron del buscador de confusb). Se ejecutan de una en una y quedan en el
    registro del servicio (journalctl -u confusb-web).
  · Sin certificado el tráfico va en claro: por la red, mejor un túnel SSH, un proxy con TLS o certificado y clave.
"""
from __future__ import annotations

import hashlib
import hmac
import http.server
import json
import os
import re
import secrets
import signal
import socket
import subprocess
import threading
import time
from collections import deque
from urllib.parse import parse_qs, urlsplit

from . import (__version__, actividad, color, conexion, configuracion, fondosvg, funciones, i18n, iconos, jerarquia, paleta,
               paquetes, preferencias, puertos, resolver, sistema, sondas, usbinfo, webconf)
from .i18n import N_, _

INTERVALO = 2.0            # cada cuánto mira el servicio los dispositivos y lo que mueven
REPOSO = 10.0              # un dispositivo recién enchufado se vuelve a leer a los 3 y 10 s: el kernel aún enlaza drivers
MAX_CUERPO = 16 * 1024
SESION_S = 12 * 3600
INTENTOS = 5               # contraseñas erróneas por minuto y dirección antes de bloquear
SALIDA_MAX = 256 * 1024
IGNORADOS = {"1d6b"}       # los hubs raíz de Linux Foundation no cuentan como conexiones
RECURSOS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "recursos")
ESTATICOS = {"/": ("web/pagina.plantilla", "text/html; charset=utf-8"), "/app.js": ("web/app.js", "text/javascript; charset=utf-8"),
             "/lienzo.js": ("web/lienzo.js", "text/javascript; charset=utf-8"),
             "/ajustes.js": ("web/ajustes.js", "text/javascript; charset=utf-8"),
             "/estilo.css": ("web/estilo.css", "text/css; charset=utf-8"), "/logo.svg": ("logo.svg", "image/svg+xml"),
             "/icono.svg": ("icono.svg", "image/svg+xml")}
FONDOS = {"/fondo-oscuro.svg": True, "/fondo-claro.svg": False}       # el mismo fondo que la ventana, generado al pedirlo
# el emblema y el logo con los colores del tema claro (la ventana los recolorea igual: fondo.textura_svg)
RECOLOREADOS = {"/icono-claro.svg": "icono.svg", "/logo-claro.svg": "logo.svg"}
APLICACION = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_\-]*(\.[A-Za-z0-9][A-Za-z0-9_\-]*)+$")
CABECERAS = {
    "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
                               "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY", "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store", "Cross-Origin-Resource-Policy": "same-origin",
}

# Los textos de la página (el HTML y el JS no llevan ninguno): se traducen aquí, con el idioma del servicio
TEXTOS = {
    "registro": N_("Connection log"),
    "software": N_("Drivers and applications"), "volver": N_("Back"),
    "acceso": N_("Access to confusb"), "contrasena": N_("Access password"), "entrar": N_("Sign in"),
    "salir": N_("Sign out"), "mal": N_("Wrong password"), "demasiados": N_("Too many attempts. Try again in a minute."),
    "ninguno": N_("No USB devices connected"), "nuevo": N_("New device"), "conectado": N_("Connected"),
    "desconectado": N_("Disconnected"), "libre": N_("Free"),
    "ram": N_("RAM"), "trabajando": N_("Working…"),
    "buscando": N_("Searching for drivers and applications…"), "salida": N_("Command output"),
    "solo_lectura": N_("This server does not allow actions: the suggestions are read only."),
    "sin_conexion": N_("Connection with the server lost"), "error": N_("Error: {error}"),
    "ya_no_esta": N_("The device has been disconnected"), "lsusb": N_("lsusb -v output (full USB descriptors)"),
    "ajustes": N_("Settings"), "ajustes_tarjetas": N_("Cards"), "opacidad": N_("Card opacity"), "esquinas": N_("Corners"),
    "cristal": N_("Glass effect (the cards show the blurred background)"), "desenfoque": N_("Blur"),
    "color_titulo": N_("Title color"), "marco": N_("Frame"), "sombra": N_("Shadow under the cards"),
    "pie_tarjetas": N_("Show «View information →» on the cards"), "ver_actividad": N_("Show the device activity graph"),
    "ver_puertos": N_("Show the free USB ports"), "fondo_ventana": N_("Main window background"),
    "color_fondo": N_("Background color"), "restablecer": N_("Reset"), "cerrar": N_("Close"), "idioma": N_("Language"),
    "interfaces": N_("Interfaces"), "terminado": N_("Installation completed"), "fallo": N_("The installation failed"),
    "funciona_a": N_("Running at {speed}"), "mejoras": N_("Could be better connected"),
    "con_driver": N_("Has driver"),
    "tipo": N_("Type"), "puerto": N_("Port"), "driver": N_("Driver"), "configuracion": N_("Configuration"),
    "capacidad": N_("Capacity"), "ninguno_driver": N_("none"), "fabricante_desconocido": N_("Unknown manufacturer"),
    "ver_info": N_("View information →"), "subtitulo": N_("USB devices"), "administrador": N_("Running as administrator"),
    "no_administrador": N_("Not running as administrator"),
    "actualizar": N_("Refresh"), "actividad": N_("Device activity"), "puertos_libres": N_("Free USB ports"),
    "conectados_n": N_("Connected USB devices: {n}"), "izquierda": N_("Scroll left"), "derecha": N_("Scroll right"),
    "al_dispositivo": N_("To the device"), "del_dispositivo": N_("From the device"), "equipo": N_("Computer"),
    "todos_ocupados": N_("Every port is in use."), "peticiones": N_("{n} requests/s"),
    "conectado_a": N_("Plugged into"), "ubicacion": N_("Location"), "sin_indicar": N_("Not set"), "delante": N_("Front"),
    "detras": N_("Rear"), "en_el_hub": N_("On the hub «{name}»"), "mejoras_texto": N_(
        "These devices may work faster or more reliably with another port or another cable."),
    "nota_tipo": N_("The type is the speed the port supports. The computer does not report whether the connector "
                    "is A or C."),
    "nota_uso": N_("A port is shown once something has been plugged into it."),
    "sin_usar": N_("Ports not used yet: {n}"),
    "informacion": N_("Information"), "copiar": N_("Copy"), "copiar_ayuda": N_("Copy all the information to the clipboard"),
    "copiado": N_("Information copied to the clipboard"), "volver_ayuda": N_("Back to the list of devices"),
    "que_ofrece_hub": N_("What this hub offers"), "que_ofrece": N_("What it offers"),
    "colgado_del_hub": N_("Connected to this hub"), "hub_vacio": N_("Nothing is connected to this hub."),
    "integrado": N_("Built into the hub"),
    "interfaces_ayuda": N_("Each interface can have its own driver"),
    "interfaz_n": N_("Interface {number} · {label}"), "clase": N_("Class"), "subclase_protocolo": N_("Subclass / protocol"),
    "driver_enlazado": N_("Bound driver"), "modulos": N_("Kernel modules"), "no_hay": N_("none found"),
    "nodos": N_("Nodes created in the system"), "crudos": N_("Raw data"), "propiedades_udev": N_("udev properties ({n})"),
    "consejos": N_("Tips"), "leyendo_mas": N_("Reading more information from the device…"),
    "comprobando_config": N_("Checking what can be configured…"), "se_puede_configurar": N_("Can it be configured?"),
}


# ----------------------------------------------------------------------------------------------- datos


def nombre_clases(info: usbinfo.DeviceInfo) -> list[str]:
    return [_(usbinfo.CLASS_NAMES[c]) for c in sorted(info.classes) if c and c in usbinfo.CLASS_NAMES]


def _de_puerto(p: puertos.Puerto) -> dict:
    """Lo que la página cuenta de un puerto (lo mismo que la ventana: tipo, velocidad, dónde está y si se puede situar)."""
    return {"etiqueta": p.nombre_completo, "tipo": p.tipo, "velocidad": p.velocidad_texto, "libre": p.libre,
            "usb3": p.es_usb3, "funciona_a": puertos.nombre_velocidad(p.velocidad) if p.velocidad else "",
            "hub": (p.nombre_hub or p.hub) if p.externo else "", "id_hub": p.hub if p.externo else "",
            "clave": p.clave, "editable": puertos.es_editable(p), "ubicacion": puertos.lugar_elegido(p)}


def datos_puertos(lista: list[puertos.Puerto], infos: list[usbinfo.DeviceInfo]) -> dict:
    """La tarjeta «Puertos USB libres»: los libres que se pueden usar (los ocupados van en la tarjeta de su dispositivo)
    y cuántos hay; solo cuentan los que se han visto en uso (ver puertos.ajustar) y de los demás solo se dice cuántos
    son. Sin ningún puerto usable («hay» falso) no se ofrece la tarjeta."""
    r = puertos.resumir(lista)
    texto = _("{free} free of {total}").format(free=r.libres, total=r.total)
    if r.total_usb3:
        texto += " · " + _("USB 3: {free} free of {total}").format(free=r.libres_usb3, total=r.total_usb3)
    return {"resumen": texto, "hay": r.total > 0, "libres": [_de_puerto(p) for p in lista if p.libre],
            "hay_ubicables": any(puertos.es_editable(p) for p in lista),
            "sin_usar": sum(1 for p in lista if puertos.es_editable(p) and not p.fisico),
            "mejoras": [{"titulo": m.titulo, "texto": m.texto} for m in puertos.mejoras(infos, lista)]}


def _funcion(f: funciones.Funcion) -> dict:
    return {"clave": f.clave, "titulo": f.titulo, "resumen": f.resumen, "filas": [[k, v] for k, v in f.filas],
            "estado": _(f.estado) if f.estado else "", "nivel": resolver.nivel_estado(f.estado) if f.estado else ""}


def _nodo(n: jerarquia.Nodo) -> dict:
    """Un dispositivo del árbol de un hub, con lo que cuelga de él: lo que la página enseña en cada fila."""
    i = n.info
    return {"ruta": os.path.basename(i.syspath), "emoji": iconos.emoji_de(i), "titulo": i.title, "fabricante": i.vendor,
            "id": i.usb_id, "integrado": n.integrado,
            "funciones": [{"titulo": f.titulo, "resumen": f.resumen} for f in i.funciones],
            "hijos": [_nodo(h) for h in n.hijos]}


def datos_detalle(info: usbinfo.DeviceInfo) -> dict:
    """La página de información de un dispositivo (la «Information» de la ventana). Si es un hub, ya lleva lo que cuelga
    de él (jerarquia.completar) y lo que ofrece por dentro."""
    return {
        "ruta": os.path.basename(info.syspath), "id": info.usb_id, "titulo": info.title, "hub": info.is_hub,
        "emoji": iconos.emoji_de(info), "fabricante": info.vendor, "capacidad": info.capacidad,
        "puede_tardar": sondas.puede_tardar(info),
        "secciones": [{"titulo": t, "filas": [[k, v] for k, v in filas]} for t, filas in info.sections],
        "funciones": [_funcion(f) for f in info.funciones],
        "interfaces": [{"nombre": i.name, "numero": i.number, "etiqueta": i.label or usbinfo.class_name(i.cls),
                        "clase": usbinfo.class_name(i.cls),
                        "subclase_protocolo": f"0x{(i.subcls or 0):02x} / 0x{(i.proto or 0):02x}",
                        "controlador": i.driver or "", "modulos": i.modules, "modalias": i.modalias or "",
                        "endpoints": i.endpoints}
                       for i in info.interfaces],
        "nodos": [[s, n] for s, n in info.nodes], "lsusb": info.lsusb, "texto": info.as_text(),
        "propiedades": dict(sorted(info.props.items())),
    }


def datos_sondeo(info: usbinfo.DeviceInfo) -> dict:
    """Lo que dicen las sondas (el teléfono por ADB, el almacenamiento MTP, los atributos de udev): lo que no está en sysfs."""
    return {"resumen": info.resumen, "consejos": list(info.consejos),
            "secciones": [{"titulo": t, "filas": [[k, v] for k, v in filas]} for t, filas in info.extra],
            "crudos": [{"titulo": t, "texto": x} for t, x in info.crudos], "texto": info.as_text()}


def datos_software(grupo: resolver.Group, acciones: dict) -> dict:
    """Un grupo de sugerencias para el navegador. Cada acción que se puede ejecutar recibe un identificador que
    solo vale en este servidor: el navegador nunca manda una orden."""
    items = []
    for it in grupo.items:
        botones = []
        for a in it.actions:
            if a.kind == "url" and isinstance(a.payload, str) and a.payload.startswith(("https://", "http://")):
                botones.append({"etiqueta": a.label, "tipo": "url", "url": a.payload})
            elif a.kind in ("pkg", "flatpak", "capture") and a.enabled:
                ident = secrets.token_hex(8)
                acciones[ident] = (a.kind, a.payload, a.label)
                botones.append({"etiqueta": a.label, "tipo": a.kind, "id": ident})
        items.append({"titulo": it.title, "desc": it.desc, "estado": _(it.status) if it.status else "",
                      "nivel": resolver.nivel_estado(it.status), "acciones": botones})
    return {"titulo": grupo.title, "subtitulo": grupo.subtitle, "items": items}


# Las variables del CSS que cambian con un fondo de color liso, y de qué entrada de la paleta sale cada una (las mismas
# que lee la hoja de estilos para el tema oscuro y el claro: tests/test_web.py lo comprueba)
VARIABLES_PALETA = (("bg", "--bg"), ("bg2", "--bg2"), ("panel", "--panel"), ("panel_hover", "--panel-hover"),
                    ("border", "--borde"), ("text", "--texto"), ("dim", "--tenue"), ("ok", "--ok"), ("warn", "--aviso"),
                    ("danger", "--error"), ("icono", "--icono"), ("glass_border", "--borde-cristal"))


def datos_apariencia() -> dict:
    """Lo que ofrecen el selector de idioma y el diálogo de «Settings» de la página: las mismas opciones que la ventana de
    escritorio (preferencias.py), con el texto en el idioma del servicio. Los valores los guarda cada navegador."""
    return {"idiomas": [[c, bandera, nombre] for c, (bandera, nombre) in sorted(i18n.IDIOMAS.items())],
            "colores": [[k, _(t), c] for k, (t, c) in preferencias.COLORES.items()],
            "marcos": [[k, _(t)] for k, t in preferencias.MARCOS.items()],
            "fondos": [[k, _(t)] for k, t in preferencias.FONDOS.items()]}


def datos_paleta(fondo: str) -> dict:
    """La paleta que sale de un color de fondo liso (color.derivar), como la ventana: si el tema es oscuro o claro y los
    valores de las variables del CSS. La deducción es la del escritorio y no se repite en JavaScript."""
    oscuro = color.es_oscuro(fondo)
    p = {**(paleta.OSCURO if oscuro else paleta.CLARO), **color.derivar(fondo, oscuro)}
    v = {css: p[clave] for clave, css in VARIABLES_PALETA}
    v["--tarjeta-rgb"], v["--tarjeta-hover-rgb"] = (" ".join(str(n) for n in p[k]) for k in ("card", "card_hover"))
    v["--nodo"] = p["panel"] if oscuro else p["icono"]
    v["--bg-sec"] = color.fondo_secundario(p["bg"], p["bg2"], oscuro)
    return {"oscuro": oscuro, "variables": v}


def comando_de(tipo: str, carga) -> tuple[list[str], float] | None:
    """La orden que ejecuta una acción de las que ofrece el servidor, o None si no es una de las admitidas."""
    if tipo == "pkg" and isinstance(carga, list) and carga and all(isinstance(p, str) for p in carga):
        orden = paquetes.orden_instalar(carga)         # valida los nombres y usa el gestor de esta distribución
        return (orden, 900) if orden else None
    if tipo == "flatpak" and isinstance(carga, str) and APLICACION.match(carga):
        return ["flatpak", "install", "-y", "--noninteractive", "flathub", carga], 900
    if tipo == "capture" and isinstance(carga, list) and carga and all(isinstance(p, str) for p in carga):
        return list(carga), 40
    return None


# ------------------------------------------------------------------------------------------ vigilante


class Vigilante:
    """Mira cada pocos segundos qué dispositivos hay y cuánto mueven, y apunta las conexiones y desconexiones
    (así el registro está al día aunque nadie tenga la página abierta)."""

    def __init__(self, carpeta: str, reloj=time.time):
        os.makedirs(carpeta, mode=0o700, exist_ok=True)     # lleva números de serie: solo para su dueño
        self.carpeta = carpeta
        self.reloj = reloj
        self.registro = conexion.Registro(os.path.join(carpeta, "dispositivos.json"))
        self.bloqueo = threading.RLock()
        self.infos: dict[str, usbinfo.DeviceInfo] = {}
        self.vistos: dict[str, float] = {}         # cuándo se vio cada uno por primera vez
        self.releidos: dict[str, int] = {}         # cuántas relecturas de «asentamiento» lleva
        self.pendientes: dict[str, float] = {}     # enchufados hace menos de un ciclo: se espera a que se asienten
        self.tasas: dict[str, actividad.Tasa] = {}
        self.puertos: list[puertos.Puerto] = []          # con lo que se sabe de ellos (puertos.ajustar)
        self.puertos_crudos: list[puertos.Puerto] = []   # tal como los lee el sistema
        self.ruta_puertos = os.path.join(carpeta, "puertos.json")       # los que han tenido algo enchufado y dónde están
        self.seguimiento = actividad.Seguimiento()
        self.arrancado = False
        self.ruta_eventos = os.path.join(carpeta, "eventos.json")
        self.eventos: deque = deque(self._leer_eventos(), maxlen=200)
        self.parar = threading.Event()

    # ---------------------------------------------------------------- eventos
    def _leer_eventos(self) -> list[dict]:
        try:
            with open(self.ruta_eventos, encoding="utf-8") as f:
                datos = json.load(f)
            return [e for e in datos if isinstance(e, dict)][-200:] if isinstance(datos, list) else []
        except (OSError, ValueError):
            return []

    def _guardar_eventos(self):
        try:
            tmp = self.ruta_eventos + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(list(self.eventos), f, ensure_ascii=False)
            os.replace(tmp, self.ruta_eventos)
        except OSError:
            pass

    def _evento(self, tipo: str, info: usbinfo.DeviceInfo, nuevo: bool):
        e = {"t": round(self.reloj()), "tipo": tipo, "ruta": os.path.basename(info.syspath), "id": info.usb_id,
             "titulo": info.title, "nuevo": nuevo}
        self.eventos.append(e)
        print(f"confusb-web: {e['id']} {e['titulo']}: {tipo}" + (" (new)" if nuevo else ""), flush=True)

    # ------------------------------------------------------------------ ciclo
    @staticmethod
    def completar(info: usbinfo.DeviceInfo) -> usbinfo.DeviceInfo:
        """Lo que la ventana calcula al leer cada dispositivo y las tarjetas enseñan: si se puede configurar y lo que hace
        (el icono depende de ello). Si algo falla, la tarjeta sale sin ese dato."""
        for campo, calcular in (("nivel_config", configuracion.nivel_rapido), ("funciones", funciones.funciones_de)):
            try:
                setattr(info, campo, calcular(info))
            except Exception:  # noqa: BLE001
                pass
        return info

    def retraducir(self):
        """Los textos que cada dispositivo lleva calculados (lo que ofrece) están en el idioma de cuando se leyó: se
        calculan de nuevo."""
        with self.bloqueo:
            infos = list(self.infos.values())
        for info in infos:
            self.completar(info)

    def ciclo(self, listar=usbinfo.list_usb_devices, leer_info=usbinfo.collect):
        """Una pasada: altas, bajas, relecturas de los recién llegados, actividad y puertos."""
        ahora = self.reloj()
        rutas = {os.path.basename(r): r for r in listar()}
        primera = not self.arrancado
        if primera and not self.registro.existe:
            self.registro.sembrar(list(rutas.values()))        # lo que ya está conectado cuenta como conocido
        cambios = False
        with self.bloqueo:
            conocidos = set(self.infos)
        for nombre in sorted(set(rutas) - conocidos):
            if not primera and nombre not in self.pendientes:
                self.pendientes[nombre] = ahora                # se espera un ciclo: que el kernel enlace los drivers
                continue
            self.pendientes.pop(nombre, None)
            try:
                info = self.completar(leer_info(rutas[nombre], with_lsusb=False))
            except Exception as e:  # noqa: BLE001
                print(f"confusb-web: error reading {rutas[nombre]}: {e}", flush=True)
                continue
            with self.bloqueo:
                self.infos[nombre], self.vistos[nombre], self.releidos[nombre] = info, ahora, 2 if primera else 0
            if not primera and info.vid not in IGNORADOS:
                previo = self.registro.buscar(info)
                if not info.is_hub:
                    self.registro.anotar(info)
                self._evento("conectado", info, previo is None and not info.is_hub)
                cambios = True
        for nombre in list(self.pendientes):
            if nombre not in rutas:
                del self.pendientes[nombre]                    # se fue antes de asentarse
        for nombre in sorted(conocidos - set(rutas)):
            with self.bloqueo:
                info = self.infos.pop(nombre)
                for d in (self.vistos, self.releidos):
                    d.pop(nombre, None)
            if info.vid not in IGNORADOS:
                self._evento("desconectado", info, False)
                cambios = True
        for nombre in conocidos & set(rutas):                  # a los 3 y a los 10 s se vuelve a leer: ya hay drivers
            n = self.releidos.get(nombre, 2)
            if n < 2 and ahora - self.vistos[nombre] >= (3.0, REPOSO)[n]:
                try:
                    info = self.completar(leer_info(rutas[nombre], with_lsusb=False))
                    with self.bloqueo:
                        self.infos[nombre] = info
                except Exception:  # noqa: BLE001
                    pass
                self.releidos[nombre] = n + 1
        if cambios:
            self._guardar_eventos()
        with self.bloqueo:
            infos = list(self.infos.values())
        tasas = self.seguimiento.actualizar(infos)
        with self.bloqueo:
            self.tasas = tasas
        try:
            crudos = puertos.leer_puertos()
        except OSError:
            crudos = []
        self.poner_puertos(crudos)
        self.arrancado = True

    def poner_puertos(self, crudos: list[puertos.Puerto]):
        """Los puertos que se acaban de leer. Un puerto con algo enchufado es un conector de verdad y se apunta (lo seguirá
        siendo al desenchufar: el equipo declara líneas USB que no llevan conector y solo se ven usándolas)."""
        with self.bloqueo:
            datos = puertos.leer_datos(self.ruta_puertos)
            aprendidos = puertos.aprender(crudos, datos)
            if aprendidos != datos:
                puertos.escribir_datos(self.ruta_puertos, aprendidos)
            self.puertos_crudos = crudos
            self.puertos = puertos.ajustar(crudos, aprendidos)

    def situar_puerto(self, clave: str, lugar: str) -> bool:
        """Apunta dónde está un puerto del equipo: «front», «back» o «» (sin indicar). Falso si no es uno de los puertos
        que se pueden situar o si el lugar no es de los admitidos."""
        if lugar not in ("", *puertos.LUGARES_USUARIO):
            return False
        with self.bloqueo:
            if not any(p.clave == clave for p in puertos.editables(self.puertos_crudos)):
                return False
            datos = puertos.leer_datos(self.ruta_puertos)
            nuevos = puertos.limpiar(puertos.situar(datos, clave, lugar))
            if nuevos != datos:
                puertos.escribir_datos(self.ruta_puertos, nuevos)
            self.puertos = puertos.ajustar(self.puertos_crudos, puertos.aprender(self.puertos_crudos, nuevos))
        return True

    def correr(self):
        while not self.parar.is_set():
            try:
                self.ciclo()
            except Exception as e:  # noqa: BLE001
                print(f"confusb-web: error watching the devices: {e}", flush=True)
            self.parar.wait(INTERVALO)

    def arrancar(self):
        if not self.arrancado:
            self.ciclo()                  # el primer estado, antes de contestar a nadie
        threading.Thread(target=self.correr, daemon=True, name="vigilante").start()

    # --------------------------------------------------------------- consultas
    def info_de(self, nombre: str) -> usbinfo.DeviceInfo | None:
        with self.bloqueo:
            return self.infos.get(nombre)

    def estado(self) -> dict:
        with self.bloqueo:
            infos = list(self.infos.items())
            lista = list(self.puertos)
            en = {e.ocupante: p for p in lista for e in p.enlaces if e.ocupante}
            # Como la ventana: las tarjetas son los dispositivos enchufados al equipo (lo que cuelga de un hub va dentro de
            # su tarjeta, en árbol) y las dos mitades de un hub USB 3 son una sola tarjeta.
            nodos = jerarquia.construir([i for _n, i in infos if i.vid not in IGNORADOS], jerarquia.gemelos(lista))
            por_nombre: dict[str, jerarquia.Nodo] = {}
            pendientes = list(nodos)
            while pendientes:
                n = pendientes.pop()
                por_nombre[os.path.basename(n.info.syspath)] = n
                pendientes += n.hijos
            dispositivos = []
            for nombre, info in sorted(infos, key=lambda x: x[1].syspath):        # el orden de la ventana: el de sysfs
                t = self.tasas.get(info.syspath) or actividad.Tasa()
                p = en.get(nombre)
                nodo = por_nombre.get(nombre)
                dispositivos.append({
                    "ruta": nombre, "id": info.usb_id, "titulo": info.title, "fabricante": info.vendor,
                    "emoji": iconos.emoji_de(info), "raiz": info.vid in IGNORADOS,
                    "configuracion": _(configuracion.NIVELES[info.nivel_config]) if info.nivel_config in configuracion.NIVELES else "",
                    "hub": info.is_hub, "clases": nombre_clases(info), "drivers": info.drivers,
                    "controlador": usbinfo.tiene_controlador(info), "capacidad": info.capacidad,
                    "velocidad": puertos.nombre_velocidad(info.velocidad) if info.velocidad else "",
                    "puerto": _de_puerto(p) if p is not None and p.usable else None,
                    "gemelo": os.path.basename(nodo.gemelo.syspath) if nodo is not None and nodo.gemelo else "",
                    "n_puertos": info.n_puertos,
                    "arbol": [_nodo(h) for h in nodo.hijos] if nodo is not None and info.is_hub else [],
                    "cuenta": _("{used} of {total} ports in use").format(used=len(nodo.hijos), total=info.n_puertos)
                              if nodo is not None and info.is_hub else "",
                    "actividad": {"entrada": round(t.entrada), "salida": round(t.salida), "urbs": round(t.urbs, 1),
                                  "bytes": t.con_bytes},
                })
            eventos = list(self.eventos)[-50:][::-1]
        return {"dispositivos": dispositivos, "tarjetas": [os.path.basename(n.info.syspath) for n in nodos],
                "eventos": eventos, "puertos": datos_puertos(lista, [i for _n, i in infos])}


# ----------------------------------------------------------------------------- búsquedas y trabajos


class Busquedas:
    """Las sugerencias de controladores y aplicaciones de cada dispositivo (tardan: se buscan en segundo plano)."""

    def __init__(self, validez_s: float = 300.0, reloj=time.time):
        self.bloqueo = threading.Lock()
        self.por_ruta: dict[str, dict] = {}
        self.validez = validez_s
        self.reloj = reloj

    def obtener(self, nombre: str, info: usbinfo.DeviceInfo) -> dict:
        with self.bloqueo:
            b = self.por_ruta.get(nombre)
            if b and (not b["listo"] or self.reloj() - b["inicio"] < self.validez):
                return b
            b = {"inicio": self.reloj(), "grupos": [], "listo": False, "acciones": {}}
            self.por_ruta[nombre] = b
        threading.Thread(target=self._buscar, args=(b, info), daemon=True, name="busqueda").start()
        return b

    def _buscar(self, b: dict, info: usbinfo.DeviceInfo):
        def emitir(grupo: resolver.Group):
            d = datos_software(grupo, b["acciones"])
            with self.bloqueo:
                b["grupos"].append(d)

        try:
            resolver.resolve(info, emitir)
        except Exception as e:  # noqa: BLE001
            emitir(resolver.Group(_("Search error"), [resolver.Item(_("Error while querying"), str(e))]))
        finally:
            with self.bloqueo:
                b["listo"] = True

    def accion(self, nombre: str, ident: str):
        with self.bloqueo:
            b = self.por_ruta.get(nombre)
            return (b or {}).get("acciones", {}).get(ident)

    def olvidar(self, nombre: str):
        """Tira lo buscado de un dispositivo: lo siguiente que se pida se busca de nuevo (tras instalar algo, lo que se
        ve ha cambiado y no debe esperar a que caduque)."""
        with self.bloqueo:
            self.por_ruta.pop(nombre, None)

    def vaciar(self):
        """Tira todo lo buscado (cambió el idioma: lo ya buscado está en el anterior)."""
        with self.bloqueo:
            self.por_ruta.clear()

    def vista(self, b: dict) -> dict:
        with self.bloqueo:
            return {"listo": b["listo"], "grupos": list(b["grupos"])}


class Configuraciones(Busquedas):
    """¿Se puede configurar el dispositivo?: el veredicto con sus razones y los grupos de valores y herramientas de la
    pestaña «Configuration» de la ventana (configuracion.informe). Tardan poco, pero leen el sistema: en segundo plano."""

    def _buscar(self, b: dict, info: usbinfo.DeviceInfo):
        try:
            informe = configuracion.informe(info)
            b["nivel"] = informe.nivel
            b["razones"] = [texto for _nivel, texto in informe.evaluacion.razones]
            for grupo in informe.grupos:
                d = datos_software(grupo, b["acciones"])
                with self.bloqueo:
                    b["grupos"].append(d)
        except Exception as e:  # noqa: BLE001
            b["error"] = str(e)
        finally:
            with self.bloqueo:
                b["listo"] = True

    def vista(self, b: dict) -> dict:
        with self.bloqueo:
            nivel = b.get("nivel", "")
            return {"listo": b["listo"], "nivel": nivel, "error": b.get("error", ""),
                    "nivel_texto": _(configuracion.NIVELES[nivel]) if nivel in configuracion.NIVELES else "",
                    "nivel_estado": resolver.nivel_estado(configuracion.NIVELES[nivel]) if nivel in configuracion.NIVELES else "",
                    "razones": list(b.get("razones", ())), "grupos": list(b["grupos"])}


class Sondeos(Busquedas):
    """Las sondas de la ventana (sondas.py), que preguntan al propio aparato lo que sysfs no dice: pueden tardar unos
    segundos (un teléfono por ADB), así que van en segundo plano y la página las pide hasta que terminan."""

    def __init__(self, puertos_de, validez_s: float = 300.0, reloj=time.time):
        super().__init__(validez_s, reloj)
        self.puertos_de = puertos_de          # función: los puertos del equipo (para completar los hubs)

    def _buscar(self, b: dict, info: usbinfo.DeviceInfo):
        try:
            completa = jerarquia.completar(usbinfo.collect(info.syspath, with_lsusb=True), self.puertos_de())
            b["datos"] = datos_sondeo(sondas.completar(completa))
        except Exception as e:  # noqa: BLE001
            b["error"] = str(e)
        finally:
            with self.bloqueo:
                b["listo"] = True

    def vista(self, b: dict) -> dict:
        with self.bloqueo:
            return {"listo": b["listo"], "error": b.get("error", ""), **(b.get("datos") or {})}


class Trabajo:
    def __init__(self, titulo: str, cmd: list[str], reloj=time.time):
        self.id = secrets.token_hex(8)
        self.titulo, self.cmd = titulo, cmd
        self.estado = "ejecutando"          # ejecutando | hecho | error
        self.codigo: int | None = None
        self.salida = ""
        self.inicio = reloj()


class Trabajos:
    """Las acciones que se ejecutan: de una en una (apt ya no admitiría dos a la vez) y con su salida a la vista."""

    def __init__(self):
        self.bloqueo = threading.Lock()
        self.todos: dict[str, Trabajo] = {}
        self.activo: Trabajo | None = None

    def lanzar(self, titulo: str, cmd: list[str], timeout: float) -> Trabajo | None:
        with self.bloqueo:
            if self.activo is not None and self.activo.estado == "ejecutando":
                return None
            t = Trabajo(titulo, cmd)
            self.activo = t
            self.todos[t.id] = t
            while len(self.todos) > 20:
                del self.todos[next(iter(self.todos))]
        threading.Thread(target=self._ejecutar, args=(t, timeout), daemon=True, name="trabajo").start()
        return t

    @staticmethod
    def _ejecutar(t: Trabajo, timeout: float):
        entorno = {**os.environ, "DEBIAN_FRONTEND": "noninteractive", "LC_ALL": "C"}
        try:
            p = subprocess.Popen(t.cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                 text=True, errors="replace", env=entorno, start_new_session=True)
        except OSError as e:
            t.salida, t.codigo, t.estado = str(e), 127, "error"
            return
        timer = threading.Timer(timeout, lambda: _matar(p))
        timer.start()
        try:
            for linea in p.stdout:
                if len(t.salida) < SALIDA_MAX:
                    t.salida += linea
            t.codigo = p.wait()
        finally:
            timer.cancel()
            p.stdout.close()
        t.estado = "hecho" if t.codigo == 0 else "error"


def _matar(p: subprocess.Popen):
    try:
        os.killpg(p.pid, signal.SIGKILL)
    except OSError:
        pass


# ---------------------------------------------------------------------------------------- sesiones


class Sesiones:
    """Quién ha entrado. La contraseña (el token) se compara sin dar pistas por el tiempo; si se falla varias veces
    seguidas desde una dirección, se la hace esperar."""

    def __init__(self, token, reloj=time.time):
        self.token = token                  # función: devuelve el token actual
        self.reloj = reloj
        self.bloqueo = threading.Lock()
        self.activas: dict[str, tuple[float, str]] = {}   # sesión → (caduca, huella del token con el que entró)
        self.fallos: dict[str, deque] = {}

    def bloqueado(self, ip: str) -> bool:
        with self.bloqueo:
            f = self.fallos.get(ip)
            ahora = self.reloj()
            while f and ahora - f[0] > 60:
                f.popleft()
            return bool(f) and len(f) >= INTENTOS

    def comprobar(self, ip: str, dado) -> bool:
        """¿Es esa la contraseña? Anota los fallos de la dirección y, si no para de fallar, la bloquea un rato."""
        if self.bloqueado(ip):
            return False
        token = self.token() or ""
        correcto = isinstance(dado, str) and bool(token) and hmac.compare_digest(dado.strip().encode(), token.encode())
        with self.bloqueo:
            if correcto:
                self.fallos.pop(ip, None)
            else:
                self.fallos.setdefault(ip, deque()).append(self.reloj())
        return correcto

    def entrar(self, ip: str, dado) -> str | None:
        """Comprueba la contraseña y, si es correcta, abre una sesión: devuelve su identificador."""
        if not self.comprobar(ip, dado):
            return None
        with self.bloqueo:
            ahora = self.reloj()
            for sid, (caduca, _h) in list(self.activas.items()):
                if caduca < ahora:
                    del self.activas[sid]
            sid = secrets.token_urlsafe(32)
            self.activas[sid] = (ahora + SESION_S, self.huella())
            return sid

    def huella(self) -> str:
        return hashlib.sha256((self.token() or "").encode()).hexdigest()[:24]

    def valida(self, sid: str | None) -> bool:
        """¿Es una sesión abierta y vigente? Si se ha cambiado el token (confusb --web new-token) ya no vale ninguna."""
        if not sid:
            return False
        with self.bloqueo:
            actual = self.activas.get(sid)
            if actual is None or actual[0] < self.reloj() or actual[1] != self.huella():
                self.activas.pop(sid, None)
                return False
            return True

    def salir(self, sid: str | None):
        with self.bloqueo:
            self.activas.pop(sid or "", None)

    def cerrar_todas(self):
        with self.bloqueo:
            self.activas.clear()


# ------------------------------------------------------------------------------------- aplicación HTTP


class Aplicacion:
    """Todo lo que comparten las peticiones."""

    def __init__(self, conf: webconf.Configuracion, vigilante: Vigilante):
        self.conf = conf
        self.vigilante = vigilante
        self.sesiones = Sesiones(self.token)
        self.busquedas = Busquedas()
        self.configuraciones = Configuraciones()
        self.sondeos = Sondeos(lambda: vigilante.puertos_crudos)
        self.trabajos = Trabajos()
        self.cpu = sistema.procesador()

    def token(self) -> str:
        try:
            return self.conf.token() or ""
        except OSError:                 # sin permisos para crearlo: nadie puede entrar
            return ""

    def sistema(self) -> dict:
        usada, total = sistema.memoria()
        return {"version": __version__, "equipo": socket.gethostname(), "cpu": self.cpu, "ram": [usada, total],
                "acciones": bool(self.conf.acciones), "idioma": i18n.activo(),
                "administrador": sistema.es_administrador()}

    def textos(self) -> dict:
        return {k: _(v) for k, v in TEXTOS.items()}

    def cambiar_idioma(self, codigo: str):
        """Pasa el servicio a otro idioma y lo guarda en la configuración (como «confusb --web enable --lang»). Lo que el
        servidor tiene ya traducido (búsquedas, lo que ofrece cada dispositivo) se rehace en el idioma nuevo."""
        self.conf.guardar(idioma=codigo)
        i18n.activar(codigo)
        for cache in (self.busquedas, self.configuraciones, self.sondeos):
            cache.vaciar()
        self.vigilante.retraducir()


class Manejador(http.server.BaseHTTPRequestHandler):
    server_version = "confusb"

    def version_string(self) -> str:
        return "confusb"
    timeout = 20

    @property
    def app(self) -> Aplicacion:
        return self.server.app

    def log_message(self, formato, *args):       # el registro del servicio solo lleva lo importante (ver auditar)
        pass

    def auditar(self, texto: str):
        print(f"confusb-web: {self.client_address[0]}: {texto}", flush=True)

    # ------------------------------------------------------------------ respuestas
    def responder(self, codigo: int, cuerpo: bytes, tipo: str, extra: dict | None = None):
        self.send_response(codigo)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(cuerpo)))
        for k, v in {**CABECERAS, **(extra or {})}.items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(cuerpo)

    def json(self, datos, codigo: int = 200, extra: dict | None = None):
        self.responder(codigo, json.dumps(datos, ensure_ascii=False).encode(), "application/json; charset=utf-8", extra)

    def error(self, codigo: int, texto: str = ""):
        self.json({"error": texto or http.HTTPStatus(codigo).phrase}, codigo)

    # --------------------------------------------------------------- comprobaciones
    def host_valido(self) -> bool:
        """Con el servicio solo en local, se rechaza cualquier nombre que no sea el del propio equipo: así una página
        ajena no puede llegar hasta aquí haciendo que su nombre apunte a 127.0.0.1 (DNS rebinding)."""
        if not self.app.conf.local:
            return True
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0].strip("[]").lower()
        return host in ("localhost", "127.0.0.1", "::1")

    def sesion(self) -> str | None:
        for parte in (self.headers.get("Cookie") or "").split(";"):
            nombre, _s, valor = parte.strip().partition("=")
            if nombre == "confusb":
                return valor
        return None

    def autorizado(self) -> bool:
        bearer = (self.headers.get("Authorization") or "")
        if bearer.lower().startswith("bearer "):
            return self.app.sesiones.comprobar(self.client_address[0], bearer[7:])
        return self.app.sesiones.valida(self.sesion())

    def cuerpo_json(self) -> dict | None:
        if not (self.headers.get("Content-Type") or "").startswith("application/json"):
            return None
        if self.headers.get("X-Confusb") != "1":
            return None
        origen = self.headers.get("Origin")
        if origen and urlsplit(origen).netloc != self.headers.get("Host"):
            return None
        try:
            n = int(self.headers.get("Content-Length") or 0)
            if not 0 < n <= MAX_CUERPO:
                return None
            datos = json.loads(self.rfile.read(n))
        except (ValueError, OSError):
            return None
        return datos if isinstance(datos, dict) else None

    # --------------------------------------------------------------------- GET
    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        if not self.host_valido():
            return self.error(421, "Misdirected Request")
        url = urlsplit(self.path)
        if url.path in ESTATICOS:
            archivo, tipo = ESTATICOS[url.path]
            try:
                with open(os.path.join(RECURSOS, archivo), "rb") as f:
                    return self.responder(200, f.read(), tipo)
            except OSError:
                return self.error(404)
        if url.path in FONDOS:
            return self.responder(200, fondosvg.svg(FONDOS[url.path]).encode(), "image/svg+xml")
        if url.path in RECOLOREADOS:
            try:
                with open(os.path.join(RECURSOS, RECOLOREADOS[url.path]), encoding="utf-8") as f:
                    claro = f.read().replace("#3fb950", paleta.CLARO["brand"]).replace("#e6edf3", paleta.CLARO["text"])
            except OSError:
                return self.error(404)
            return self.responder(200, claro.encode(), "image/svg+xml")
        if url.path == "/api/textos":
            return self.json(self.app.textos())
        if not url.path.startswith("/api/"):
            return self.error(404)
        if not self.autorizado():
            return self.error(401)
        consulta = {k: v[0] for k, v in parse_qs(url.query).items()}
        ruta = {"/api/sesion": self.get_sesion, "/api/estado": self.get_estado, "/api/dispositivo": self.get_dispositivo,
                "/api/software": self.get_software, "/api/configuracion": self.get_configuracion,
                "/api/sondeo": self.get_sondeo, "/api/trabajo": self.get_trabajo,
                "/api/apariencia": self.get_apariencia, "/api/paleta": self.get_paleta}.get(url.path)
        if ruta is None:
            return self.error(404)
        ruta(consulta)

    def get_sesion(self, _c):
        self.json({"ok": True})

    def get_estado(self, _c):
        self.json({**self.app.sistema(), **self.app.vigilante.estado()})

    def get_apariencia(self, _c):
        self.json(datos_apariencia())

    def get_paleta(self, consulta):
        fondo = consulta.get("color", "")
        if not color.valido(fondo):
            return self.error(400)
        self.json(datos_paleta(fondo))

    def info(self, consulta: dict) -> usbinfo.DeviceInfo | None:
        return self.app.vigilante.info_de(consulta.get("ruta", ""))

    def get_dispositivo(self, consulta):
        info = self.info(consulta)
        if info is None:
            return self.error(404)
        try:
            completa = usbinfo.collect(info.syspath, with_lsusb=True)     # con lsusb -v entero (root lo lee todo)
            jerarquia.completar(completa, self.app.vigilante.puertos_crudos)      # lo que cuelga de un hub y lo que ofrece
        except Exception as e:  # noqa: BLE001
            return self.error(500, str(e))
        self.json(datos_detalle(completa))

    def get_software(self, consulta):
        info = self.info(consulta)
        if info is None:
            return self.error(404)
        self.json(self.app.busquedas.vista(self.app.busquedas.obtener(consulta["ruta"], info)))

    def get_configuracion(self, consulta):
        info = self.info(consulta)
        if info is None:
            return self.error(404)
        self.json(self.app.configuraciones.vista(self.app.configuraciones.obtener(consulta["ruta"], info)))

    def get_sondeo(self, consulta):
        info = self.info(consulta)
        if info is None:
            return self.error(404)
        self.json(self.app.sondeos.vista(self.app.sondeos.obtener(consulta["ruta"], info)))

    def get_trabajo(self, consulta):
        t = self.app.trabajos.todos.get(consulta.get("id", ""))
        if t is None:
            return self.error(404)
        self.json({"id": t.id, "titulo": t.titulo, "estado": t.estado, "codigo": t.codigo, "salida": t.salida})

    # -------------------------------------------------------------------- POST
    def do_POST(self):
        if not self.host_valido():
            return self.error(421, "Misdirected Request")
        url = urlsplit(self.path)
        datos = self.cuerpo_json()
        if datos is None:
            return self.error(400)
        if url.path == "/api/entrar":
            return self.post_entrar(datos)
        if not self.autorizado():
            return self.error(401)
        if url.path == "/api/salir":
            self.app.sesiones.salir(self.sesion())
            return self.json({"ok": True}, extra={"Set-Cookie": "confusb=; Max-Age=0; Path=/; HttpOnly; SameSite=Strict"})
        if url.path == "/api/accion":
            return self.post_accion(datos)
        if url.path == "/api/puerto":
            return self.post_puerto(datos)
        if url.path == "/api/idioma":
            return self.post_idioma(datos)
        self.error(404)

    def post_entrar(self, datos: dict):
        ip = self.client_address[0]
        if self.app.sesiones.bloqueado(ip):
            return self.error(429, "Too Many Requests")
        sid = self.app.sesiones.entrar(ip, datos.get("token"))
        if sid is None:
            self.auditar("failed sign-in")
            time.sleep(0.5)                  # frena la fuerza bruta aunque no se bloquee la dirección
            return self.error(401)
        self.auditar("signed in")
        cookie = f"confusb={sid}; Max-Age={SESION_S}; Path=/; HttpOnly; SameSite=Strict"
        if self.app.conf.https:
            cookie += "; Secure"
        self.json({"ok": True}, extra={"Set-Cookie": cookie})

    def post_puerto(self, datos: dict):
        """Dónde está un puerto del equipo (delante, detrás). Es un apunte de confusb, no toca el equipo; con el servidor en
        solo lectura (actions-off) tampoco se permite."""
        if not self.app.conf.acciones:
            return self.error(403, "Actions are not allowed")
        clave, lugar = datos.get("clave"), datos.get("lugar")
        if not isinstance(clave, str) or not isinstance(lugar, str):
            return self.error(400)
        if not self.app.vigilante.situar_puerto(clave, lugar):
            return self.error(404)
        self.auditar(f"port location: {clave} = {lugar or '-'}")
        self.json({"ok": True})

    def post_idioma(self, datos: dict):
        """El idioma del servicio (el de la página y el de todo lo que el servidor traduce). Se guarda en la configuración
        del servidor, así que con el servidor en solo lectura (actions-off) tampoco se permite."""
        if not self.app.conf.acciones:
            return self.error(403, "Actions are not allowed")
        codigo = datos.get("idioma")
        if not isinstance(codigo, str) or codigo not in i18n.IDIOMAS:
            return self.error(400)
        try:
            self.app.cambiar_idioma(codigo)
        except OSError as e:
            return self.error(500, str(e))
        self.auditar(f"language: {codigo}")
        self.json({"idioma": codigo})

    def post_accion(self, datos: dict):
        if not self.app.conf.acciones:
            return self.error(403, "Actions are not allowed")
        ruta, ident = datos.get("ruta"), datos.get("id")
        if not isinstance(ruta, str) or not isinstance(ident, str):
            return self.error(400)
        accion = self.app.busquedas.accion(ruta, ident) or self.app.configuraciones.accion(ruta, ident)
        if accion is None:
            return self.error(404)
        tipo, carga, etiqueta = accion
        orden = comando_de(tipo, carga)
        if orden is None:
            return self.error(400)
        t = self.app.trabajos.lanzar(etiqueta, orden[0], orden[1])
        if t is None:
            return self.error(409, "Another action is running")
        self.auditar("action: " + " ".join(orden[0]))
        self.app.busquedas.olvidar(ruta)          # lo que se ve (instalado o no) va a cambiar: la próxima vez se busca de nuevo
        self.app.configuraciones.olvidar(ruta)
        self.json({"trabajo": t.id})


class _HTTP(http.server.ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, direccion: str, puerto: int, app: Aplicacion):
        self.address_family = socket.AF_INET6 if ":" in direccion else socket.AF_INET
        self.app = app
        super().__init__((direccion, puerto), Manejador)

    def server_bind(self):
        if self.address_family == socket.AF_INET6:
            self.socket.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0 if self.server_address[0] == "::" else 1)
        super().server_bind()
