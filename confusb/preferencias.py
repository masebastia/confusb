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
from .puertos import LUGARES_USUARIO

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
            "puertos_usuario": {},   # lo que el usuario dice de sus puertos: clave → {"fisico": False, "lugar": "front"|"back"} (ver puertos.ajustar)
            "camara_auto": False,   # el servicio comprueba las cámaras y arregla lo que pueda (ver camara.py)
            "fondo": "imagen", "color_fondo": "#0a1120",   # color del fondo cuando «fondo» es «color»
            "idioma": "", "esquema": ESQUEMA}   # idioma "" = el del sistema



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
        if isinstance(d.get("puertos_usuario"), dict):
            v["puertos_usuario"] = self._puertos_usuario(d["puertos_usuario"])
        for k in ("sombra", "pie", "solo_nuevos", "abrir_almacenamiento", "actividad", "cristal", "puertos", "camara_auto"):
            if isinstance(d.get(k), bool):
                v[k] = d[k]

    @staticmethod
    def _puertos_usuario(datos: dict) -> dict:
        """Solo lo válido de lo que hay en el fichero: claves razonables con «fisico» (False) y/o «lugar» conocido."""
        salida = {}
        for clave, d in list(datos.items())[:256]:
            if not isinstance(clave, str) or not 0 < len(clave) <= 120 or not isinstance(d, dict):
                continue
            limpio = {}
            if d.get("fisico") is False:
                limpio["fisico"] = False
            if d.get("lugar") in LUGARES_USUARIO:
                limpio["lugar"] = d["lugar"]
            if limpio:
                salida[clave] = limpio
        return salida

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
        # El idioma elegido y lo que el usuario ha dicho de sus puertos (qué son físicos y dónde están) no son de
        # aspecto: se conservan
        self.valores = {**DEFECTOS, "idioma": self.valores["idioma"], "puertos_usuario": self.valores["puertos_usuario"]}
        self._guardar()
