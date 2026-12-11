# SPDX-License-Identifier: GPL-3.0-or-later
"""El diagnóstico de la cámara: en qué paso se pierde entre el kernel y las aplicaciones y qué arreglo propone cada
fallo. Con el sistema simulado; el caso real que lo motivó (PipeWire la tiene pero el portal no se la enseña a las
aplicaciones) es «test_el_portal_no_la_ve»."""
import unittest
from unittest import mock

from confusb import camara, i18n
from confusb.camara import DUDA, MAL, OK
from confusb.usbinfo import DeviceInfo

# Un nodo de PipeWire como lo da pw-dump (recortado a lo que se lee), el de una cámara real
NODO_CAMARA = {
    "id": 37, "type": "PipeWire:Interface:Node",
    "info": {"props": {
        "media.class": "Video/Source", "media.role": "Camera", "api.v4l2.path": "/dev/video0",
        "api.v4l2.cap.driver": "uvcvideo", "device.vendor.id": "0x05a3", "device.product.id": "0x9331",
        "node.description": "HD Web Camera (V4L2)", "node.name": "v4l2_input.pci-0000_08_00.4-usb-0_1_1.0"}},
}
RUIDO = [
    {"id": 1, "type": "PipeWire:Interface:Core", "info": {"props": {}}},
    {"id": 58, "type": "PipeWire:Interface:Node", "info": {"props": {"media.class": "Audio/Source",
                                                                      "node.description": "Camera Mono"}}},
    {"id": 99, "type": "PipeWire:Interface:Client", "info": None},
]
VISTO_POR_EL_PORTAL = {"nombre": "HD Web Camera (V4L2)", "vid": "0x05a3", "pid": "0x9331"}


def camara_usb() -> DeviceInfo:
    i = DeviceInfo("/sys/devices/usb5/5-1", vid="05a3", pid="9331")
    i.classes = {0x0E, 0x01}
    i.nodes = [("media", "/dev/media0"), ("video4linux", "/dev/video0"), ("video4linux", "/dev/video1")]
    return i


class SistemaFalso:
    """Lo que ve el diagnóstico, parcheable por pruebas. Por defecto, una cámara que funciona."""

    def __init__(self, caso):
        self.tipos = {"/dev/video0": "captura", "/dev/video1": "otro"}
        self.parados = []
        self.volcado = [*RUIDO, NODO_CAMARA]
        self.portal = {"presente": True, "vistos": [VISTO_POR_EL_PORTAL]}
        parches = [
            mock.patch.object(camara, "tipo_de_nodo", lambda ruta: self.tipos[ruta]),
            mock.patch.object(camara, "servicios_parados", lambda: self.parados),
            mock.patch.object(camara, "volcado_pipewire", lambda: self.volcado),
            mock.patch.object(camara, "ver_portal", lambda: self.portal),
        ]
        for p in parches:
            p.start()
            caso.addCleanup(p.stop)


class PruebasDiagnostico(unittest.TestCase):
    def setUp(self):
        i18n.activar("en")
        self.addCleanup(i18n.activar, "en")
        self.sistema = SistemaFalso(self)
        self.info = camara_usb()

    def estados(self):
        return {p.clave: p.estado for p in camara.diagnosticar(self.info).pruebas}

    def test_todo_bien(self):
        d = camara.diagnosticar(self.info)
        self.assertEqual([p.clave for p in d.pruebas], ["nodos", "permisos", "servicios", "pipewire", "portal"])
        self.assertEqual({p.estado for p in d.pruebas}, {OK})
        self.assertEqual((d.estado, d.arreglos), (OK, []))
        self.assertIn("/dev/video0", d.pruebas[0].detalle)             # el nodo de captura, no el de metadatos
        self.assertNotIn("/dev/video1", d.pruebas[0].detalle)

    def test_el_portal_no_la_ve(self):
        """El caso real: el sistema y PipeWire tienen la cámara y aun así las aplicaciones no la ven."""
        self.sistema.portal = {"presente": True, "vistos": []}
        d = camara.diagnosticar(self.info)
        self.assertEqual({p.clave: p.estado for p in d.pruebas},
                         {"nodos": OK, "permisos": OK, "servicios": OK, "pipewire": OK, "portal": MAL})
        self.assertEqual(d.estado, MAL)
        self.assertEqual(d.arreglos, ["wireplumber", "pipewire"])       # primero el que menos molesta

    def test_el_portal_enseña_otra_camara_pero_no_esta(self):
        self.sistema.portal = {"presente": True, "vistos": [{"nombre": "Otra", "vid": "0x1234", "pid": "0x0001"}]}
        self.assertEqual(self.estados()["portal"], MAL)

    def test_si_el_portal_no_dice_de_quien_es_cada_camara_basta_con_que_haya_alguna(self):
        self.sistema.portal = {"presente": True, "vistos": [{"nombre": "Cámara", "vid": "", "pid": ""}]}
        self.assertEqual(self.estados()["portal"], OK)

    def test_el_portal_dice_que_no_hay_camara(self):
        self.sistema.portal = {"presente": False, "vistos": []}
        self.assertEqual(self.estados()["portal"], MAL)

    def test_sin_poder_mirar_el_portal_no_se_acusa_a_nadie(self):
        for portal in (None, {"presente": None, "vistos": None, "error": "sin GStreamer"}):
            self.sistema.portal = portal
            self.assertEqual(self.estados()["portal"], DUDA)
            self.assertEqual(camara.diagnosticar(self.info).arreglos, [])

    def test_pipewire_no_ofrece_la_camara(self):
        self.sistema.volcado = list(RUIDO)
        d = camara.diagnosticar(self.info)
        self.assertEqual([p.clave for p in d.pruebas][-1], "pipewire")     # no se sigue: el portal no puede verla
        self.assertEqual(d.pruebas[-1].estado, MAL)
        self.assertEqual(d.arreglos, ["wireplumber", "pipewire"])

    def test_pipewire_ofrece_otra_camara_pero_no_esta(self):
        otra = {**NODO_CAMARA, "info": {"props": {**NODO_CAMARA["info"]["props"], "api.v4l2.path": "/dev/video8",
                                                  "device.vendor.id": "0x1234"}}}
        self.sistema.volcado = [*RUIDO, otra]
        self.assertEqual(self.estados()["pipewire"], MAL)

    def test_se_reconoce_por_vid_pid_aunque_cambie_el_nodo(self):
        """P. ej. la cámara de libcamera o un /dev/videoN distinto tras reconectar."""
        otro_nodo = {**NODO_CAMARA, "info": {"props": {**NODO_CAMARA["info"]["props"], "api.v4l2.path": "/dev/video4"}}}
        self.sistema.volcado = [otro_nodo]
        self.assertEqual(self.estados()["pipewire"], OK)

    def test_sin_las_herramientas_de_pipewire_no_se_sabe(self):
        self.sistema.volcado = None
        self.assertEqual(self.estados()["pipewire"], DUDA)

    def test_servicios_parados_se_arrancan_y_no_se_siguen_las_pruebas(self):
        self.sistema.parados = ["wireplumber"]
        d = camara.diagnosticar(self.info)
        self.assertEqual([p.clave for p in d.pruebas], ["nodos", "permisos", "servicios"])
        self.assertEqual(d.arreglos, ["servicios"])
        self.assertIn("wireplumber", d.pruebas[-1].detalle)

    def test_sin_systemd_no_se_sabe(self):
        self.sistema.parados = None
        self.assertEqual(self.estados()["servicios"], DUDA)

    def test_sin_permiso_para_abrir_el_nodo(self):
        self.sistema.tipos = {"/dev/video0": "sin_permiso", "/dev/video1": "sin_permiso"}
        d = camara.diagnosticar(self.info)
        permisos = next(p for p in d.pruebas if p.clave == "permisos")
        self.assertEqual(permisos.estado, MAL)
        self.assertIn("video", permisos.detalle)
        self.assertIn("/dev/video0", permisos.detalle)

    def test_sin_nodos_el_kernel_no_la_ha_reconocido(self):
        self.info.nodes = [("media", "/dev/media0")]
        d = camara.diagnosticar(self.info)
        self.assertEqual([(p.clave, p.estado) for p in d.pruebas], [("nodos", MAL)])
        self.assertIn("uvcvideo", d.pruebas[0].detalle)

    def test_el_estado_global_es_el_peor(self):
        d = camara.Diagnostico([camara.Prueba("a", "", OK, ""), camara.Prueba("b", "", DUDA, "")])
        self.assertEqual(d.estado, DUDA)
        d.pruebas.append(camara.Prueba("c", "", MAL, "", ["pipewire", "wireplumber"]))
        d.pruebas.append(camara.Prueba("d", "", MAL, "", ["wireplumber"]))
        self.assertEqual((d.estado, d.arreglos), (MAL, ["pipewire", "wireplumber"]))   # sin repetir, en orden

    def test_se_traduce_al_idioma_activo(self):
        i18n.activar("es")
        textos = " ".join(p.detalle + p.titulo for p in camara.diagnosticar(self.info).pruebas)
        self.assertNotIn("Both services are active", textos)


class PruebasEsCamara(unittest.TestCase):
    def test_por_clase_de_video_o_por_tener_nodos_de_video(self):
        i = DeviceInfo("/a")
        self.assertFalse(camara.es_camara(i))
        i.classes = {0x0E}
        self.assertTrue(camara.es_camara(i))
        j = DeviceInfo("/b")
        j.nodes = [("video4linux", "/dev/video2")]
        self.assertTrue(camara.es_camara(j))
        k = DeviceInfo("/c")
        k.classes, k.nodes = {0x03}, [("input", "event4")]
        self.assertFalse(camara.es_camara(k))


class PruebasPipeWire(unittest.TestCase):
    def test_solo_los_nodos_de_video_de_esta_camara(self):
        info = camara_usb()
        self.assertEqual(camara.camaras_pipewire([*RUIDO, NODO_CAMARA], info, ["/dev/video0"]), ["HD Web Camera (V4L2)"])
        self.assertEqual(camara.camaras_pipewire(RUIDO, info, ["/dev/video0"]), [])

    def test_el_micro_de_la_camara_no_cuenta(self):
        micro = {"id": 5, "type": "PipeWire:Interface:Node",
                 "info": {"props": {"media.class": "Audio/Source", "device.vendor.id": "0x05a3",
                                    "device.product.id": "0x9331", "node.description": "Camera Mono"}}}
        self.assertEqual(camara.camaras_pipewire([micro], camara_usb(), []), [])

    def test_ids_con_distinto_formato(self):
        self.assertEqual(camara._hex("0x05A3"), "05a3")
        self.assertEqual(camara._hex("5a3"), "05a3")


class PruebasPortal(unittest.TestCase):
    def test_se_lee_la_ultima_linea_json_entre_el_ruido(self):
        salida = ("[0:00:01] INFO Camera camera_manager.cpp libcamera v0.4.0\n"
                  '{"presente": true, "vistos": [{"nombre": "x", "vid": "0x05a3", "pid": "0x9331"}]}\n')
        with mock.patch.object(camara, "ejecutar", return_value=(0, salida)):
            self.assertEqual(camara.ver_portal()["vistos"][0]["vid"], "0x05a3")

    def test_si_la_sonda_falla_no_se_inventa_nada(self):
        for rc, salida in ((124, ""), (1, "Traceback (most recent call last):\n"), (0, "{roto")):
            with mock.patch.object(camara, "ejecutar", return_value=(rc, salida)):
                self.assertIsNone(camara.ver_portal())

    def test_la_sonda_se_lanza_con_el_paquete_en_el_camino_de_busqueda(self):
        with mock.patch.object(camara, "ejecutar", return_value=(0, "{}")) as ej:
            camara.ver_portal()
        orden, kwargs = ej.call_args.args[0], ej.call_args.kwargs
        self.assertEqual(orden[1:], ["-m", "confusb.camara"])
        self.assertIn("confusb", __import__("os").listdir(kwargs["env"]["PYTHONPATH"].split(__import__("os").pathsep)[0]))


class PruebasServicios(unittest.TestCase):
    def parados(self, respuestas, systemctl=True):
        def falso(orden, timeout=15.0, solo_stdout=False, env=None):
            return respuestas[orden[-1]]
        with mock.patch.object(camara.shutil, "which", return_value="/bin/systemctl" if systemctl else None), \
                mock.patch.object(camara, "ejecutar", falso):
            return camara.servicios_parados()

    def test_activos(self):
        self.assertEqual(self.parados({"pipewire": (0, "active\n"), "wireplumber": (0, "active\n")}), [])

    def test_uno_parado(self):
        self.assertEqual(self.parados({"pipewire": (0, "active\n"), "wireplumber": (3, "inactive\n")}), ["wireplumber"])

    def test_sin_bus_de_usuario_no_se_sabe(self):
        self.assertIsNone(self.parados({s: (1, "Failed to connect to bus: No medium found\n")
                                        for s in ("pipewire", "wireplumber")}))

    def test_sin_systemd_no_se_sabe(self):
        self.assertIsNone(self.parados({}, systemctl=False))


class PruebasArreglos(unittest.TestCase):
    def setUp(self):
        self.info = camara_usb()
        self.ordenes = []

    def reparar(self, clave, rc=0, volcados=(None,), espera=0.0):
        """Ejecuta el arreglo con órdenes falsas; «volcados» son lo que va viendo PipeWire (uno por consulta)."""
        vistas = iter(volcados)
        ultimo = [volcados[-1]]

        def ejecutar(orden, timeout=15.0, **kw):
            self.ordenes.append(orden)
            return rc, ""

        def volcado():
            ultimo[0] = next(vistas, ultimo[0])
            return ultimo[0]

        with mock.patch.object(camara, "ejecutar", ejecutar), mock.patch.object(camara, "volcado_pipewire", volcado), \
                mock.patch.object(camara.time, "sleep", lambda s: None):
            return camara.reparar(clave, self.info, espera)

    def test_reiniciar_wireplumber(self):
        ok, texto = self.reparar("wireplumber", volcados=([NODO_CAMARA],))
        self.assertTrue(ok)
        self.assertEqual(self.ordenes, [["systemctl", "--user", "restart", "wireplumber"]])
        self.assertIn("restart wireplumber", texto)

    def test_reiniciar_pipewire_tambien_reinicia_wireplumber_y_en_ese_orden(self):
        self.reparar("pipewire", volcados=([NODO_CAMARA],))
        self.assertEqual([o[-1] for o in self.ordenes], ["pipewire", "wireplumber"])
        self.assertTrue(all(o[:3] == ["systemctl", "--user", "restart"] for o in self.ordenes))

    def test_arrancar_servicios(self):
        self.reparar("servicios", volcados=([NODO_CAMARA],))
        self.assertEqual([o[-1] for o in self.ordenes], ["pipewire", "wireplumber"])
        self.assertTrue(all(o[2] == "start" for o in self.ordenes))

    def test_espera_a_que_wireplumber_vuelva_a_ofrecer_la_camara(self):
        ok, _t = self.reparar("wireplumber", volcados=([], [], [NODO_CAMARA]), espera=60.0)
        self.assertTrue(ok)

    def test_si_la_camara_no_vuelve_a_aparecer_no_se_da_por_arreglado(self):
        ok, _t = self.reparar("wireplumber", volcados=([],), espera=0.0)
        self.assertFalse(ok)

    def test_si_la_orden_falla_se_dice_y_no_se_espera(self):
        ok, _t = self.reparar("wireplumber", rc=1, volcados=([NODO_CAMARA],))
        self.assertFalse(ok)

    def test_arreglo_desconocido(self):
        self.assertFalse(self.reparar("rm-rf")[0])
        self.assertEqual(self.ordenes, [])

    def test_todos_los_arreglos_que_se_proponen_existen(self):
        for clave in ("servicios", "wireplumber", "pipewire"):
            self.assertIn(clave, camara.ARREGLOS)
            self.assertIn(clave, camara.ORDENES)


def flujo_de_audio(estado="running", clase="Stream/Output/Audio"):
    return {"id": 70, "type": "PipeWire:Interface:Node", "info": {"state": estado, "props": {"media.class": clase}}}


class PruebasHaySonido(unittest.TestCase):
    def test_un_flujo_de_audio_en_marcha_es_sonido(self):
        for clase in ("Stream/Output/Audio", "Stream/Input/Audio"):
            self.assertTrue(camara.hay_sonido([*RUIDO, flujo_de_audio(clase=clase)]), clase)

    def test_un_flujo_parado_o_en_pausa_no(self):
        for estado in ("idle", "suspended", "paused"):
            self.assertFalse(camara.hay_sonido([flujo_de_audio(estado)]), estado)

    def test_ni_los_dispositivos_ni_el_vídeo(self):
        for clase in ("Audio/Sink", "Audio/Source", "Video/Source", "Stream/Output/Video"):
            self.assertFalse(camara.hay_sonido([flujo_de_audio(clase=clase)]), clase)

    def test_sin_poder_mirar_no_hay_sonido(self):
        self.assertFalse(camara.hay_sonido(None))
        self.assertFalse(camara.hay_sonido([]))


class PruebasComprobacionAutomatica(unittest.TestCase):
    """«comprobar_y_arreglar»: solo toca lo inofensivo, una vez, y deja al usuario lo demás."""

    def setUp(self):
        self.sistema = SistemaFalso(self)
        self.info = camara_usb()
        self.reparados = []
        self.sin_arreglo = False          # simula que el arreglo no sirve para nada
        p = [mock.patch.object(camara, "reparar", self.reparar), mock.patch.object(camara.time, "sleep", lambda s: None)]
        for x in p:
            x.start()
            self.addCleanup(x.stop)

    def reparar(self, clave, info=None, espera=12.0):
        self.reparados.append(clave)
        if not self.sin_arreglo:                     # lo que arregla el arreglo: el portal vuelve a enseñar la cámara
            self.sistema.parados = []
            self.sistema.portal = {"presente": True, "vistos": [VISTO_POR_EL_PORTAL]}
        return True, ""

    def test_si_todo_va_bien_no_se_toca_nada(self):
        r = camara.comprobar_y_arreglar(self.info)
        self.assertEqual((r.estado, self.reparados), (camara.BIEN, []))

    def test_si_no_se_ha_podido_comprobar_no_se_toca_nada(self):
        self.sistema.portal = None
        self.sistema.volcado = None
        r = camara.comprobar_y_arreglar(self.info)
        self.assertEqual((r.estado, self.reparados), (camara.BIEN, []))

    def test_el_portal_no_la_ve_se_reinicia_wireplumber_y_nada_mas(self):
        """El caso real: reinicia solo WirePlumber, nunca PipeWire."""
        self.sistema.portal = {"presente": True, "vistos": []}
        r = camara.comprobar_y_arreglar(self.info)
        self.assertEqual((r.estado, r.arreglo, self.reparados), (camara.ARREGLADA, "wireplumber", ["wireplumber"]))
        self.assertEqual(r.diagnostico.estado, OK)

    def test_servicios_parados_se_arrancan(self):
        self.sistema.parados = ["pipewire", "wireplumber"]
        r = camara.comprobar_y_arreglar(self.info)
        self.assertEqual((r.estado, r.arreglo, self.reparados), (camara.ARREGLADA, "servicios", ["servicios"]))

    def test_arrancar_los_servicios_no_corta_nada_aunque_haya_sonido(self):
        self.sistema.parados = ["wireplumber"]
        self.sistema.volcado = [*RUIDO, NODO_CAMARA, flujo_de_audio()]
        self.assertEqual(camara.comprobar_y_arreglar(self.info).estado, camara.ARREGLADA)

    def test_con_sonido_sonando_no_se_reinicia_wireplumber(self):
        self.sistema.portal = {"presente": True, "vistos": []}
        self.sistema.volcado = [*RUIDO, NODO_CAMARA, flujo_de_audio()]
        r = camara.comprobar_y_arreglar(self.info)
        self.assertEqual((r.estado, r.arreglo, self.reparados), (camara.NO_SE_TOCA, "wireplumber", []))

    def test_si_el_arreglo_no_sirve_se_dice_tras_reintentar_y_no_se_repite(self):
        self.sistema.portal = {"presente": True, "vistos": []}
        self.sin_arreglo = True
        r = camara.comprobar_y_arreglar(self.info, intentos=3)
        self.assertEqual((r.estado, r.arreglo), (camara.FALLO, "wireplumber"))
        self.assertEqual(self.reparados, ["wireplumber"])             # un solo intento de arreglo

    def test_el_portal_puede_tardar_un_poco_en_estar_listo_tras_reiniciar(self):
        self.sistema.portal = {"presente": True, "vistos": []}
        vistas = iter([False, False, True])

        def reparar(clave, info=None, espera=12.0):
            self.reparados.append(clave)
            return True, ""
        with mock.patch.object(camara, "reparar", reparar), mock.patch.object(
                camara, "portal_la_ve", lambda info, vistos: bool(vistos) or next(vistas, True)):
            r = camara.comprobar_y_arreglar(self.info, intentos=3)
        self.assertEqual(r.estado, camara.ARREGLADA)

    def test_lo_que_no_tiene_arreglo_automatico_se_avisa_sin_tocar(self):
        for caso in ("nodos", "permisos"):
            with self.subTest(caso):
                self.reparados.clear()
                if caso == "nodos":
                    self.sistema.tipos = {}
                    info = DeviceInfo("/sys/devices/usb5/5-1", vid="05a3", pid="9331")
                    info.classes = {0x0E}
                else:
                    self.sistema.tipos = {"/dev/video0": "sin_permiso", "/dev/video1": "sin_permiso"}
                    info = self.info
                r = camara.comprobar_y_arreglar(info)
                self.assertEqual((r.estado, self.reparados), (camara.FALLO, []))

    def test_reiniciar_pipewire_nunca_es_automatico(self):
        self.assertNotIn("pipewire", camara.AUTOMATICOS)
        for clave in camara.AUTOMATICOS:
            self.assertIn(clave, camara.ARREGLOS)


if __name__ == "__main__":
    unittest.main()
