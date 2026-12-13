# SPDX-License-Identifier: GPL-3.0-or-later
"""Las pruebas no deben leer ni escribir la configuración de quien las ejecuta (~/.config/confusb): hay pruebas que
arrancan la aplicación de verdad y la aplicación apunta lo que aprende (los puertos que se usan). Se les da una carpeta
de configuración vacía y propia, que se borra al terminar. Va aquí porque hay que hacerlo antes de que nada la lea."""
import atexit
import os
import shutil
import tempfile

_CONFIG = tempfile.mkdtemp(prefix="confusb-pruebas-")
os.environ["XDG_CONFIG_HOME"] = _CONFIG
atexit.register(shutil.rmtree, _CONFIG, True)

# Las pruebas de lo que se ofrece instalar esperan los nombres de paquete de Debian (apt): que no dependan de la distribución
# en la que se ejecutan. Las de paquetes.py eligen el gestor por sí mismas.
os.environ.setdefault("CONFUSB_GESTOR", "apt")
