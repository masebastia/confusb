# SPDX-License-Identifier: GPL-3.0-or-later
"""Reabrir confusb como administrador. Sin GTK.

Una aplicación gráfica no puede teclear la contraseña de sudo, así que se prueba primero «sudo -n» (sin pedirla: vale si
el usuario la tiene desactivada o la acaba de poner) y, si no, «pkexec», que la pide con su propio diálogo.

El proceso elevado:
  · arranca con su propia carpeta de ajustes y datos (la de root), no con la del usuario, para no dejar en ella
    archivos de root que luego el usuario no pueda escribir; los ajustes del usuario los toma como punto de partida
    (CONFUSB_AJUSTES_ORIGEN, ver preferencias.py);
  · avisa de que ya tiene ventana escribiendo MARCA en su salida: es lo que espera la ventana original para cerrarse;
  · no ve la sesión del usuario (no es suyo su bus de D-Bus ni sus ajustes de GNOME), así que no sabe si el sistema está en
    tema claro u oscuro: la ventana original se lo dice (ESQUEMA). Y las aplicaciones que abre (los ajustes de sonido, una
    cámara…) las abre como el usuario, no como root (`como_usuario`).
Si el usuario cancela la autorización o falla, el proceso termina sin MARCA y la ventana original sigue abierta."""
from __future__ import annotations

import os
import pwd
import shutil
import subprocess
import sys
import tempfile
import threading
from typing import Callable

from . import sandbox

MARCA = "CONFUSB-LISTO"
AVISAR = "CONFUSB_AVISAR_LISTO"          # variable que pide al proceso elevado que escriba MARCA
ORIGEN = "CONFUSB_AJUSTES_ORIGEN"        # ajustes del usuario que se copian al arrancar como administrador
ESQUEMA = "CONFUSB_ESQUEMA"              # «dark» o «light»: el tema que tiene el sistema del usuario (root no lo ve)
USUARIO = "CONFUSB_USUARIO"              # el uid del usuario que reabrió confusb como administrador

# Lo que necesita una ventana de GTK para abrirse en la sesión del usuario y verse en su idioma
_VARIABLES = ("DISPLAY", "WAYLAND_DISPLAY", "XDG_RUNTIME_DIR", "XAUTHORITY", "XDG_SESSION_TYPE", "XDG_CURRENT_DESKTOP",
              "GDK_BACKEND", "GDK_SCALE", "GDK_DPI_SCALE", "GTK_THEME", "LANG", "LANGUAGE", "CONFUSB_APP_ID")
# Las carpetas del usuario, que el proceso de root no debe usar
_CARPETAS_USUARIO = ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME", "XDG_STATE_HOME")


def _sudo_sin_clave() -> bool:
    try:
        return subprocess.run(["sudo", "-n", "true"], capture_output=True, timeout=5).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def metodo() -> list[str] | None:
    """El comando que antecede al programa para ejecutarlo como administrador, o None si no hay manera."""
    if sandbox.en_flatpak():              # un sandbox no pide permisos al sistema: sin sudo ni pkexec
        return None
    if shutil.which("sudo") and _sudo_sin_clave():
        return ["sudo", "-n"]
    if shutil.which("pkexec"):
        return ["pkexec"]
    return None


def programa(argumentos: tuple[str, ...] = ("--devices",)) -> list[str]:
    """Cómo se arranca confusb con esos argumentos (por defecto la ventana, «--devices»; sin argumentos arrancaría el
    servicio): el ejecutable instalado o, en una copia de trabajo, «python3 -m confusb»."""
    instalado = shutil.which("confusb")
    if instalado and os.path.basename(sys.argv[0]) == "confusb":
        return [os.path.realpath(sys.argv[0]) if os.path.exists(sys.argv[0]) else instalado, *argumentos]
    return [sys.executable, "-m", "confusb", *argumentos]


def _pythonpath() -> str | None:
    """En una copia de trabajo (fuera de /usr) el proceso elevado tiene que encontrar el mismo código."""
    carpeta = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return None if carpeta.startswith("/usr/") else carpeta


def orden(prefijo: list[str], ajustes_usuario: str, entorno: dict[str, str] | None = None,
          esquema: str | None = None) -> list[str]:
    """El comando completo: prefijo + env con lo necesario + programa. `esquema` es el tema del usuario («dark» o
    «light»), que el proceso de root no puede averiguar por sí mismo."""
    entorno = os.environ if entorno is None else entorno
    env = shutil.which("env") or "/usr/bin/env"
    cmd = [*prefijo, env]
    for nombre in _CARPETAS_USUARIO:
        cmd += ["-u", nombre]
    valores = {n: entorno[n] for n in _VARIABLES if entorno.get(n)}
    valores.update({n: v for n, v in entorno.items() if n.startswith("LC_") and v})
    valores["HOME"] = pwd.getpwuid(0).pw_dir
    valores[AVISAR] = "1"
    valores[ORIGEN] = ajustes_usuario
    valores[USUARIO] = str(os.getuid())
    if esquema in ("dark", "light"):
        valores[ESQUEMA] = esquema
    valores["PYTHONDONTWRITEBYTECODE"] = "1"    # que root no deje archivos suyos en la carpeta del código del usuario
    ruta = _pythonpath()
    if ruta:
        valores["PYTHONPATH"] = ruta
    cmd += [f"{n}={v}" for n, v in sorted(valores.items())]
    return cmd + programa()


def orden_web(prefijo: list[str], argumentos: list[str]) -> list[str]:
    """El comando para ejecutar «confusb --web …» como administrador (ver webconf.py): sin nada del usuario ni de su
    sesión, solo lo que hace falta para encontrar el código."""
    cmd = [*prefijo, shutil.which("env") or "/usr/bin/env"]
    for nombre in _CARPETAS_USUARIO:
        cmd += ["-u", nombre]
    valores = {"HOME": pwd.getpwuid(0).pw_dir, "PYTHONDONTWRITEBYTECODE": "1"}
    ruta = _pythonpath()
    if ruta:
        valores["PYTHONPATH"] = ruta
    cmd += [f"{n}={v}" for n, v in sorted(valores.items())]
    return cmd + programa(("--web", *argumentos))


def ejecutar_web(argumentos: list[str], cmd: list[str] | None = None, espera: float = 180.0) -> tuple[int, str, str] | None:
    """Ejecuta «confusb --web ARGUMENTOS» como administrador y espera a que termine: (código, salida, errores).
    None si no hay manera de pedir permisos. Con pkexec esto espera a que el usuario teclee su contraseña en el
    diálogo: hay que llamarlo desde un hilo. «cmd» solo es para las pruebas."""
    if cmd is None:
        prefijo = metodo()
        if prefijo is None:
            return None
        cmd = orden_web(prefijo, argumentos)
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=espera, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return 124, "", ""
    except OSError as e:
        return 127, "", str(e)
    return r.returncode, r.stdout.strip(), r.stderr.strip()


def lanzar(al_listo: Callable[[], None], al_fallar: Callable[[int, str], None], ajustes_usuario: str = "",
           cmd: list[str] | None = None, esquema: str | None = None) -> bool:
    """Arranca confusb como administrador. Devuelve False si no hay manera de pedir permisos. Si no, espera en
    otro hilo: al_listo() cuando el proceso elevado ya tiene ventana; al_fallar(código, texto) si termina antes
    (autorización cancelada o denegada). Ambas se llaman desde ese hilo. «cmd» solo es para las pruebas."""
    if cmd is None:
        prefijo = metodo()
        if prefijo is None:
            return False
        cmd = orden(prefijo, ajustes_usuario, esquema=esquema)
    errores = tempfile.TemporaryFile()      # un archivo y no una tubería: el proceso sigue vivo cuando esta ventana se cierra
    try:
        proceso = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=errores, text=True,
                                   start_new_session=True)
    except OSError:
        errores.close()
        return False

    def esperar():
        listo = False
        for linea in proceso.stdout:
            if linea.strip() == MARCA and not listo:
                listo = True
                al_listo()
        proceso.stdout.close()
        codigo = proceso.wait()
        if not listo:
            errores.seek(0)
            al_fallar(codigo, errores.read().decode("utf-8", "replace").strip())
        errores.close()

    threading.Thread(target=esperar, daemon=True).start()
    return True


def esquema_forzado() -> str | None:
    """El tema que la ventana original dijo que tiene el sistema («dark» o «light»), o None si no se dijo."""
    valor = os.environ.get(ESQUEMA)
    return valor if valor in ("dark", "light") else None


def como_usuario(cmd: list[str]) -> list[str]:
    """El comando para abrir una aplicación (el panel de sonido, una cámara…) desde la ventana. Si confusb se reabrió
    como administrador, la aplicación se abriría como root, con los ajustes de root y sin ver el sonido ni la sesión del
    usuario: se abre como el usuario que lo reabrió. Si no, el mismo comando."""
    uid = os.environ.get(USUARIO, "")
    if os.geteuid() != 0 or not uid.isdigit() or int(uid) == 0:
        return cmd
    runuser = shutil.which("runuser")
    try:
        nombre = pwd.getpwuid(int(uid)).pw_name
    except KeyError:
        return cmd
    if not runuser:
        return cmd
    ejecucion = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{uid}"
    return [runuser, "-u", nombre, "--", shutil.which("env") or "/usr/bin/env",
            f"DBUS_SESSION_BUS_ADDRESS=unix:path={ejecucion}/bus", *cmd]


def avisar_listo():
    """Lo llama el proceso elevado cuando ya tiene ventana (solo si la ventana original lo ha pedido)."""
    if not os.environ.pop(AVISAR, None):
        return
    try:
        print(MARCA, flush=True)
        sys.stdout = open(os.devnull, "w")      # la ventana original se va: la tubería se cierra y no debe romper nada
    except OSError:
        pass
