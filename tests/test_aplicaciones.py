# SPDX-License-Identifier: GPL-3.0-or-later
"""Las aplicaciones relacionadas con un dispositivo: salen de lo que el dispositivo ES (una cámara web, un lector de
tarjetas…) y nunca de las palabras de su nombre; primero las instaladas y, si no hay ninguna, lo que ofrece «Software»."""
import os
import tempfile
import unittest
from unittest import mock

from confusb import aplicaciones, i18n, kb, resolver
from confusb.usbinfo import DeviceInfo, Interface


def escritorio(carpeta, ident, nombre, extra="", comentario=""):
    """Crea un .desktop en la carpeta y devuelve su ruta."""
    ruta = os.path.join(carpeta, f"{ident}.desktop")
    with open(ruta, "w", encoding="utf-8") as f:
        f.write(f"[Desktop Entry]\nType=Application\nName={nombre}\nExec={ident}\n")
        if comentario:
            f.write(f"Comment={comentario}\n")
        f.write(extra)
    return ruta


def dispositivo(titulo, clases, vendor="Acme", vid="1234", interfaces=()):
    return DeviceInfo(syspath="/sys/bus/usb/devices/1-9", product=titulo, vendor=vendor, vid=vid, pid="0001",
                      classes=set(clases), interfaces=list(interfaces))


def interfaz_hid(proto):
    return Interface(name="1-9:1.0", number="00", cls=0x03, subcls=1, proto=proto, label=None, driver=None,
                     modalias=None, modules=[], endpoints=[])


class Base(unittest.TestCase):
    def setUp(self):
        i18n.activar("en")
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.carpeta = self.tmp.name

    def instaladas(self):
        return aplicaciones.instaladas([self.carpeta])


class PruebasEntradas(Base):
    def test_lee_nombre_comentario_palabras_y_categorias(self):
        ruta = escritorio(self.carpeta, "org.gnome.Snapshot", "Camera",
                          "Keywords=picture;webcam;\nKeywords[es]=cámara web;\nCategories=AudioVideo;Video;\n"
                          "Name[es]=Cámara\n", "Take photos")
        e = aplicaciones.leer_entrada(ruta, ["es"])
        self.assertEqual((e.id, e.nombre, e.comentario), ("org.gnome.Snapshot", "Cámara", "Take photos"))
        self.assertEqual(e.palabras, {"picture", "webcam", "cámara web"})
        self.assertEqual(e.categorias, {"AudioVideo", "Video"})
        self.assertFalse(e.oculta)

    def test_lo_borrado_y_lo_que_no_es_una_aplicacion_no_cuenta(self):
        self.assertIsNone(aplicaciones.leer_entrada(escritorio(self.carpeta, "a", "A", "Hidden=true\n")))
        self.assertIsNone(aplicaciones.leer_entrada(self._tipo_enlace()))
        self.assertIsNone(aplicaciones.leer_entrada(os.path.join(self.carpeta, "no-existe.desktop")))

    def _tipo_enlace(self):
        ruta = os.path.join(self.carpeta, "enlace.desktop")
        with open(ruta, "w") as f:
            f.write("[Desktop Entry]\nType=Link\nName=Enlace\nURL=https://example.org\n")
        return ruta

    def test_solo_para_el_escritorio_que_se_usa(self):
        ruta = escritorio(self.carpeta, "panel", "Panel", "OnlyShowIn=GNOME;Unity;\n")
        with mock.patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": "KDE"}):
            self.assertIsNone(aplicaciones.leer_entrada(ruta))
        with mock.patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": "ubuntu:GNOME"}):
            self.assertIsNotNone(aplicaciones.leer_entrada(ruta))

    def test_la_primera_carpeta_manda(self):
        otra = tempfile.mkdtemp(dir=self.carpeta)
        escritorio(otra, "x", "De la otra carpeta")
        escritorio(self.carpeta, "x", "Del usuario")
        self.assertEqual(aplicaciones.instaladas([self.carpeta, otra])["x"].nombre, "Del usuario")


class PruebasPerfiles(unittest.TestCase):
    def test_cada_dispositivo_va_a_lo_que_es(self):
        casos = [(dispositivo("HD Web Camera", {0x01, 0x0E, 0xEF}), ["webcam"]),            # el micrófono es de la cámara
                 (dispositivo("Smartcard Reader", {0x0B}), ["tarjetas"]),
                 (dispositivo("DataTraveler", {0x08}), ["almacenamiento"]),
                 (dispositivo("Headset", {0x01, 0x03}), ["audio"]),
                 (dispositivo("Dongle", {0xE0}), ["bluetooth"]),
                 (dispositivo("Phone", {0xFF}), []),
                 (dispositivo("USB hub", {0x09}, ), [])]
        for info, esperado in casos:
            with self.subTest(info.product):
                self.assertEqual(aplicaciones.perfiles_de(info), esperado)

    def test_un_hub_no_tiene_aplicaciones_propias(self):
        hub = dispositivo("Webcam hub", {0x0E})
        hub.dev_class = 0x09
        self.assertEqual(aplicaciones.perfiles_de(hub), [])

    def test_teclado_y_raton_por_su_interfaz_y_el_nombre_manda(self):
        self.assertEqual(aplicaciones.perfiles_de(dispositivo("K120", {0x03}, interfaces=[interfaz_hid(1)])), ["teclado"])
        self.assertEqual(aplicaciones.perfiles_de(dispositivo("M90", {0x03}, interfaces=[interfaz_hid(2)])), ["raton"])
        # un ratón de juegos que también se presenta como teclado (las macros) es un ratón
        self.assertEqual(aplicaciones.perfiles_de(
            dispositivo("Gaming Mouse", {0x03}, interfaces=[interfaz_hid(1), interfaz_hid(2)])), ["raton"])
        self.assertEqual(aplicaciones.perfiles_de(dispositivo("Unifying receiver", {0x03}, interfaces=[
            interfaz_hid(1), interfaz_hid(2)])), ["teclado", "raton"])

    def test_todas_las_funciones_tienen_lo_que_hace_falta(self):
        for clave, perfil in kb.APLICACIONES.items():
            with self.subTest(clave):
                self.assertTrue(perfil["conocidas"])
                self.assertIsInstance(perfil["clases"], set)
                if perfil.get("sugerir", True):
                    self.assertTrue(perfil.get("buscar"), "sin qué buscar en Software")


class PruebasRelacionadas(Base):
    def test_las_conocidas_van_por_orden_y_las_de_otra_cosa_no_salen(self):
        escritorio(self.carpeta, "org.gnome.Cheese", "Cheese")
        escritorio(self.carpeta, "org.gnome.Snapshot", "Camera")
        escritorio(self.carpeta, "debbugs-web", "Debbugs Web")           # parecerse en el nombre no es estar relacionada
        escritorio(self.carpeta, "org.gnome.Calendar", "Web Calendar")
        r = aplicaciones.relacionadas(kb.APLICACIONES["webcam"], self.instaladas())
        self.assertEqual([e.id for e in r], ["org.gnome.Snapshot", "org.gnome.Cheese"])

    def test_obs_studio_es_de_la_camara_aunque_su_menu_no_lo_diga(self):
        """OBS Studio no declara palabras clave (solo «AudioVideo;Recorder»): se conoce por su id."""
        escritorio(self.carpeta, "com.obsproject.Studio", "OBS Studio", "Categories=AudioVideo;Recorder;\n")
        escritorio(self.carpeta, "org.gnome.SoundRecorder", "Sound Recorder", "Categories=AudioVideo;Recorder;\n")
        r = aplicaciones.relacionadas(kb.APLICACIONES["webcam"], self.instaladas())
        self.assertEqual([e.nombre for e in r], ["OBS Studio"])          # y una grabadora de sonido, no

    def test_tambien_las_que_declaran_en_sus_palabras_clave_que_son_para_esto(self):
        escritorio(self.carpeta, "gscriptor", "Gscriptor", "Keywords=smartcard;apdu;\n")
        escritorio(self.carpeta, "otro", "Otro", "Keywords=smartcard;\nNoDisplay=true\n")          # oculta: no
        escritorio(self.carpeta, "ajustes", "Ajustes", "Keywords=smartcard;\nCategories=Settings;\n")     # de configuración: no
        escritorio(self.carpeta, "nada", "Smartcard Wallpaper", "Keywords=fondos;\n")     # solo en el nombre: no
        r = aplicaciones.relacionadas(kb.APLICACIONES["tarjetas"], self.instaladas())
        self.assertEqual([e.id for e in r], ["gscriptor"])

    def test_las_conocidas_ocultas_cuentan_son_los_paneles_de_configuracion(self):
        escritorio(self.carpeta, "gnome-bluetooth-panel", "Bluetooth", "NoDisplay=true\nCategories=Settings;\n")
        r = aplicaciones.relacionadas(kb.APLICACIONES["bluetooth"], self.instaladas())
        self.assertEqual([e.nombre for e in r], ["Bluetooth"])

    def test_lo_de_un_fabricante_solo_para_ese_fabricante(self):
        escritorio(self.carpeta, "hplip", "HP Device Manager")
        self.assertEqual([e.id for e in aplicaciones.relacionadas(kb.APLICACIONES["impresora"], self.instaladas(), "03f0")],
                         ["hplip"])
        self.assertEqual(aplicaciones.relacionadas(kb.APLICACIONES["impresora"], self.instaladas(), "04a9"), [])


class PruebasGrupo(Base):
    def setUp(self):
        super().setUp()
        self.camara = dispositivo("HD Web Camera", {0x0E})

    def grupo(self, info, entradas=None):
        return resolver.aplicaciones_group(info, self.instaladas() if entradas is None else entradas)

    def test_enseña_las_instaladas_con_su_boton_de_abrir(self):
        escritorio(self.carpeta, "org.gnome.Snapshot", "Camera", comentario="Take photos")
        with mock.patch.object(aplicaciones.shutil, "which", return_value="/usr/bin/gio"):
            g = self.grupo(self.camara)
        self.assertEqual(g.title, "Related applications")
        (item,) = g.items
        self.assertEqual((item.title, item.desc, item.status), ("Camera", "Take photos", "Installed"))
        (accion,) = item.actions
        self.assertEqual((accion.label, accion.kind), ("Open", "launch"))
        self.assertEqual(accion.payload, ["gio", "launch", os.path.join(self.carpeta, "org.gnome.Snapshot.desktop")])

    def test_con_alguna_instalada_no_se_manda_a_software(self):
        escritorio(self.carpeta, "org.gnome.Snapshot", "Camera")
        with mock.patch.object(aplicaciones, "sugerencias", side_effect=AssertionError("no se busca en Software")):
            self.assertEqual(len(self.grupo(self.camara).items), 1)

    def test_sin_ninguna_instalada_va_a_software_a_por_la_adecuada(self):
        catalogo = {"org.gnome.Snapshot": aplicaciones.Candidata("org.gnome.Snapshot", "Camera", "Take photos"),
                    "io.github.webcamoid.Webcamoid": aplicaciones.Candidata("io.github.webcamoid.Webcamoid", "Webcamoid", "")}
        with mock.patch.object(aplicaciones, "_componente", side_effect=lambda i, entorno=None: catalogo.get(i)), \
                mock.patch.object(aplicaciones.shutil, "which", return_value="/usr/bin/algo"):
            g = self.grupo(self.camara)
        self.assertEqual([i.title for i in g.items], ["Camera", "Webcamoid", "Software"])
        self.assertIn("No installed application is meant for this device", g.subtitle)
        self.assertEqual(g.items[0].actions[0].payload, ["gnome-software", "--details=org.gnome.Snapshot"])
        self.assertEqual(g.items[-1].actions[0].payload, ["gnome-software", "--search=webcam"])

    def test_nunca_se_sugiere_por_el_nombre_ni_algo_de_un_fabricante(self):
        consultados = []
        with mock.patch.object(aplicaciones, "_componente", side_effect=lambda i, entorno=None: consultados.append(i)), \
                mock.patch.object(aplicaciones.shutil, "which", return_value="/usr/bin/algo"):
            self.grupo(dispositivo("HP LaserJet", {0x07}, vendor="HP", vid="03f0"))
        self.assertNotIn("hplip", consultados)
        self.assertEqual(consultados, ["gnome-printers-panel", "system-config-printer", "kcm_printer_manager"])

    def test_si_software_no_conoce_ninguna_solo_queda_buscar_en_software(self):
        with mock.patch.object(aplicaciones, "_componente", return_value=None), \
                mock.patch.object(aplicaciones.shutil, "which", return_value="/usr/bin/algo"):
            g = self.grupo(dispositivo("Smartcard Reader", {0x0B}))
        self.assertEqual([i.title for i in g.items], ["Software"])
        self.assertEqual(g.subtitle, "No installed application is meant for this device.")
        self.assertEqual(g.items[0].desc, "Search: «smartcard»")

    def test_sin_centro_de_software_ni_catalogo_no_se_enseña_nada(self):
        with mock.patch.object(aplicaciones.shutil, "which", return_value=None):
            self.assertIsNone(self.grupo(self.camara))

    def test_un_dispositivo_sin_aplicaciones_asociadas_no_lleva_el_grupo(self):
        for info in (dispositivo("Oppo N1", {0xFF}), dispositivo("USB hub", {0x09})):
            self.assertIsNone(self.grupo(info))

    def test_lo_que_no_se_puede_recomendar_solo_se_enseña_si_ya_esta_instalado(self):
        # un ratón/teclado y una cámara de fotos: sin aplicación «de siempre», no se ofrece nada que instalar
        self.assertIsNone(self.grupo(dispositivo("Camera", {0x06})))
        escritorio(self.carpeta, "org.gnome.Shotwell", "Shotwell")
        with mock.patch.object(aplicaciones.shutil, "which", return_value="/usr/bin/gio"):
            self.assertEqual([i.title for i in self.grupo(dispositivo("Camera", {0x06})).items], ["Shotwell"])


class PruebasCatalogo(unittest.TestCase):
    SALIDA = ("Identificado: org.gnome.Snapshot [desktop-application]\nNombre: Cámara\nResumen: Hacer fotos y vídeos\n"
              "Paquete: gnome-snapshot\nSitio web: https://apps.gnome.org/Snapshot/\n---\n")

    def ejecutar(self, rc, salida):
        return mock.patch.object(aplicaciones.subprocess, "run",
                                 return_value=mock.Mock(returncode=rc, stdout=salida, stderr=""))

    def test_lee_el_id_el_nombre_y_el_resumen_en_cualquier_idioma(self):
        with self.ejecutar(0, self.SALIDA):
            c = aplicaciones._componente("org.gnome.Snapshot")
        self.assertEqual((c.id, c.nombre, c.resumen), ("org.gnome.Snapshot", "Cámara", "Hacer fotos y vídeos"))

    def test_solo_aplicaciones_de_escritorio(self):
        with self.ejecutar(0, self.SALIDA.replace("desktop-application", "font")):
            self.assertIsNone(aplicaciones._componente("org.gnome.Snapshot"))

    def test_si_no_esta_en_el_catalogo_o_no_hay_appstream(self):
        with self.ejecutar(4, ""):
            self.assertIsNone(aplicaciones._componente("nada"))
        with mock.patch.object(aplicaciones.subprocess, "run", side_effect=FileNotFoundError):
            self.assertIsNone(aplicaciones._componente("nada"))

    def test_se_prueba_tambien_con_la_extension_desktop(self):
        llamadas = []

        def falso(cmd, **kw):
            llamadas.append(cmd[-1])
            return mock.Mock(returncode=0 if cmd[-1].endswith(".desktop") else 4,
                             stdout=self.SALIDA.replace("org.gnome.Snapshot", "org.gnome.Cheese.desktop"), stderr="")
        with mock.patch.object(aplicaciones.subprocess, "run", side_effect=falso):
            c = aplicaciones._componente("org.gnome.Cheese")
        self.assertEqual(llamadas, ["org.gnome.Cheese", "org.gnome.Cheese.desktop"])
        self.assertEqual(c.id, "org.gnome.Cheese.desktop")


if __name__ == "__main__":
    unittest.main()
