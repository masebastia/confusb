# SPDX-License-Identifier: GPL-3.0-or-later
"""El detalle de un dispositivo en la web, como la ventana del escritorio: las tarjetas son lo que está enchufado al equipo
(lo que cuelga de un hub va en árbol dentro de su tarjeta y las dos mitades de un hub USB 3 son una), la página de
información, las sondas, la pestaña de configuración y las acciones de las dos pestañas (todo con un sysfs inventado)."""
import http.client
import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
import unittest
from types import SimpleNamespace
from unittest import mock

from confusb import color, funciones, i18n, paleta, puertos, resolver, usbinfo, web, webconf

RECURSOS = os.path.join(web.RECURSOS, "web")


def dispositivo(ruta, titulo="Cosa", vid="058f", pid="9540", hub=False, velocidad=480, fijo=False, n_puertos=0):
    """Un dispositivo cuya ruta de sysfs lleva dentro la de su hub (como en la realidad: «…/1-2/1-2.1»)."""
    info = usbinfo.DeviceInfo(syspath=ruta, vid=vid, pid=pid, product=titulo, vendor="Fabricante")
    info.dev_class = 0x09 if hub else 0x00
    info.drivers = ["hub" if hub else "usbhid"]
    info.velocidad = velocidad
    info.n_puertos = n_puertos
    info.removable = "fixed" if fijo else "removable"
    return info


BUS1, BUS2 = "/sys/devices/pci0000:00/0000:00:01.0/usb1", "/sys/devices/pci0000:00/0000:00:01.0/usb2"


def equipo():
    """Un teclado, un hub USB 3 (su mitad USB 2 «1-2» y su mitad USB 3 «2-1») con una base de red dentro, un ratón y otro hub
    con un pen drive, y un hub USB 2 suelto con nada enchufado."""
    return {i.syspath: i for i in (
        dispositivo(f"{BUS1}/1-1", "Teclado", "046d", "c31c"),
        dispositivo(f"{BUS1}/1-2", "Hub base", "2109", "2822", hub=True, n_puertos=4),
        dispositivo(f"{BUS1}/1-2/1-2.1", "Red USB", "0bda", "8153", fijo=True),
        dispositivo(f"{BUS1}/1-2/1-2.2", "Ratón", "046d", "c52b"),
        dispositivo(f"{BUS1}/1-2/1-2.4", "Hub pequeño", "05e3", "0610", hub=True, n_puertos=4),
        dispositivo(f"{BUS1}/1-2/1-2.4/1-2.4.1", "Pen drive", "0951", "1666"),
        dispositivo(f"{BUS2}/2-1", "Hub base", "2109", "0822", hub=True, velocidad=5000, n_puertos=4),
        dispositivo(f"{BUS2}/2-1/2-1.3", "Disco", "0781", "55ae", velocidad=5000),
        dispositivo(f"{BUS1}/1-3", "Hub suelto", "1a40", "0101", hub=True, n_puertos=4),
        dispositivo(f"{BUS1}", "xHCI", "1d6b", "0002", hub=True, n_puertos=8),
    )}


def puertos_de_la_base():
    """El conector del hub base: la pareja USB 2 / USB 3 (los dos hubs «1-2» y «2-1» enchufados al mismo sitio)."""
    return [puertos.Puerto("usb1", 2, "hotplug", [puertos.Enlace("usb1-port2", 480, "1-2", 480),
                                                  puertos.Enlace("usb2-port2", 10000, "2-1", 5000)])]


class Base(unittest.TestCase):
    def setUp(self):
        i18n.activar("en")
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.estado_dir = os.path.join(self.tmp.name, "estado")
        self.conf = webconf.Configuracion(os.path.join(self.tmp.name, "conf"))
        parche = mock.patch.object(webconf, "direcciones_locales", return_value=[])
        parche.start()
        self.addCleanup(parche.stop)


class PruebasArbol(Base):
    def setUp(self):
        super().setUp()
        self.v = web.Vigilante(self.estado_dir)
        self.presentes = equipo()
        self.v.seguimiento.leer = lambda info: __import__("confusb.actividad", fromlist=["x"]).Lectura(urbs=0)
        self.puertos = puertos_de_la_base()

    def ciclo(self):
        with mock.patch("confusb.puertos.leer_puertos", return_value=self.puertos):
            self.v.ciclo(listar=lambda: list(self.presentes),
                         leer_info=lambda ruta, with_lsusb=False: self.presentes[ruta])

    def estado(self):
        self.ciclo()
        return self.v.estado()

    def por_ruta(self, e):
        return {d["ruta"]: d for d in e["dispositivos"]}

    def test_las_tarjetas_son_lo_enchufado_al_equipo_y_las_dos_mitades_de_un_hub_son_una(self):
        e = self.estado()
        self.assertEqual(e["tarjetas"], ["1-1", "2-1", "1-3"])           # por número de puerto; sin el 1-2 ni el controlador
        self.assertNotIn("usb1", e["tarjetas"])

    def test_lo_que_cuelga_de_un_hub_va_en_su_arbol_con_lo_de_las_dos_mitades(self):
        d = self.por_ruta(self.estado())["2-1"]
        self.assertEqual([n["ruta"] for n in d["arbol"]], ["1-2.1", "1-2.2", "2-1.3", "1-2.4"])
        sub = d["arbol"][3]
        self.assertEqual([n["ruta"] for n in sub["hijos"]], ["1-2.4.1"])
        self.assertEqual(sub["titulo"], "Hub pequeno".replace("pequeno", "pequeño"))
        self.assertEqual(d["gemelo"], "1-2")
        self.assertEqual(d["n_puertos"], 4)
        self.assertEqual(d["cuenta"], "4 of 4 ports in use")

    def test_cada_nodo_del_arbol_lleva_lo_que_enseña_su_fila(self):
        arbol = self.por_ruta(self.estado())["2-1"]["arbol"]
        red = arbol[0]
        self.assertEqual(set(red), {"ruta", "emoji", "titulo", "fabricante", "id", "integrado", "funciones", "hijos"})
        self.assertEqual((red["id"], red["integrado"], red["hijos"]), ("0bda:8153", True, []))
        self.assertFalse(arbol[1]["integrado"])                          # el ratón lo enchufó alguien

    def test_las_funciones_de_lo_que_cuelga_salen_en_la_fila(self):
        self.ciclo()
        self.v.infos["1-2.1"].funciones = [funciones.Funcion("red", "Ethernet", "Connected · 1 Gb/s", [], "")]
        red = self.por_ruta(self.v.estado())["2-1"]["arbol"][0]
        self.assertEqual(red["funciones"], [{"titulo": "Ethernet", "resumen": "Connected · 1 Gb/s"}])

    def test_la_lista_plana_lleva_todo_en_el_orden_de_sysfs_y_marca_el_controlador_raiz(self):
        e = self.estado()
        esperado = [os.path.basename(i.syspath) for i in sorted(equipo().values(), key=lambda i: i.syspath)]
        self.assertEqual([d["ruta"] for d in e["dispositivos"]], esperado)
        self.assertEqual({d["ruta"] for d in e["dispositivos"] if d["raiz"]}, {"usb1"})      # no cuenta ni tiene tarjeta

    def test_un_hub_sin_nada_enchufado_cuenta_cero_y_no_es_otra_cosa(self):
        d = self.por_ruta(self.estado())["1-3"]
        self.assertEqual((d["arbol"], d["gemelo"], d["cuenta"]), ([], "", "0 of 4 ports in use"))

    def test_un_dispositivo_que_no_es_hub_no_lleva_arbol(self):
        d = self.por_ruta(self.estado())["1-1"]
        self.assertEqual((d["arbol"], d["gemelo"], d["cuenta"], d["n_puertos"]), ([], "", "", 0))

    def test_sin_el_aviso_de_los_puertos_los_dos_hubs_son_dos_tarjetas(self):
        self.puertos = []
        e = self.estado()
        self.assertEqual(e["tarjetas"], ["1-1", "2-1", "1-2", "1-3"])        # el orden de la ventana: por número de puerto
        self.assertEqual([n["ruta"] for n in self.por_ruta(e)["1-2"]["arbol"]], ["1-2.1", "1-2.2", "1-2.4"])

    def test_el_estado_ya_no_lleva_el_historial_de_velocidades(self):
        self.assertNotIn("historial", self.estado())
        self.assertTrue(all("historial" not in d for d in self.estado()["dispositivos"]))


class PruebasDetalle(Base):
    def info(self):
        i = dispositivo(f"{BUS1}/1-2", "Hub base", "2109", "2822", hub=True, n_puertos=4)
        i.sections = [("Identification", [("Vendor ID (VID)", "2109"), ("Product ID (PID)", "2822")])]
        i.funciones = [funciones.Funcion("red", "Ethernet", "Connected · 1 Gb/s", [("Interface", "enx1")], "Active driver")]
        i.interfaces = [usbinfo.Interface("1-2:1.0", "0", 0x09, 0x00, 0x00, None, "hub", "usb:v2109p2822", ["xhci"], ["ep_81"])]
        i.nodes = [("/dev/bus/usb/001/002", "")]
        i.props = {"ID_VENDOR": "Dock", "DEVTYPE": "usb_device"}
        i.lsusb = "Bus 001 Device 002"
        return i

    def test_la_pagina_de_informacion_lleva_lo_que_la_ventana(self):
        d = web.datos_detalle(self.info())
        self.assertEqual(set(d), {"ruta", "id", "titulo", "hub", "emoji", "fabricante", "capacidad", "puede_tardar", "secciones",
                                  "funciones", "interfaces", "nodos", "lsusb", "texto", "propiedades"})
        self.assertEqual((d["ruta"], d["id"], d["titulo"], d["hub"]), ("1-2", "2109:2822", "Hub base", True))
        self.assertEqual(d["secciones"], [{"titulo": "Identification", "filas": [["Vendor ID (VID)", "2109"], ["Product ID (PID)", "2822"]]}])
        self.assertEqual(d["funciones"][0]["titulo"], "Ethernet")
        self.assertEqual(d["funciones"][0]["filas"], [["Interface", "enx1"]])
        self.assertEqual(d["funciones"][0]["nivel"], "ok")
        i = d["interfaces"][0]
        self.assertEqual((i["numero"], i["controlador"], i["subclase_protocolo"], i["modulos"]), ("0", "hub", "0x00 / 0x00", ["xhci"]))
        self.assertEqual(d["propiedades"], {"DEVTYPE": "usb_device", "ID_VENDOR": "Dock"})       # ordenadas
        self.assertEqual(list(d["propiedades"]), ["DEVTYPE", "ID_VENDOR"])
        self.assertEqual(d["nodos"], [["/dev/bus/usb/001/002", ""]])
        self.assertIn("Hub base", d["texto"])                                    # lo que copia el botón
        json.dumps(d)                                                            # sale como JSON sin tropiezos

    def test_el_sondeo_lleva_lo_que_sysfs_no_dice(self):
        i = self.info()
        i.resumen, i.consejos = "OPPO A9 · Android 11", ["Allow USB debugging"]
        i.extra = [("Phone", [("Model", "A9")])]
        i.crudos = [("udevadm", "E: ID_BUS=usb")]
        d = web.datos_sondeo(i)
        self.assertEqual(d["resumen"], "OPPO A9 · Android 11")
        self.assertEqual(d["consejos"], ["Allow USB debugging"])
        self.assertEqual(d["secciones"], [{"titulo": "Phone", "filas": [["Model", "A9"]]}])
        self.assertEqual(d["crudos"], [{"titulo": "udevadm", "texto": "E: ID_BUS=usb"}])
        for esperado in ("== Phone ==", "Model: A9", "* Allow USB debugging", "E: ID_BUS=usb"):
            self.assertIn(esperado, d["texto"])         # al copiar, lo de las sondas va con lo demás


def esperar_listo(cosa, nombre, info, segundos=10):
    fin = time.time() + segundos
    while time.time() < fin:
        b = cosa.obtener(nombre, info)
        if b["listo"]:
            return b
        time.sleep(0.02)
    raise AssertionError("no terminó")


class PruebasConfiguracion(Base):
    def informe(self, nivel="configurable"):
        grupo = resolver.Group("Current values", [resolver.Item("Rate", "1000 Hz", "OK")], "Read from the system")
        return SimpleNamespace(nivel=nivel, evaluacion=SimpleNamespace(razones=[("ok", "It has a configurable driver")]),
                               grupos=[grupo])

    def test_el_veredicto_las_razones_y_los_grupos(self):
        c = web.Configuraciones()
        with mock.patch.object(web.configuracion, "informe", return_value=self.informe()):
            v = c.vista(esperar_listo(c, "1-5", dispositivo(f"{BUS1}/1-5")))
        self.assertEqual((v["listo"], v["nivel"], v["nivel_texto"], v["nivel_estado"], v["error"]), (True, "configurable", "Configurable", "ok", ""))
        self.assertEqual(v["razones"], ["It has a configurable driver"])
        self.assertEqual(v["grupos"][0]["titulo"], "Current values")
        self.assertEqual(v["grupos"][0]["items"][0]["titulo"], "Rate")

    def test_un_nivel_que_no_se_conoce_sale_sin_texto(self):
        c = web.Configuraciones()
        with mock.patch.object(web.configuracion, "informe", return_value=self.informe("raro")):
            v = c.vista(esperar_listo(c, "1-5", dispositivo(f"{BUS1}/1-5")))
        self.assertEqual((v["nivel_texto"], v["nivel_estado"]), ("", ""))

    def test_si_falla_se_dice_y_termina(self):
        c = web.Configuraciones()
        with mock.patch.object(web.configuracion, "informe", side_effect=OSError("no hay permiso")):
            v = c.vista(esperar_listo(c, "1-5", dispositivo(f"{BUS1}/1-5")))
        self.assertEqual((v["listo"], v["error"], v["grupos"]), (True, "no hay permiso", []))

    def test_las_acciones_de_la_configuracion_reciben_un_identificador_que_solo_vale_aqui(self):
        a = resolver.Action("Install", "pkg", ["solaar"])
        grupo = resolver.Group("Tools", [resolver.Item("Solaar", "", "Needs installing", [a])])
        informe = self.informe()
        informe.grupos = [grupo]
        c = web.Configuraciones()
        with mock.patch.object(web.configuracion, "informe", return_value=informe):
            v = c.vista(esperar_listo(c, "1-5", dispositivo(f"{BUS1}/1-5")))
        boton = v["grupos"][0]["items"][0]["acciones"][0]
        self.assertEqual(boton["tipo"], "pkg")
        self.assertEqual(c.accion("1-5", boton["id"]), ("pkg", ["solaar"], "Install"))
        self.assertIsNone(c.accion("1-5", "inventado"))

    def test_olvidar_hace_que_se_busque_de_nuevo(self):
        c = web.Configuraciones()
        with mock.patch.object(web.configuracion, "informe", return_value=self.informe()) as m:
            esperar_listo(c, "1-5", dispositivo(f"{BUS1}/1-5"))
            esperar_listo(c, "1-5", dispositivo(f"{BUS1}/1-5"))
            self.assertEqual(m.call_count, 1)
            c.olvidar("1-5")
            esperar_listo(c, "1-5", dispositivo(f"{BUS1}/1-5"))
            self.assertEqual(m.call_count, 2)


class PruebasSondeos(Base):
    def prueba(self, error=None):
        info = dispositivo(f"{BUS1}/1-5")
        s = web.Sondeos(lambda: [])

        def completar(i):
            if error:
                raise error
            i.resumen, i.consejos = "Resumen", ["Un consejo"]
            i.extra = [("ADB", [("Model", "A9")])]
            return i
        with mock.patch.object(web.usbinfo, "collect", return_value=info), \
                mock.patch.object(web.jerarquia, "completar", side_effect=lambda i, p: i), \
                mock.patch.object(web.sondas, "completar", side_effect=completar):
            return s.vista(esperar_listo(s, "1-5", info))

    def test_lo_que_dicen_las_sondas(self):
        v = self.prueba()
        self.assertEqual((v["listo"], v["error"], v["resumen"], v["consejos"]), (True, "", "Resumen", ["Un consejo"]))
        self.assertEqual(v["secciones"][0]["titulo"], "ADB")

    def test_si_una_sonda_falla_el_sondeo_termina_con_el_error(self):
        v = self.prueba(error=RuntimeError("adb se colgó"))
        self.assertEqual((v["listo"], v["error"]), (True, "adb se colgó"))
        self.assertNotIn("secciones", v)

    def test_el_sondeo_pide_los_puertos_para_completar_los_hubs(self):
        info = dispositivo(f"{BUS1}/1-2", hub=True)
        s = web.Sondeos(lambda: ["puertos"])
        with mock.patch.object(web.usbinfo, "collect", return_value=info), \
                mock.patch.object(web.jerarquia, "completar", side_effect=lambda i, p: i) as completar, \
                mock.patch.object(web.sondas, "completar", side_effect=lambda i: i):
            esperar_listo(s, "1-2", info)
        completar.assert_called_once_with(info, ["puertos"])


class Servidor(Base):
    """El servidor HTTP de verdad con un dispositivo inventado."""

    def setUp(self):
        super().setUp()
        self.conf.guardar(habilitado=True)
        self.token = self.conf.token()
        self.vig = web.Vigilante(self.estado_dir)
        self.vig.infos["1-5"] = dispositivo(f"{BUS1}/1-5", "Lector")
        self.app = web.Aplicacion(self.conf, self.vig)
        self.http = web._HTTP("127.0.0.1", 0, self.app)
        self.puerto = self.http.server_address[1]
        threading.Thread(target=self.http.serve_forever, daemon=True).start()
        self.addCleanup(self.cerrar)
        self.cab = {"Authorization": "Bearer " + self.token}

    def cerrar(self):
        self.http.shutdown()
        self.http.server_close()

    def pedir(self, metodo, ruta, cuerpo=None, cabeceras="si"):
        c = http.client.HTTPConnection("127.0.0.1", self.puerto, timeout=10)
        h = dict(self.cab if cabeceras == "si" else {})
        if cuerpo is not None:
            h.update({"Content-Type": "application/json", "X-Confusb": "1"})
            cuerpo = json.dumps(cuerpo)
        c.request(metodo, ruta, body=cuerpo, headers=h)
        r = c.getresponse()
        datos = r.read()
        c.close()
        try:
            return r.status, json.loads(datos)
        except ValueError:
            return r.status, datos

    def seguir(self, ruta):
        fin = time.time() + 10
        while time.time() < fin:
            estado, d = self.pedir("GET", ruta)
            if estado != 200 or d.get("listo"):
                return estado, d
            time.sleep(0.05)
        raise AssertionError("no terminó")


class PruebasRutas(Servidor):
    def test_las_consultas_nuevas_piden_sesion_y_no_aceptan_rutas_inventadas(self):
        for ruta in ("/api/configuracion?ruta=1-5", "/api/sondeo?ruta=1-5"):
            self.assertEqual(self.pedir("GET", ruta, cabeceras="no")[0], 401, ruta)
            for mala in ("9-9", "../../etc", "", "1-5/../x"):
                self.assertEqual(self.pedir("GET", ruta.split("=")[0] + "=" + mala)[0], 404, (ruta, mala))

    def test_la_configuracion_por_http(self):
        grupo = resolver.Group("Tools", [resolver.Item("Una", "", "")])
        informe = SimpleNamespace(nivel="ninguna", evaluacion=SimpleNamespace(razones=[("aviso", "Nothing to change")]), grupos=[grupo])
        with mock.patch.object(web.configuracion, "informe", return_value=informe):
            estado, d = self.seguir("/api/configuracion?ruta=1-5")
        self.assertEqual(estado, 200)
        self.assertEqual((d["nivel_texto"], d["razones"], d["grupos"][0]["titulo"]), ("Not configurable", ["Nothing to change"], "Tools"))

    def test_el_sondeo_por_http(self):
        info = self.vig.infos["1-5"]
        with mock.patch.object(web.usbinfo, "collect", return_value=info), \
                mock.patch.object(web.jerarquia, "completar", side_effect=lambda i, p: i), \
                mock.patch.object(web.sondas, "completar", side_effect=lambda i: i):
            estado, d = self.seguir("/api/sondeo?ruta=1-5")
        self.assertEqual(estado, 200)
        self.assertEqual((d["listo"], d["error"]), (True, ""))
        self.assertIn("crudos", d)

    def test_el_detalle_de_un_hub_lleva_lo_que_ofrece_por_dentro(self):
        hub = dispositivo(f"{BUS1}/1-2", "Hub base", "2109", "2822", hub=True, n_puertos=4)
        self.vig.infos["1-2"] = hub
        funcion = funciones.Funcion("red", "Ethernet", "Connected", [], "")

        def completar(info, puertos_=None):
            info.funciones = [funcion]
            return info
        with mock.patch.object(web.usbinfo, "collect", return_value=hub), \
                mock.patch.object(web.jerarquia, "completar", side_effect=completar) as m:
            estado, d = self.pedir("GET", "/api/dispositivo?ruta=1-2")
        self.assertEqual(estado, 200)
        self.assertEqual([f["titulo"] for f in d["funciones"]], ["Ethernet"])
        self.assertEqual(m.call_args.args[1], self.vig.puertos_crudos)         # con los puertos, para juntar las dos mitades

    def test_si_leer_el_detalle_falla_es_un_error_del_servidor_y_no_una_caida(self):
        with mock.patch.object(web.usbinfo, "collect", side_effect=OSError("se fue")):
            estado, _d = self.pedir("GET", "/api/dispositivo?ruta=1-5")
        self.assertEqual(estado, 500)


class PruebasAccionesDeLasDosPestanas(Servidor):
    def preparar(self, donde):
        accion = ("capture", [os.sys.executable, "-c", "print('hecho')"], "Probar")
        b = {"acciones": {"abc": accion}, "grupos": [], "listo": True, "inicio": time.time()}
        getattr(self.app, donde).por_ruta["1-5"] = b

    def lanzar(self):
        estado, d = self.pedir("POST", "/api/accion", {"ruta": "1-5", "id": "abc"})
        if estado == 200:
            fin = time.time() + 10
            while time.time() < fin and self.pedir("GET", "/api/trabajo?id=" + d["trabajo"])[1]["estado"] == "ejecutando":
                time.sleep(0.05)
        return estado

    def test_se_ejecuta_una_accion_ofrecida_en_la_pestana_de_software(self):
        self.preparar("busquedas")
        self.assertEqual(self.lanzar(), 200)

    def test_se_ejecuta_una_accion_ofrecida_en_la_pestana_de_configuracion(self):
        self.preparar("configuraciones")
        self.assertEqual(self.lanzar(), 200)

    def test_tras_ejecutar_se_olvida_lo_buscado_en_las_dos_pestanas(self):
        self.preparar("busquedas")
        self.app.configuraciones.por_ruta["1-5"] = {"acciones": {}, "grupos": [], "listo": True, "inicio": time.time()}
        self.assertEqual(self.lanzar(), 200)
        self.assertNotIn("1-5", self.app.busquedas.por_ruta)           # si no, seguiría diciendo «Needs installing» cinco minutos
        self.assertNotIn("1-5", self.app.configuraciones.por_ruta)

    def test_un_identificador_de_otro_dispositivo_no_vale(self):
        self.preparar("configuraciones")
        self.vig.infos["1-6"] = dispositivo(f"{BUS1}/1-6")
        self.assertEqual(self.pedir("POST", "/api/accion", {"ruta": "1-6", "id": "abc"})[0], 404)

    def test_en_solo_lectura_tampoco_se_ejecuta_lo_de_la_configuracion(self):
        self.preparar("configuraciones")
        self.conf.guardar(acciones=False)
        self.assertEqual(self.pedir("POST", "/api/accion", {"ruta": "1-5", "id": "abc"})[0], 403)


class PruebasPagina(unittest.TestCase):
    @staticmethod
    def leer(nombre):
        with open(os.path.join(RECURSOS, nombre), encoding="utf-8") as f:
            return f.read()

    def test_el_fondo_de_las_ventanas_secundarias_es_el_del_escritorio(self):
        css = self.leer("estilo.css")
        oscuro, claro = css.split("@media (prefers-color-scheme: light)")[:2]
        for valores, p, es_oscuro in ((oscuro, paleta.OSCURO, True), (claro, paleta.CLARO, False)):
            esperado = color.fondo_secundario(p["bg"], p["bg2"], es_oscuro)
            self.assertIn(f"--bg-sec: {esperado};", valores)

    def test_el_detalle_activa_el_fondo_liso_y_la_lista_lo_quita(self):
        js = self.leer("app.js")
        self.assertIn('classList.add("secundaria")', js)
        self.assertIn('classList.remove("secundaria")', js)
        self.assertIn("body.secundaria", self.leer("estilo.css"))

    def test_ya_no_hay_casilla_de_hubs_ni_dibujo_de_historial(self):
        js = self.leer("app.js")
        self.assertNotIn("ver_hubs", js)
        self.assertNotIn(".historial", js)
        self.assertNotIn("velocidades", js)
        self.assertNotIn("ver_hubs", web.TEXTOS)

    def test_los_textos_nuevos_son_los_de_la_ventana_y_no_inventan_cadenas(self):
        """Todo texto que sale en la página ya está traducido en el escritorio: ningún texto nuevo que traducir."""
        with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "po", "confusb.pot"), encoding="utf-8") as f:
            pot = f.read()
        for clave in ("informacion", "copiar", "copiado", "que_ofrece_hub", "que_ofrece", "colgado_del_hub", "hub_vacio", "integrado",
                      "interfaces_ayuda", "clase", "subclase_protocolo", "driver_enlazado", "modulos", "propiedades_udev",
                      "comprobando_config", "se_puede_configurar"):
            self.assertIn(clave, web.TEXTOS)
            self.assertIn(f'msgid "{web.TEXTOS[clave]}"', pot, clave)

    def test_cada_clase_que_usa_el_javascript_para_el_detalle_esta_en_la_hoja_de_estilos(self):
        css = self.leer("estilo.css")
        js = self.leer("app.js")
        for clase in ("pastilla", "pastillas", "masonry", "detalle-card", "caja", "arbol", "arbol-fila", "arbol-hijos", "punto",
                      "aviso-flotante", "oculto", "cargando", "cab-info", "titulo-subventana", "bloque-hub"):
            self.assertRegex(js, r'"(?:[^"]* )?' + clase + r'(?: [^"]*)?"', clase)          # la usa el JavaScript…
            self.assertIn("." + clase, css, clase)                                          # …y la hoja de estilos la define

    @unittest.skipUnless(shutil.which("node"), "necesita Node.js")
    def test_el_javascript_se_puede_analizar(self):
        for archivo in ("app.js", "lienzo.js"):
            r = subprocess.run(["node", "--check", os.path.join(RECURSOS, archivo)], capture_output=True, text=True, timeout=60)
            self.assertEqual(r.returncode, 0, r.stderr)


if __name__ == "__main__":
    unittest.main()
