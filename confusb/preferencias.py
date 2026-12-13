# SPDX-License-Identifier: GPL-3.0-or-later
"""Preferencias de confusb (~/.config/confusb/ajustes.json), sin nada de GTK.

Las usan los dos procesos: la ventana (que las cambia y les añade el tema, en «ajustes.py») y el servicio que
vigila los USB (que solo las lee y no debe cargar la interfaz gráfica)."""
from __future__ import annotations

import json
import os

from gi.repository import GLib

from . import color, i18n
from .i18n import N_
from . import puertos as pt

COLORES = {
    "normal": (N_("Like the theme"), None),
    "azul": (N_("Blue"), "#4fa3ff"),
    "verde": (N_("Green"), "#3fb950"),
    "cian": (N_("Cyan"), "#39c5cf"),
    "violeta": (N_("Violet"), "#a78bfa"),
    "rosa": (N_("Pink"), "#f472b6"),
    "ambar": (N_("Amber"), "#e3b341"),
    "gris": (N_("Light gray"), "#a9b4bf"),
}
MARCOS = {
    "resaltado": N_("Highlighted (border and glow on hover)"),
    "suave": N_("Subtle (discreet border, no glow)"),
    "sin": N_("No frame"),
}
FONDOS = {
    "imagen": N_("Image (circuit board and logo)"),
    "color": N_("Solid color"),
}
PANELES = ("actividad", "puertos", "ninguno")     # lo que puede mostrar el panel de abajo de la ventana principal
AL_CONECTAR = {
    "ventana": N_("Open a window with the information"),
    "notificar": N_("Show a notification"),
    "nada": N_("Do nothing"),
}
ESQUEMA = 2   # 2: «al_conectar» pasa a «notificar» por defecto y se añaden «solo_nuevos» y «abrir_almacenamiento»
DEFECTOS = {"opacidad": 80, "titulo": "normal", "marco": "resaltado", "sombra": False, "esquinas": 12,
            "pie": True, "al_conectar": "notificar", "solo_nuevos": True, "abrir_almacenamiento": True,
            "actividad": True,   # la tarjeta «Actividad de los dispositivos» de la ventana principal
            "cristal": False,            # las tarjetas como cristal esmerilado: enseñan el fondo desenfocado
            "cristal_desenfoque": 18,    # cuánto se desenfoca (px)
            "panel_abajo": "actividad",   # qué tarjeta enseña el panel de abajo: «actividad», «puertos» o «ninguno»
            "puertos": True,     # la tarjeta «Puertos USB» (libres, ocupados y de qué tipo)
            "camara_auto": False,   # el servicio comprueba las cámaras y arregla lo que pueda (ver camara.py)
            "fondo": "imagen", "color_fondo": "#0a1120",   # color del fondo cuando «fondo» es «color»
            "idioma": "", "esquema": ESQUEMA}   # idioma "" = el del sistema



PUERTOS = "puertos.json"      # lo que se sabe de los puertos (junto a ajustes.json)


class Preferencias:
    def __init__(self):
        self.ruta = os.path.join(GLib.get_user_config_dir(), "confusb", "ajustes.json")
        self._sembrar()
        self.valores = dict(DEFECTOS)
        self._cargar()
        i18n.activar(self.idioma_efectivo)

    def recargar(self):
        """Vuelve a leer el fichero: lo puede haber cambiado la ventana, que es otro proceso."""
        self.valores = dict(DEFECTOS)
        self._cargar()
        i18n.activar(self.idioma_efectivo)

    # ---------------------------------------------------------- persistencia
    def _sembrar(self):
        """Un confusb reabierto como administrador tiene su propia carpeta de ajustes (la de root: así no deja en la del
        usuario archivos que este luego no pueda escribir) y parte de una copia de los del usuario."""
        origen = os.environ.get("CONFUSB_AJUSTES_ORIGEN")
        if not origen or os.path.abspath(origen) == os.path.abspath(self.ruta):
            return
        try:
            with open(origen, "rb") as f:
                datos = f.read()
            os.makedirs(os.path.dirname(self.ruta), exist_ok=True)
            with open(self.ruta, "wb") as f:
                f.write(datos)
        except OSError:
            pass
        try:                                  # y lo que se sabe de los puertos
            with open(os.path.join(os.path.dirname(origen), PUERTOS), "rb") as f:
                datos = f.read()
            with open(self.ruta_puertos, "wb") as f:
                f.write(datos)
        except OSError:
            pass

    def _cargar(self):
        try:
            with open(self.ruta, encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError):
            return
        if not isinstance(d, dict):
            return
        v = self.valores
        if isinstance(d.get("opacidad"), int):
            v["opacidad"] = max(20, min(100, d["opacidad"]))
        if isinstance(d.get("esquinas"), int):
            v["esquinas"] = max(0, min(24, d["esquinas"]))
        if isinstance(d.get("cristal_desenfoque"), int) and not isinstance(d["cristal_desenfoque"], bool):
            v["cristal_desenfoque"] = max(2, min(40, d["cristal_desenfoque"]))
        if d.get("panel_abajo") in PANELES:
            v["panel_abajo"] = d["panel_abajo"]
        elif d.get("actividad_plegada") is True:        # el ajuste de la 0.2.6: la actividad recogida
            v["panel_abajo"] = "ninguno"
        if d.get("titulo") in COLORES:
            v["titulo"] = d["titulo"]
        if d.get("marco") in MARCOS:
            v["marco"] = d["marco"]
        # Con el esquema 1 «ventana» era el valor por defecto y no se puede saber si se eligió: se pasa al nuevo.
        if d.get("al_conectar") in AL_CONECTAR and d.get("esquema", 1) >= ESQUEMA:
            v["al_conectar"] = d["al_conectar"]
        if d.get("fondo") in FONDOS:
            v["fondo"] = d["fondo"]
        if color.valido(d.get("color_fondo")):
            v["color_fondo"] = d["color_fondo"].lower()
        if d.get("idioma") in i18n.IDIOMAS:
            v["idioma"] = d["idioma"]
        if isinstance(d.get("puertos_usuario"), dict):             # de la 0.2.15 en desarrollo: ahora van en su fichero
            self._migrar_puertos(d["puertos_usuario"])
        for k in ("sombra", "pie", "solo_nuevos", "abrir_almacenamiento", "actividad", "cristal", "puertos", "camara_auto"):
            if isinstance(d.get(k), bool):
                v[k] = d[k]

    # ------------------------------------------------------- los puertos del usuario
    @property
    def ruta_puertos(self) -> str:
        return os.path.join(os.path.dirname(self.ruta), PUERTOS)

    def datos_puertos(self) -> dict:
        """Lo que se sabe de los puertos (clave → {«fisico», «lugar»}; ver «puertos.ajustar»), tal como está en el
        fichero ahora: lo escriben la ventana y el servicio, que son procesos distintos, así que no se guarda en memoria."""
        try:
            with open(self.ruta_puertos, encoding="utf-8") as f:
                return pt.limpiar(json.load(f))
        except (OSError, ValueError):
            return {}

    def modificar_puertos(self, cambio) -> dict:
        """Aplica `cambio` (una función de los datos de los puertos a unos nuevos) leyendo antes el fichero y guardándolo
        entero y de golpe, para no pisar lo que haya escrito el otro proceso. Devuelve los datos que quedan."""
        actual = self.datos_puertos()
        nuevo = pt.limpiar(cambio({k: dict(v) for k, v in actual.items()}))
        if nuevo != actual:
            self._escribir_puertos(nuevo)
        return nuevo

    def aprender_puertos(self, lista: list) -> dict:
        """Da por físicos los puertos donde hay algo enchufado (ver «puertos.aprender»). Devuelve los datos que quedan."""
        datos = self.datos_puertos()
        if pt.aprender(lista, datos) == datos:
            return datos
        return self.modificar_puertos(lambda d: pt.aprender(lista, d))

    def _escribir_puertos(self, datos: dict):
        try:
            os.makedirs(os.path.dirname(self.ruta_puertos), exist_ok=True)
            temporal = f"{self.ruta_puertos}.{os.getpid()}.tmp"
            with open(temporal, "w", encoding="utf-8") as f:
                json.dump(datos, f, indent=2)
            os.replace(temporal, self.ruta_puertos)
        except OSError:
            pass  # lo aprendido vale para esta sesión aunque no se pueda guardar

    def _migrar_puertos(self, antiguos: dict):
        """Lo que se dijo de los puertos en «ajustes.json» (la 0.2.15 en desarrollo) pasa a su fichero, si este no existe."""
        if not os.path.exists(self.ruta_puertos):
            datos = pt.limpiar(antiguos)
            if datos:
                self._escribir_puertos(datos)

    def _guardar(self):
        try:
            os.makedirs(os.path.dirname(self.ruta), exist_ok=True)
            with open(self.ruta, "w", encoding="utf-8") as f:
                json.dump(self.valores, f, indent=2)
        except OSError:
            pass  # los ajustes valen para esta sesión aunque no se puedan guardar

    # --------------------------------------------------------------- lectura
    def __getattr__(self, nombre):
        valores = self.__dict__.get("valores", {})
        if nombre in valores:
            return valores[nombre]
        raise AttributeError(nombre)

    @property
    def idioma_efectivo(self) -> str:
        """El idioma elegido o, si no se ha elegido ninguno, el del sistema."""
        return self.valores["idioma"] or i18n.idioma_del_sistema()

    # ----------------------------------------------------------------- cambio
    def cambiar(self, **kw):
        self.valores.update(kw)
        self._guardar()
        if "idioma" in kw:
            i18n.activar(self.idioma_efectivo)

    def restablecer(self):
        # El idioma elegido no es de aspecto: se conserva (lo que se sabe de los puertos está en otro fichero)
        self.valores = {**DEFECTOS, "idioma": self.valores["idioma"]}
        self._guardar()
