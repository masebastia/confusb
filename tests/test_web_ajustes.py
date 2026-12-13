# SPDX-License-Identifier: GPL-3.0-or-later
"""El idioma y los ajustes de aspecto de la web: el selector de idioma cambia el idioma del servicio (y lo guarda en su
configuración), el diálogo «Settings» usa los mismos nombres, valores y límites que el de la ventana de escritorio (y cada
navegador guarda los suyos) y el fondo de color liso lleva la paleta que deduce el servidor con la cuenta de la ventana."""
import http.client
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import unittest
from unittest import mock

from confusb import color, i18n, paleta, preferencias, usbinfo, web, webconf

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AJUSTES_JS = os.path.join(RAIZ, "confusb", "recursos", "web", "ajustes.js")
CON_NODE = unittest.skipUnless(shutil.which("node"), "necesita Node.js para ejecutar el JavaScript")


def node(codigo: str):
    """Ejecuta `codigo` (el cuerpo de una función que devuelve un valor) con el módulo cargado en `M`."""
    guion = f"const M = require({json.dumps(AJUSTES_JS)}); const r = (() => {{ {codigo} }})(); console.log(JSON.stringify(r));"
    r = subprocess.run(["node", "-e", guion], capture_output=True, text=True, timeout=60)
    if r.returncode:
        raise AssertionError(r.stderr)
    return json.loads(r.stdout)


def leer(*partes) -> str:
    with open(os.path.join(RAIZ, *partes), encoding="utf-8") as f:
        return f.read()


@CON_NODE
class PruebasAjustesJS(unittest.TestCase):
    def test_los_valores_por_defecto_son_los_de_la_ventana(self):
        js = node("return M.AJ.DEFECTOS")
        for clave, valor in js.items():
            self.assertEqual(valor, preferencias.DEFECTOS[clave], clave)

    def test_los_limites_y_las_opciones_son_los_de_la_ventana(self):
        a = node("return M.AJ")
        self.assertEqual(a["MARCOS"], list(preferencias.MARCOS))
        self.assertEqual(a["FONDOS"], list(preferencias.FONDOS))
        self.assertEqual(a["TITULOS"], {k: c for k, (_t, c) in preferencias.COLORES.items()})
        fuente = leer("confusb", "preferencias.py")
        # los límites de _cargar: «max(20, min(100, …))» de la opacidad, 0-24 de las esquinas, 2-40 del desenfoque
        self.assertIn('max(20, min(100, d["opacidad"]))', fuente)
        self.assertIn('max(0, min(24, d["esquinas"]))', fuente)
        self.assertIn('max(2, min(40, d["cristal_desenfoque"]))', fuente)
        self.assertEqual(a["LIMITES"], {"opacidad": [20, 100], "esquinas": [0, 24], "cristal_desenfoque": [2, 40]})

    def test_el_factor_del_cristal_es_el_de_la_ventana(self):
        factor = float(re.search(r"^FACTOR_CRISTAL = ([0-9.]+)", leer("confusb", "ajustes.py"), re.M).group(1))
        self.assertEqual(node("return M.AJ.FACTOR_CRISTAL"), factor)

    def test_lo_que_no_vale_se_sustituye_por_el_valor_por_defecto(self):
        malos = {"opacidad": "mucha", "esquinas": 3.5, "cristal_desenfoque": True, "titulo": "naranja", "marco": ["sin"],
                 "fondo": "video", "color_fondo": "rojo", "sombra": "si", "pie": 0, "actividad": None, "cristal": 1, "puertos": []}
        self.assertEqual(node(f"return M.limpiar({json.dumps(malos)})"), node("return M.AJ.DEFECTOS"))

    def test_lo_que_vale_se_acepta_y_los_numeros_se_acotan(self):
        buenos = {"opacidad": 500, "esquinas": -4, "cristal_desenfoque": 1, "titulo": "azul", "marco": "suave", "fondo": "color",
                  "color_fondo": "#1D3557", "sombra": True, "pie": False, "actividad": False, "cristal": True, "puertos": False}
        v = node(f"return M.limpiar({json.dumps(buenos)})")
        self.assertEqual((v["opacidad"], v["esquinas"], v["cristal_desenfoque"]), (100, 0, 2))
        self.assertEqual((v["titulo"], v["marco"], v["fondo"], v["color_fondo"]), ("azul", "suave", "color", "#1d3557"))
        self.assertEqual((v["sombra"], v["pie"], v["actividad"], v["cristal"], v["puertos"]), (True, False, False, True, False))

    def test_lo_guardado_que_no_es_un_objeto_da_los_valores_por_defecto(self):
        defectos = node("return M.AJ.DEFECTOS")
        for crudo in ("null", "[]", '"texto"', "7", "undefined"):
            self.assertEqual(node(f"return M.limpiar({crudo})"), defectos, crudo)

    def test_un_titulo_heredado_del_prototipo_no_vale(self):
        self.assertEqual(node('return M.limpiar({titulo: "constructor"}).titulo'), "normal")
        self.assertEqual(node('return M.limpiar({titulo: "__proto__"}).titulo'), "normal")

    def test_la_opacidad_con_cristal_es_la_de_la_ventana(self):
        self.assertEqual(node("return M.alfaTarjeta({opacidad: 80, cristal: false})"), 0.8)
        self.assertAlmostEqual(node("return M.alfaTarjeta({opacidad: 80, cristal: true})"), 0.8 * 0.62)

    def test_lo_que_los_ajustes_hacen_a_la_pagina(self):
        a = node("return M.aspecto(Object.assign({}, M.AJ.DEFECTOS, {opacidad: 50, esquinas: 20, cristal_desenfoque: 30, titulo: 'verde', "
                 "marco: 'sin', sombra: true, pie: false, cristal: true}))")
        self.assertEqual(a["variables"], {"--op": "0.31", "--esquinas": "20px", "--desenfoque": "30px", "--color-titulo": "#3fb950"})
        self.assertEqual(a["clases"], {"marco-suave": False, "marco-sin": True, "sombra": True, "cristal": True, "sin-pie": True,
                                       "titulo-color": True})

    def test_con_los_valores_por_defecto_no_se_pone_ninguna_clase_ni_color_de_titulo(self):
        a = node("return M.aspecto(M.AJ.DEFECTOS)")
        self.assertIsNone(a["variables"]["--color-titulo"])
        self.assertFalse(any(a["clases"].values()))
        self.assertEqual(a["variables"]["--op"], "0.8")


class Base(unittest.TestCase):
    def setUp(self):
        i18n.activar("en")
        self.addCleanup(i18n.activar, "en")
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.conf = webconf.Configuracion(os.path.join(self.tmp.name, "conf"))
        parche = mock.patch.object(webconf, "direcciones_locales", return_value=[])
        parche.start()
        self.addCleanup(parche.stop)


class PruebasDatos(Base):
    def test_el_selector_ofrece_los_idiomas_de_la_ventana_ordenados(self):
        d = web.datos_apariencia()
        self.assertEqual([i[0] for i in d["idiomas"]], sorted(i18n.IDIOMAS))
        self.assertIn(["es", i18n.IDIOMAS["es"][0], "Español"], d["idiomas"])
        self.assertIn("en", [i[0] for i in d["idiomas"]])

    def test_los_nombres_de_las_opciones_salen_en_el_idioma_del_servicio(self):
        self.assertEqual(web.datos_apariencia()["marcos"][2], ["sin", "No frame"])
        self.assertEqual(web.datos_apariencia()["colores"][0], ["normal", "Like the theme", None])
        i18n.activar("es")
        d = web.datos_apariencia()
        self.assertEqual(d["marcos"][2], ["sin", "Sin marco"])
        self.assertEqual(d["fondos"][1], ["color", "Color liso"])
        self.assertEqual([c[0] for c in d["colores"]], list(preferencias.COLORES))     # las claves no se traducen

    def test_la_paleta_de_un_fondo_oscuro_es_la_de_la_ventana(self):
        d = web.datos_paleta("#1d3557")
        v = d["variables"]
        derivada = color.derivar("#1d3557", True)
        self.assertTrue(d["oscuro"])
        self.assertEqual((v["--bg"], v["--bg2"], v["--panel"], v["--borde"], v["--texto"], v["--tenue"]),
                         (derivada["bg"], derivada["bg2"], derivada["panel"], derivada["border"], derivada["text"], derivada["dim"]))
        self.assertEqual(v["--tarjeta-rgb"], " ".join(str(n) for n in derivada["card"]))
        self.assertEqual((v["--ok"], v["--error"], v["--aviso"]), (paleta.OSCURO["ok"], paleta.OSCURO["danger"], paleta.OSCURO["warn"]))
        self.assertEqual(v["--nodo"], derivada["panel"])
        self.assertEqual(v["--bg-sec"], color.fondo_secundario(derivada["bg"], derivada["bg2"], True))

    def test_la_paleta_de_un_fondo_claro_es_la_de_la_ventana(self):
        d = web.datos_paleta("#f4e9cd")
        v = d["variables"]
        self.assertFalse(d["oscuro"])
        self.assertEqual((v["--ok"], v["--nodo"], v["--icono"]), (paleta.CLARO["ok"], paleta.CLARO["icono"], paleta.CLARO["icono"]))
        self.assertEqual(v["--texto"], color.a_hex(color.TEXTO_OSCURO))

    def test_tema_oscuro_o_claro_lo_decide_el_contraste_como_en_la_ventana(self):
        for fondo in ("#000000", "#ffffff", "#808080", "#0a1120", "#4fa3ff"):
            self.assertEqual(web.datos_paleta(fondo)["oscuro"], color.es_oscuro(fondo), fondo)

    def test_las_variables_de_la_paleta_son_las_de_la_hoja_de_estilos(self):
        css = leer("confusb", "recursos", "web", "estilo.css")
        oscuro, claro = css.split("@media (prefers-color-scheme: light)")[:2]
        for fondo in ("#0a1120", "#f4e9cd"):
            for variable in web.datos_paleta(fondo)["variables"]:
                self.assertIn(f"{variable}:", oscuro, variable)
                self.assertIn(f"{variable}:", claro, variable)

    def test_el_tema_claro_de_la_clase_es_el_del_sistema_claro(self):
        css = leer("confusb", "recursos", "web", "estilo.css")

        def declaraciones(selector):
            cuerpo = re.search(re.escape(selector) + r"\s*\{([^}]*)\}", css).group(1)
            return {d.strip().split(":", 1)[0]: d.strip().split(":", 1)[1].strip() for d in cuerpo.split(";") if d.strip() and not d.strip().startswith("color-scheme")}
        self.assertEqual(declaraciones(":root:not(.tema-oscuro)"), declaraciones(":root.tema-claro"))
        self.assertIn("color-scheme: light", css)
        self.assertIn(":root.tema-oscuro { color-scheme: dark; }", css)

    def test_cada_clase_y_variable_que_pone_el_aspecto_existe_en_la_hoja_de_estilos(self):
        css = leer("confusb", "recursos", "web", "estilo.css")
        for clase in ("marco-suave", "marco-sin", "sombra", "cristal", "sin-pie", "titulo-color"):
            self.assertIn("." + clase, css, clase)
        for variable in ("--op", "--esquinas", "--desenfoque", "--color-titulo"):
            self.assertIn(variable, css, variable)


class Servidor(Base):
    def setUp(self):
        super().setUp()
        self.conf.guardar(habilitado=True)
        self.token = self.conf.token()
        self.vig = web.Vigilante(os.path.join(self.tmp.name, "estado"))
        info = usbinfo.DeviceInfo(syspath="/sys/devices/x/1-5", vid="058f", pid="9540", product="Lector")
        info.velocidad = 480
        self.vig.infos["1-5"] = info
        self.app = web.Aplicacion(self.conf, self.vig)
        self.http = web._HTTP("127.0.0.1", 0, self.app)
        self.puerto = self.http.server_address[1]
        threading.Thread(target=self.http.serve_forever, daemon=True).start()
        self.addCleanup(self.cerrar)

    def cerrar(self):
        self.http.shutdown()
        self.http.server_close()

    def pedir(self, metodo, ruta, cuerpo=None, entrar=True):
        c = http.client.HTTPConnection("127.0.0.1", self.puerto, timeout=10)
        cab = {"Authorization": "Bearer " + self.token} if entrar else {}
        if cuerpo is not None:
            cab.update({"Content-Type": "application/json", "X-Confusb": "1"})
            cuerpo = json.dumps(cuerpo)
        c.request(metodo, ruta, body=cuerpo, headers=cab)
        r = c.getresponse()
        datos = r.read()
        c.close()
        try:
            return r.status, json.loads(datos)
        except ValueError:
            return r.status, datos


class PruebasRutas(Servidor):
    def test_las_consultas_nuevas_piden_sesion(self):
        for ruta in ("/api/apariencia", "/api/paleta?color=%231d3557"):
            self.assertEqual(self.pedir("GET", ruta, entrar=False)[0], 401, ruta)
        self.assertEqual(self.pedir("POST", "/api/idioma", {"idioma": "es"}, entrar=False)[0], 401)

    def test_apariencia(self):
        estado, d = self.pedir("GET", "/api/apariencia")
        self.assertEqual(estado, 200)
        self.assertEqual(set(d), {"idiomas", "colores", "marcos", "fondos"})
        self.assertEqual(len(d["idiomas"]), len(i18n.IDIOMAS))

    def test_paleta(self):
        estado, d = self.pedir("GET", "/api/paleta?color=%231d3557")
        self.assertEqual((estado, d["oscuro"], d["variables"]["--bg"]), (200, True, "#1d3557"))

    def test_la_paleta_solo_acepta_colores_de_seis_cifras(self):
        for malo in ("", "rojo", "%23fff", "%23zzzzzz", "1d3557", "%231d3557ff", "%23123456%0a"):
            self.assertEqual(self.pedir("GET", "/api/paleta?color=" + malo)[0], 400, malo)
        self.assertEqual(self.pedir("GET", "/api/paleta")[0], 400)

    def test_cambiar_el_idioma_lo_guarda_y_lo_activa(self):
        estado, d = self.pedir("POST", "/api/idioma", {"idioma": "es"})
        self.assertEqual((estado, d), (200, {"idioma": "es"}))
        self.assertEqual(i18n.activo(), "es")
        self.assertEqual(webconf.Configuracion(self.conf.carpeta).idioma, "es")          # como «--web enable --lang es»
        self.assertEqual(self.pedir("GET", "/api/textos", entrar=False)[1]["subtitulo"], "Dispositivos USB")
        self.assertEqual(self.pedir("GET", "/api/estado")[1]["idioma"], "es")

    def test_cambiar_el_idioma_rehace_lo_que_el_servidor_tenia_traducido(self):
        for cache in (self.app.busquedas, self.app.configuraciones, self.app.sondeos):
            cache.por_ruta["1-5"] = {"acciones": {}, "grupos": [], "listo": True, "inicio": 0}
        with mock.patch.object(self.vig, "retraducir") as retraducir:
            self.assertEqual(self.pedir("POST", "/api/idioma", {"idioma": "fr"})[0], 200)
        for cache in (self.app.busquedas, self.app.configuraciones, self.app.sondeos):
            self.assertEqual(cache.por_ruta, {})
        retraducir.assert_called_once_with()

    def test_un_idioma_que_no_existe_o_que_no_es_texto_se_rechaza(self):
        for malo in ("klingon", "", "ES", ["es"], 5, None, "../es"):
            self.assertEqual(self.pedir("POST", "/api/idioma", {"idioma": malo})[0], 400, malo)
        self.assertEqual(self.pedir("POST", "/api/idioma", {})[0], 400)
        self.assertEqual(i18n.activo(), "en")
        self.assertEqual(self.conf.idioma, "")

    def test_con_el_servidor_en_solo_lectura_no_se_cambia(self):
        self.conf.guardar(acciones=False)
        self.assertEqual(self.pedir("POST", "/api/idioma", {"idioma": "es"})[0], 403)
        self.assertEqual((i18n.activo(), self.conf.idioma), ("en", ""))

    def test_si_no_se_puede_escribir_la_configuracion_se_dice_y_el_idioma_no_cambia(self):
        with mock.patch.object(self.conf, "guardar", side_effect=PermissionError("sin permiso")):
            estado, _d = self.pedir("POST", "/api/idioma", {"idioma": "es"})
        self.assertEqual((estado, i18n.activo()), (500, "en"))

    def test_los_textos_de_la_pagina_para_los_ajustes_estan_traducidos_en_la_ventana(self):
        pot = leer("po", "confusb.pot")
        for clave in ("ajustes", "ajustes_tarjetas", "opacidad", "esquinas", "cristal", "desenfoque", "color_titulo", "marco", "sombra",
                      "pie_tarjetas", "ver_actividad", "ver_puertos", "fondo_ventana", "color_fondo", "restablecer", "cerrar", "idioma"):
            self.assertIn(f'msgid "{web.TEXTOS[clave]}"', pot, clave)


class PruebasVaciarYRetraducir(Base):
    def test_vaciar_tira_todo_lo_buscado(self):
        b = web.Busquedas()
        b.por_ruta["1-5"] = {"listo": True, "grupos": [], "acciones": {}, "inicio": 0}
        b.vaciar()
        self.assertEqual(b.por_ruta, {})

    def test_retraducir_calcula_de_nuevo_lo_de_cada_dispositivo(self):
        v = web.Vigilante(os.path.join(self.tmp.name, "estado"))
        a, b = (usbinfo.DeviceInfo(syspath=f"/sys/devices/x/{n}") for n in ("1-1", "1-2"))
        v.infos = {"1-1": a, "1-2": b}
        with mock.patch.object(web.Vigilante, "completar") as completar:
            v.retraducir()
        self.assertEqual([c.args[0] for c in completar.call_args_list], [a, b])


class PruebasPagina(unittest.TestCase):
    def test_la_pagina_carga_los_ajustes_antes_que_la_aplicacion_y_el_servidor_los_ofrece(self):
        pagina = leer("confusb", "recursos", "web", "pagina.plantilla")
        self.assertLess(pagina.index('src="/ajustes.js"'), pagina.index('src="/app.js"'))
        self.assertIn("/ajustes.js", web.ESTATICOS)
        self.assertTrue(os.path.exists(os.path.join(web.RECURSOS, web.ESTATICOS["/ajustes.js"][0])))

    def test_los_ajustes_no_usan_innerhtml(self):
        js = re.sub(r"/\*.*?\*/|//[^\n]*", "", leer("confusb", "recursos", "web", "ajustes.js"), flags=re.S)
        for peligroso in (".innerHTML", ".outerHTML", "insertAdjacentHTML", "document.write", "eval("):
            self.assertNotIn(peligroso, js)

    def test_cada_navegador_guarda_los_suyos_y_no_se_manda_nada_al_servidor(self):
        js = leer("confusb", "recursos", "web", "app.js")
        self.assertIn("localStorage.setItem(AJ.CLAVE", js)
        # lo que la página manda al servidor con POST: ni los ajustes de aspecto ni el color; solo el idioma (que es del servicio)
        self.assertEqual(sorted(set(re.findall(r'api\("(/api/[a-z]+)", ', js))),
                         ["/api/accion", "/api/entrar", "/api/idioma", "/api/puerto", "/api/salir"])

    def test_si_el_servicio_cambia_de_idioma_la_pagina_se_recarga(self):
        js = leer("confusb", "recursos", "web", "app.js")
        self.assertIn("estado.idioma !== idiomaDePagina) return location.reload()", js)
        self.assertIn("idiomaDePagina = estado.idioma;", js)


if __name__ == "__main__":
    unittest.main()
