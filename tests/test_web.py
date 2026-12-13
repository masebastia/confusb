# SPDX-License-Identifier: GPL-3.0-or-later
"""El acceso web: configuración y token, sesiones, vigilante de conexiones, acciones y el servidor HTTP de verdad."""
import http.client
import json
import os
import socket
import stat
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

from confusb import fondosvg, i18n, iconos, paleta, paquetes, resolver, usbinfo, web, webconf, webservicio


DIRECCIONES_REALES = webconf.direcciones_locales      # Base la sustituye en cada prueba; esta es la de verdad


def libre() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    puerto = s.getsockname()[1]
    s.close()
    return puerto


def dispositivo(nombre="1-5", vid="058f", pid="9540", titulo="Lector de prueba", hub=False):
    info = usbinfo.DeviceInfo(syspath=f"/sys/devices/x/{nombre}", vid=vid, pid=pid, product=titulo)
    info.dev_class = 0x09 if hub else 0x00
    info.drivers = ["usbhid"]
    info.velocidad = 480
    return info


class Base(unittest.TestCase):
    def setUp(self):
        i18n.activar("en")
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.conf_dir = os.path.join(self.tmp.name, "conf")
        self.estado_dir = os.path.join(self.tmp.name, "estado")
        self.conf = webconf.Configuracion(self.conf_dir)
        parche = mock.patch.object(webconf, "direcciones_locales", return_value=[])    # no depende de la red de quien prueba
        self.direcciones = parche.start()
        self.addCleanup(parche.stop)


class PruebasConfiguracion(Base):
    def test_por_defecto_esta_apagado_y_solo_en_local(self):
        self.assertFalse(self.conf.habilitado)
        self.assertEqual(self.conf.direccion, "127.0.0.1")
        self.assertTrue(self.conf.local)
        self.assertTrue(self.conf.acciones)

    def test_guardar_y_volver_a_leer(self):
        self.conf.guardar(habilitado=True, puerto=9000, idioma="es")
        otra = webconf.Configuracion(self.conf_dir)
        self.assertEqual((otra.habilitado, otra.puerto, otra.idioma), (True, 9000, "es"))
        self.assertEqual(stat.S_IMODE(os.stat(self.conf.ruta).st_mode), 0o644)    # sin secretos: se puede leer

    def test_valores_raros_se_ignoran(self):
        os.makedirs(self.conf_dir)
        with open(self.conf.ruta, "w") as f:
            json.dump({"habilitado": "si", "puerto": 99999, "direccion": "no-es-una-ip", "acciones": 1}, f)
        v = self.conf.cargar()
        self.assertEqual(v, webconf.DEFECTOS)

    def test_archivo_roto_vale_los_defectos(self):
        os.makedirs(self.conf_dir)
        with open(self.conf.ruta, "w") as f:
            f.write("{no es json")
        self.assertEqual(self.conf.cargar(), webconf.DEFECTOS)

    def test_el_token_se_crea_una_vez_y_solo_lo_lee_el_dueno(self):
        t = self.conf.token()
        self.assertGreaterEqual(len(t), 30)
        self.assertEqual(self.conf.token(), t)
        self.assertEqual(stat.S_IMODE(os.stat(self.conf.ruta_token).st_mode), 0o600)

    def test_token_nuevo_invalida_el_anterior(self):
        antes = self.conf.token()
        despues = self.conf.nuevo_token()
        self.assertNotEqual(antes, despues)
        self.assertEqual(self.conf.token(), despues)
        self.assertEqual(stat.S_IMODE(os.stat(self.conf.ruta_token).st_mode), 0o600)

    def test_sin_crear_no_inventa_el_token(self):
        self.assertIsNone(self.conf.token(crear=False))
        self.assertFalse(os.path.exists(self.conf.ruta_token))

    def test_la_firma_cambia_al_escribir(self):
        antes = self.conf.firma()
        self.conf.guardar(puerto=8500)
        self.assertNotEqual(self.conf.firma(), antes)

    def test_url_en_local_y_en_la_red(self):
        self.assertEqual(self.conf.url(), "http://localhost:8420/")
        self.conf.guardar(direccion="192.168.1.5", puerto=9000)
        self.assertEqual(self.conf.url(), "http://192.168.1.5:9000/")
        self.assertFalse(self.conf.local)
        self.conf.guardar(direccion="::1")
        self.assertTrue(self.conf.local)

    def test_la_url_lleva_el_token_tras_la_almohadilla(self):
        t = self.conf.token()
        self.assertTrue(self.conf.url(con_token=True).endswith("/#token=" + t))

    def test_https_si_hay_certificado_y_clave(self):
        self.conf.guardar(certificado="/a.pem", clave="/a.key")
        self.assertTrue(self.conf.https)
        self.assertTrue(self.conf.url().startswith("https://"))

    def test_es_local(self):
        self.assertTrue(webconf.es_local("127.0.0.1"))
        self.assertFalse(webconf.es_local("0.0.0.0"))
        self.assertFalse(webconf.es_local("::"))


class PruebasOrdenes(Base):
    def ejecutar(self, *args, root=True, instalado=True, **kw):
        with mock.patch("os.geteuid", return_value=0 if root else 1000), \
                mock.patch("confusb.webconf.servicio_activo", return_value="active"), \
                mock.patch("confusb.webconf.servicio_instalado", return_value=instalado), \
                mock.patch("builtins.print") as p:
            codigo = webconf.orden(*args, carpeta=self.conf_dir, **kw)
        return codigo, "\n".join(str(c.args[0]) for c in p.call_args_list if c.args)

    def test_habilitar_y_deshabilitar(self):
        self.assertEqual(self.ejecutar("enable")[0], 0)
        self.assertTrue(webconf.Configuracion(self.conf_dir).habilitado)
        self.assertTrue(os.path.exists(self.conf.ruta_token))     # el token existe antes de la primera entrada
        self.assertEqual(self.ejecutar("disable")[0], 0)
        self.assertFalse(webconf.Configuracion(self.conf_dir).habilitado)

    def test_sin_el_servicio_instalado_no_se_habilita_y_se_dice_que_paquete_falta(self):
        codigo, texto = self.ejecutar("enable", instalado=False)
        self.assertEqual(codigo, 1)
        self.assertFalse(os.path.exists(self.conf.ruta))       # no se escribe nada
        self.assertIn("confusb-web", texto)                         # dice qué paquete falta

    def test_el_estado_sin_el_servicio_instalado_lo_dice(self):
        codigo, texto = self.ejecutar("status", instalado=False)
        self.assertEqual(codigo, 0)
        self.assertIn("confusb-web", texto)
        self.assertNotIn("active", texto)

    def test_deshabilitar_sigue_pudiendose_sin_el_servicio(self):
        self.assertEqual(self.ejecutar("disable", instalado=False)[0], 0)

    def test_habilitar_con_direccion_puerto_e_idioma(self):
        self.assertEqual(self.ejecutar("enable", "0.0.0.0", 9100, "es")[0], 0)
        c = webconf.Configuracion(self.conf_dir)
        self.assertEqual((c.direccion, c.puerto, c.idioma), ("0.0.0.0", 9100, "es"))

    def test_rechaza_direccion_y_puerto_malos(self):
        self.assertEqual(self.ejecutar("enable", "no-es-ip")[0], 2)
        self.assertEqual(self.ejecutar("enable", None, 70000)[0], 2)
        self.assertFalse(webconf.Configuracion(self.conf_dir).habilitado)

    IP_JSON = ('[{"ifname": "lo", "addr_info": []}, {"ifname": "enp3s0", "addr_info": [{"local": "192.168.1.10", '
               '"prefixlen": 24}]}, {"ifname": "wg0", "addr_info": [{"local": "10.8.0.1", "prefixlen": 24}]}, '
               '{"ifname": "eth1", "addr_info": [{"local": "93.184.216.34", "prefixlen": 24}]}]')

    def test_las_redes_son_las_privadas_del_equipo(self):
        self.assertEqual(webconf.redes_locales(self.IP_JSON), ["192.168.1.0/24", "10.8.0.0/24"])    # la pública no
        self.assertEqual(webconf.redes_locales("no es json"), [])
        self.assertEqual(webconf.redes_locales("[]"), [])
        self.assertEqual(webconf.redes_locales('[{"addr_info": [{"local": "x"}]}]'), [])

    def test_las_direcciones_del_equipo_llevan_su_interfaz_y_las_privadas_van_primero(self):
        ips = '[{"ifname": "eth1", "addr_info": [{"local": "93.184.216.34", "prefixlen": 24}]}, ' \
              '{"ifname": "enp3s0", "addr_info": [{"local": "192.168.1.10", "prefixlen": 24}]}, ' \
              '{"ifname": "wg0", "addr_info": [{"local": "10.8.0.1", "prefixlen": 24}, {"local": "192.168.1.10"}]}]'
        self.assertEqual(DIRECCIONES_REALES(ips), [("192.168.1.10", "enp3s0"), ("10.8.0.1", "wg0"),
                                                   ("93.184.216.34", "eth1")])      # sin repetir, la pública al final
        for raro in ("no es json", "[]", "{}", "null", '[{"addr_info": [{"local": "x"}]}]', '[{"addr_info": 3}]', "[3]"):
            with self.subTest(raro):
                self.assertEqual(DIRECCIONES_REALES(raro), [])

    def test_leer_las_direcciones_sin_la_orden_ip_no_rompe(self):
        with mock.patch.object(webconf.subprocess, "run", side_effect=FileNotFoundError("ip")):
            self.assertEqual(DIRECCIONES_REALES(), [])

    def test_escuchando_en_todas_la_url_lleva_la_ip_del_equipo_y_no_su_nombre(self):
        self.direcciones.return_value = [("192.168.1.10", "enp3s0"), ("10.8.0.1", "wg0")]
        self.conf.guardar(direccion="0.0.0.0", puerto=9000)
        with mock.patch.object(webconf.socket, "gethostname", return_value="servidor"):
            self.assertEqual(self.conf.url(), "http://192.168.1.10:9000/")
            self.assertEqual(self.conf.url(con_token=True), "http://192.168.1.10:9000/#token=" + self.conf.token())
        self.conf.guardar(direccion="::")
        self.assertEqual(self.conf.url(), "http://192.168.1.10:9000/")
        self.conf.guardar(certificado="/a.pem", clave="/a.key")
        self.assertEqual(self.conf.url(), "https://192.168.1.10:9000/")

    def test_si_no_se_sabe_ninguna_direccion_la_url_usa_el_nombre_del_equipo(self):
        self.conf.guardar(direccion="0.0.0.0")
        with mock.patch.object(webconf.socket, "gethostname", return_value="servidor"):
            self.assertEqual(self.conf.url(), "http://servidor:8420/")

    def test_con_una_direccion_concreta_no_se_cambia_por_otra(self):
        self.direcciones.return_value = [("192.168.1.10", "enp3s0")]
        self.conf.guardar(direccion="10.8.0.1")
        self.assertEqual(self.conf.url(), "http://10.8.0.1:8420/")
        self.assertEqual(self.conf.urls_de_la_red(), [])
        self.direcciones.assert_not_called()

    def test_las_urls_de_la_red_solo_salen_si_hay_donde_elegir(self):
        self.conf.guardar(direccion="0.0.0.0", puerto=9000)
        self.assertEqual(self.conf.urls_de_la_red(), [])                                     # ninguna conocida
        self.direcciones.return_value = [("192.168.1.10", "enp3s0")]
        self.assertEqual(self.conf.urls_de_la_red(), [])                                     # una sola: basta url()
        self.direcciones.return_value = [("192.168.1.10", "enp3s0"), ("10.8.0.1", "wg0")]
        self.assertEqual(self.conf.urls_de_la_red(), [("http://192.168.1.10:9000/", "enp3s0"),
                                                      ("http://10.8.0.1:9000/", "wg0")])
        self.conf.guardar(direccion="127.0.0.1")
        self.assertEqual(self.conf.urls_de_la_red(), [])

    def test_habilitar_para_la_red_da_la_ip_y_lista_las_demas_con_su_interfaz(self):
        self.direcciones.return_value = [("192.168.1.10", "enp3s0"), ("10.8.0.1", "wg0")]
        codigo, texto = self.ejecutar("enable", "0.0.0.0", 9100)
        self.assertEqual(codigo, 0)
        self.assertIn("Open http://192.168.1.10:9100/ and use the password", texto)
        self.assertIn("This server has several addresses", texto)
        self.assertIn("    http://192.168.1.10:9100/   (enp3s0)", texto)
        self.assertIn("    http://10.8.0.1:9100/   (wg0)", texto)
        self.assertLess(texto.index("several addresses"), texto.index("9100/tcp"))     # antes del aviso del cortafuegos
        _c, texto = self.ejecutar("status")
        self.assertIn("Address: http://192.168.1.10:9100/", texto)
        self.assertIn("    http://10.8.0.1:9100/   (wg0)", texto)
        self.assertNotIn("\n\n", texto)                                    # sin líneas vacías de más

    def test_con_una_sola_direccion_no_hay_lista_y_en_local_tampoco(self):
        self.direcciones.return_value = [("192.168.1.10", "enp3s0")]
        _c, texto = self.ejecutar("enable", "0.0.0.0")
        self.assertIn("Open http://192.168.1.10:8420/", texto)
        self.assertNotIn("several addresses", texto)
        self.direcciones.return_value = [("192.168.1.10", "enp3s0"), ("10.8.0.1", "wg0")]
        _c, texto = self.ejecutar("enable", "127.0.0.1")
        self.assertIn("Open http://localhost:8420/", texto)
        self.assertNotIn("several addresses", texto)
        _c, texto = self.ejecutar("status")
        self.assertNotIn("several addresses", texto)

    def test_la_orden_url_da_una_sola_linea_para_copiarla(self):
        self.direcciones.return_value = [("192.168.1.10", "enp3s0"), ("10.8.0.1", "wg0")]
        self.ejecutar("enable", "0.0.0.0", 9100)
        codigo, texto = self.ejecutar("url")
        self.assertEqual(codigo, 0)
        self.assertEqual(texto, "http://192.168.1.10:9100/#token=" + self.conf.token())    # el botón lo copia tal cual

    def test_el_aviso_dice_el_puerto_y_da_las_ordenes_con_la_red_del_equipo(self):
        texto = "\n".join(webconf.aviso_de_red(9100, ["192.168.1.0/24"]))
        self.assertIn("9100/tcp", texto)
        self.assertIn("sudo ufw allow from 192.168.1.0/24 to any port 9100 proto tcp", texto)
        self.assertIn('source address="192.168.1.0/24" port port="9100" protocol="tcp" accept', texto)
        self.assertIn("opened by hand by the administrator", texto)     # es un paso manual, de quien administra
        self.assertIn("confusb does not change firewalls", texto)
        self.assertNotIn("only an example", texto)

    def test_sin_saber_la_red_el_aviso_la_da_como_ejemplo(self):
        texto = "\n".join(webconf.aviso_de_red(8420, []))
        self.assertIn("192.168.1.0/24", texto)
        self.assertIn("only an example", texto)

    def test_habilitar_para_la_red_avisa_del_cortafuegos_y_en_local_no(self):
        with mock.patch.object(webconf, "redes_locales", return_value=["192.168.1.0/24"]):
            codigo, texto = self.ejecutar("enable", "0.0.0.0", 9100)
            self.assertEqual(codigo, 0)
            self.assertIn("sudo ufw allow from 192.168.1.0/24 to any port 9100 proto tcp", texto)
            _c, texto = self.ejecutar("status")
            self.assertIn("9100/tcp", texto)               # y el estado lo vuelve a decir
            self.ejecutar("enable", "127.0.0.1")
            _c, texto = self.ejecutar("status")
            self.assertNotIn("firewall", texto)
            self.assertNotIn("ufw", texto)

    def test_habilitar_solo_en_local_no_habla_del_cortafuegos(self):
        _c, texto = self.ejecutar("enable")
        self.assertNotIn("firewall", texto)

    def test_el_aviso_solo_cuenta_y_no_ejecuta_nada_del_cortafuegos(self):
        with mock.patch.object(webconf.subprocess, "run", side_effect=lambda cmd, **kw: self.fail(f"ejecutó {cmd}")):
            webconf.aviso_de_red(8420, ["10.0.0.0/8"])

    def test_cambiar_hace_falta_ser_administrador(self):
        codigo, _s = self.ejecutar("enable", root=False)
        self.assertEqual(codigo, 1)
        self.assertFalse(os.path.exists(self.conf.ruta))
        self.assertFalse(os.path.exists(self.conf.ruta_token))

    def test_el_token_solo_se_ve_siendo_administrador(self):
        self.assertEqual(self.ejecutar("token", root=False)[0], 1)
        codigo, salida = self.ejecutar("token")
        self.assertEqual((codigo, salida), (0, self.conf.token()))

    def test_estado_lo_puede_ver_cualquiera(self):
        codigo, salida = self.ejecutar("status", root=False)
        self.assertEqual(codigo, 0)
        self.assertIn("disabled", salida)

    def test_acciones_sí_o_no(self):
        self.ejecutar("actions-off")
        self.assertFalse(webconf.Configuracion(self.conf_dir).acciones)
        self.ejecutar("actions-on")
        self.assertTrue(webconf.Configuracion(self.conf_dir).acciones)

    def test_la_url_con_token(self):
        codigo, salida = self.ejecutar("url")
        self.assertEqual(codigo, 0)
        self.assertIn("#token=" + self.conf.token(), salida)


class PruebasAcciones(unittest.TestCase):
    def test_instalar_con_el_gestor_de_la_distribucion(self):
        for gestor, orden in (("apt", ["apt-get", "install", "-y", "--", "pcscd"]), ("dnf", ["dnf", "install", "-y", "pcsc-lite"]),
                              ("pacman", ["pacman", "-S", "--noconfirm", "--needed", "pcsclite"]),
                              ("zypper", ["zypper", "--non-interactive", "install", "pcsc-lite"])):
            with self.subTest(gestor), mock.patch.dict(os.environ, {"CONFUSB_GESTOR": gestor}):
                carga = [paquetes.nativos("pcscd")[0]]          # la web recibe lo que ofreció el resolver: nombres nativos
                self.assertEqual(web.comando_de("pkg", carga), (orden, 900))

    def test_instalar_solo_con_nombres_de_paquete(self):
        with mock.patch.dict(os.environ, {"CONFUSB_GESTOR": "apt"}):
            self.assertEqual(web.comando_de("pkg", ["pcscd", "libccid"]),
                             (["apt-get", "install", "-y", "--", "pcscd", "libccid"], 900))
        for malo in (["; rm -rf /"], ["-o=APT::Foo"], ["a b"], ["../x"], [], "pcscd", [""], ["a", 3], ["-y"]):
            self.assertIsNone(web.comando_de("pkg", malo), malo)

    def test_flatpak_solo_con_identificador_de_aplicacion(self):
        self.assertEqual(web.comando_de("flatpak", "org.gnome.Foo")[0][-1], "org.gnome.Foo")
        for malo in ("--user", "foo", "a b.c", "org.x; ls", ["org.x.y"], ""):
            self.assertIsNone(web.comando_de("flatpak", malo), malo)

    def test_capture_y_lo_demas(self):
        self.assertEqual(web.comando_de("capture", ["opensc-tool", "--atr"]), (["opensc-tool", "--atr"], 40))
        self.assertIsNone(web.comando_de("capture", []))
        self.assertIsNone(web.comando_de("terminal", ["bash"]))
        self.assertIsNone(web.comando_de("launch", ["bash"]))

    def test_las_sugerencias_solo_ofrecen_lo_ejecutable(self):
        Acc = resolver.Action
        grupo = resolver.Group("G", [resolver.Item("T", "d", "Installed", [
            Acc("Instalar", "pkg", ["pcscd"]), Acc("Abrir", "launch", ["gimp"]), Acc("Term", "terminal", ["htop"]),
            Acc("Web", "url", "https://example.org/"), Acc("Mala", "url", "javascript:alert(1)"),
            Acc("Sin la herramienta", "capture", ["nada"], enabled=False), Acc("Ver", "capture", ["lsusb"])])])
        acciones: dict = {}
        d = web.datos_software(grupo, acciones)
        botones = d["items"][0]["acciones"]
        self.assertEqual([b["etiqueta"] for b in botones], ["Instalar", "Web", "Ver"])
        self.assertEqual(d["items"][0]["nivel"], "ok")
        ident = botones[0]["id"]
        self.assertEqual(acciones[ident][:2], ("pkg", ["pcscd"]))
        self.assertNotIn("url", botones[0])


class PruebasSesiones(unittest.TestCase):
    def setUp(self):
        self.t = [1000.0]
        self.s = web.Sesiones(lambda: "secreto", reloj=lambda: self.t[0])

    def test_con_el_token_se_entra(self):
        sid = self.s.entrar("1.2.3.4", "secreto")
        self.assertTrue(self.s.valida(sid))
        self.assertFalse(self.s.valida("otra"))
        self.assertFalse(self.s.valida(None))

    def test_con_otro_no(self):
        for dado in ("Secreto", "", None, 5, "secreto2"):
            self.assertIsNone(self.s.entrar("1.2.3.4", dado), dado)

    def test_sin_token_configurado_nadie_entra(self):
        s = web.Sesiones(lambda: "")
        self.assertIsNone(s.entrar("1.2.3.4", ""))

    def test_tras_cinco_fallos_se_bloquea_la_direccion_un_minuto(self):
        for _i in range(web.INTENTOS):
            self.assertIsNone(self.s.entrar("1.2.3.4", "mal"))
        self.assertTrue(self.s.bloqueado("1.2.3.4"))
        self.assertIsNone(self.s.entrar("1.2.3.4", "secreto"))      # ni con la buena
        self.assertIsNotNone(self.s.entrar("5.6.7.8", "secreto"))   # otra dirección sí
        self.t[0] += 61
        self.assertFalse(self.s.bloqueado("1.2.3.4"))
        self.assertIsNotNone(self.s.entrar("1.2.3.4", "secreto"))

    def test_las_sesiones_caducan(self):
        sid = self.s.entrar("1.2.3.4", "secreto")
        self.t[0] += web.SESION_S + 1
        self.assertFalse(self.s.valida(sid))

    def test_salir_y_cerrar_todas(self):
        a, b = self.s.entrar("x", "secreto"), self.s.entrar("x", "secreto")
        self.s.salir(a)
        self.assertFalse(self.s.valida(a))
        self.assertTrue(self.s.valida(b))
        self.s.cerrar_todas()
        self.assertFalse(self.s.valida(b))

    def test_si_cambia_el_token_ninguna_sesion_vale(self):
        token = ["secreto"]
        s = web.Sesiones(lambda: token[0])
        sid = s.entrar("x", "secreto")
        self.assertTrue(s.valida(sid))
        token[0] = "otro"
        self.assertFalse(s.valida(sid))
        self.assertFalse(s.valida(sid))

    def test_comprobar_no_crea_sesiones(self):
        self.assertTrue(self.s.comprobar("x", "secreto"))
        self.assertEqual(self.s.activas, {})


class PruebasVigilante(Base):
    def setUp(self):
        super().setUp()
        self.reloj = [1000.0]
        self.v = web.Vigilante(self.estado_dir, reloj=lambda: self.reloj[0])
        self.presentes = {"1-1": dispositivo("1-1", "046d", "c31c", "Teclado")}
        self.v.seguimiento.leer = lambda info: __import__("confusb.actividad", fromlist=["x"]).Lectura(urbs=0)
        self.v.puertos = []

    def ciclo(self):
        with mock.patch("confusb.puertos.leer_puertos", return_value=[]):
            self.v.ciclo(listar=lambda: [f"/sys/devices/x/{n}" for n in self.presentes],
                         leer_info=lambda ruta, with_lsusb=False: self.presentes[os.path.basename(ruta)])

    def avanzar(self, s=2.0):
        self.reloj[0] += s

    def test_lo_que_ya_estaba_no_es_un_evento_y_cuenta_como_conocido(self):
        self.ciclo()
        self.assertEqual(list(self.v.eventos), [])
        self.assertIn("1-1", self.v.infos)
        self.assertTrue(self.v.registro.existe)

    def test_un_dispositivo_nuevo_se_apunta_cuando_se_asienta(self):
        self.ciclo()
        self.presentes["1-5"] = dispositivo("1-5", titulo="Lector")
        self.ciclo()                                  # se ve: se espera un ciclo
        self.assertEqual(list(self.v.eventos), [])
        self.avanzar()
        self.ciclo()
        (e,) = self.v.eventos
        self.assertEqual((e["tipo"], e["ruta"], e["id"], e["titulo"], e["nuevo"]), ("conectado", "1-5", "058f:9540", "Lector", True))

    def test_uno_conocido_no_es_nuevo_la_segunda_vez(self):
        self.ciclo()
        self.presentes["1-5"] = dispositivo("1-5")
        for _i in range(3):
            self.ciclo()
            self.avanzar()
        del self.presentes["1-5"]
        self.ciclo()
        self.presentes["1-5"] = dispositivo("1-5")
        for _i in range(3):
            self.ciclo()
            self.avanzar()
        tipos = [(e["tipo"], e["nuevo"]) for e in self.v.eventos]
        self.assertEqual(tipos, [("conectado", True), ("desconectado", False), ("conectado", False)])

    def test_los_hubs_raiz_no_cuentan(self):
        self.ciclo()
        self.presentes["usb9"] = dispositivo("usb9", vid="1d6b", pid="0002", titulo="root hub", hub=True)
        for _i in range(3):
            self.ciclo()
            self.avanzar()
        self.assertEqual(list(self.v.eventos), [])
        self.assertIn("usb9", self.v.infos)       # pero sí se ve en la lista

    def test_si_se_va_antes_de_asentarse_no_hay_evento(self):
        self.ciclo()
        self.presentes["1-7"] = dispositivo("1-7")
        self.ciclo()
        del self.presentes["1-7"]
        self.avanzar()
        self.ciclo()
        self.assertEqual(list(self.v.eventos), [])
        self.assertNotIn("1-7", self.v.pendientes)

    def test_los_eventos_se_guardan_y_se_recuperan(self):
        self.ciclo()
        self.presentes["1-5"] = dispositivo("1-5")
        for _i in range(2):
            self.ciclo()
            self.avanzar()
        otro = web.Vigilante(self.estado_dir)
        self.assertEqual([e["id"] for e in otro.eventos], ["058f:9540"])

    def test_estado_para_el_navegador(self):
        self.ciclo()
        d = self.v.estado()["dispositivos"][0]
        self.assertEqual((d["ruta"], d["titulo"], d["velocidad"]), ("1-1", "Teclado", "USB 2.0 · 480 Mb/s"))
        self.assertEqual(set(d), {"ruta", "id", "titulo", "fabricante", "emoji", "raiz", "configuracion", "hub", "clases",
                                  "drivers", "controlador", "capacidad", "velocidad", "puerto", "actividad", "gemelo", "n_puertos",
                                  "arbol", "cuenta"})
        self.assertEqual((d["gemelo"], d["n_puertos"], d["cuenta"]), ("", 0, ""))      # no es un hub
        self.assertEqual(d["arbol"], [])
        self.assertIsNone(d["puerto"])          # sin puertos que leer no se sabe dónde está enchufado

    def test_los_hubs_raiz_del_sistema_se_marcan_para_que_la_pagina_no_los_cuente(self):
        self.presentes["usb1"] = dispositivo("usb1", vid="1d6b", pid="0002", titulo="xHCI Host Controller", hub=True)
        self.ciclo()
        raices = {d["ruta"]: d["raiz"] for d in self.v.estado()["dispositivos"]}
        self.assertEqual(raices, {"1-1": False, "usb1": True})

    def test_cada_dispositivo_lleva_el_icono_que_le_pone_la_ventana(self):
        self.ciclo()
        self.assertEqual(self.v.estado()["dispositivos"][0]["emoji"], iconos.emoji_de(self.v.infos["1-1"]))
        self.assertEqual(self.v.estado()["dispositivos"][0]["emoji"], "⌨️")      # se llama «Teclado»

    def test_el_nivel_de_configuracion_sale_traducido_y_sin_nivel_sale_vacio(self):
        with mock.patch.object(web.configuracion, "nivel_rapido", return_value="configurable"):
            self.ciclo()
        self.assertEqual(self.v.estado()["dispositivos"][0]["configuracion"], "Configurable")
        self.v.infos["1-1"].nivel_config = ""
        self.assertEqual(self.v.estado()["dispositivos"][0]["configuracion"], "")

    def test_si_falla_calcular_la_configuracion_el_dispositivo_sale_igual(self):
        with mock.patch.object(web.configuracion, "nivel_rapido", side_effect=OSError("no se puede")), \
                mock.patch.object(web.funciones, "funciones_de", side_effect=ValueError("raro")):
            self.ciclo()
        (d,) = self.v.estado()["dispositivos"]
        self.assertEqual((d["titulo"], d["configuracion"]), ("Teclado", ""))


class PruebasPagina(unittest.TestCase):
    """La página (HTML, JS y CSS) y lo que el servidor le ofrece tienen que casar: sin un navegador de por medio, que un
    texto que pide el JavaScript no exista o una clase del CSS no se use se nota aquí y no en la pantalla."""

    @staticmethod
    def leer(nombre: str) -> str:
        with open(os.path.join(web.RECURSOS, "web", nombre), encoding="utf-8") as f:
            return f.read()

    def test_todos_los_textos_que_pide_el_javascript_los_ofrece_el_servidor(self):
        import re
        pedidos = set(re.findall(r"\bT\.([a-z_]+)", self.leer("app.js") + self.leer("lienzo.js")))
        self.assertTrue(pedidos)
        self.assertEqual(sorted(pedidos - set(web.TEXTOS)), [])

    def test_la_pagina_no_usa_innerhtml_ni_estilos_en_linea(self):
        import re
        for archivo in ("app.js", "lienzo.js", "ajustes.js"):
            js = re.sub(r"/\*.*?\*/|//[^\n]*", "", self.leer(archivo), flags=re.S)       # sin los comentarios
            for peligroso in (".innerHTML", ".outerHTML", "insertAdjacentHTML", "document.write", "eval("):
                self.assertNotIn(peligroso, js, archivo)       # lo que dicta un aparato USB nunca se interpreta como HTML
            self.assertNotIn('setAttribute("style"', js)
        self.assertNotIn("style=", self.leer("pagina.plantilla"))      # la política de contenido (CSP) los bloquea

    def test_la_pagina_carga_el_dibujo_antes_que_la_aplicacion_y_el_servidor_lo_ofrece(self):
        pagina = self.leer("pagina.plantilla")
        self.assertLess(pagina.index('src="/lienzo.js"'), pagina.index('src="/app.js"'))
        self.assertIn("/lienzo.js", web.ESTATICOS)
        self.assertTrue(os.path.exists(os.path.join(web.RECURSOS, web.ESTATICOS["/lienzo.js"][0])))

    def test_los_colores_que_lee_el_dibujo_estan_en_la_hoja_de_estilos(self):
        import re
        css = self.leer("estilo.css")
        oscuro, claro = css.split("@media (prefers-color-scheme: light)")[:2]
        pedidos = set(re.findall(r'v\("(--[a-z]+)"\)', self.leer("app.js")))
        self.assertEqual(pedidos, {"--texto", "--tenue", "--borde", "--nodo", "--entrada", "--salida"})
        for variable in pedidos:
            self.assertIn(f"{variable}:", oscuro, variable)
            self.assertIn(f"{variable}:", claro, variable)

    def test_el_atributo_hidden_gana_siempre(self):
        """Una tarjeta oculta con «hidden» que lleva un «display: flex» en el CSS saldría vacía en pantalla."""
        self.assertIn("[hidden] { display: none !important; }", self.leer("estilo.css"))

    def test_el_dibujo_usa_los_colores_del_escritorio(self):
        import re
        css = self.leer("estilo.css")
        oscuro, claro = css.split("@media (prefers-color-scheme: light)")[:2]
        with open(os.path.join(os.path.dirname(web.RECURSOS), "grafica.py"), encoding="utf-8") as f:
            azul_oscuro, azul_claro = re.search(r'return "(#[0-9a-f]{6})" if AJUSTES.oscuro else "(#[0-9a-f]{6})"', f.read()).groups()
        self.assertIn(f"--entrada: {azul_oscuro};", oscuro)           # hacia el dispositivo: el azul de la ventana
        self.assertIn(f"--entrada: {azul_claro};", claro)
        self.assertIn(f"--salida: {paleta.OSCURO['ok']};", oscuro)      # desde el dispositivo: el verde «ok» de la paleta
        self.assertIn(f"--salida: {paleta.CLARO['ok']};", claro)
        self.assertIn(f"--nodo: {paleta.CLARO['icono']};", claro)       # el fondo de los nodos: pizarra en el tema claro
        self.assertIn("--nodo: var(--panel);", oscuro)

    def test_la_paleta_de_la_web_es_la_de_la_ventana(self):
        css = self.leer("estilo.css")
        oscuro, claro = css.split("@media (prefers-color-scheme: light)")[:2]
        for nombre, valores in (("oscuro", oscuro), ("claro", claro)):
            p = paleta.OSCURO if nombre == "oscuro" else paleta.CLARO
            for clave, variable in (("bg", "--bg"), ("bg2", "--bg2"), ("panel", "--panel"), ("border", "--borde"),
                                    ("text", "--texto"), ("dim", "--tenue"), ("ok", "--ok"), ("warn", "--aviso"),
                                    ("danger", "--error")):
                self.assertIn(f"{variable}: {p[clave]};", valores, f"{variable} del tema {nombre}")


class PruebasTrabajos(unittest.TestCase):
    def esperar(self, t, s=10):
        fin = time.time() + s
        while t.estado == "ejecutando" and time.time() < fin:
            time.sleep(0.02)

    def test_ejecuta_y_guarda_la_salida(self):
        ts = web.Trabajos()
        t = ts.lanzar("eco", [sys.executable, "-c", "print('hola')"], 10)
        self.esperar(t)
        self.assertEqual((t.estado, t.codigo, t.salida.strip()), ("hecho", 0, "hola"))

    def test_un_fallo_se_ve(self):
        t = web.Trabajos().lanzar("mal", [sys.executable, "-c", "import sys; print('x'); sys.exit(3)"], 10)
        self.esperar(t)
        self.assertEqual((t.estado, t.codigo), ("error", 3))

    def test_programa_que_no_existe(self):
        t = web.Trabajos().lanzar("nada", ["/no/existe/seguro"], 10)
        self.esperar(t)
        self.assertEqual((t.estado, t.codigo), ("error", 127))

    def test_de_uno_en_uno(self):
        ts = web.Trabajos()
        primero = ts.lanzar("largo", [sys.executable, "-c", "import time; time.sleep(2)"], 10)
        self.assertIsNone(ts.lanzar("otro", ["true"], 10))
        primero.estado = "hecho"                                             # se da por terminado para seguir
        self.assertIsNotNone(ts.lanzar("otro", ["true"], 10))

    def test_el_tiempo_maximo_mata_la_orden(self):
        t = web.Trabajos().lanzar("eterno", [sys.executable, "-c", "import time; time.sleep(30)"], 0.3)
        self.esperar(t)
        self.assertEqual(t.estado, "error")


class PruebasServidor(Base):
    """El servidor HTTP de verdad, en un puerto libre, con dispositivos inventados."""

    def setUp(self):
        super().setUp()
        self.conf.guardar(habilitado=True)
        self.token = self.conf.token()
        self.vig = web.Vigilante(self.estado_dir)
        self.vig.infos["1-5"] = dispositivo("1-5", titulo="<img src=x onerror=alert(1)>")
        self.app = web.Aplicacion(self.conf, self.vig)
        self.http = web._HTTP("127.0.0.1", 0, self.app)
        self.puerto = self.http.server_address[1]
        threading.Thread(target=self.http.serve_forever, daemon=True).start()
        self.addCleanup(self.cerrar)

    def cerrar(self):
        self.http.shutdown()
        self.http.server_close()

    def pedir(self, metodo, ruta, cuerpo=None, cabeceras=None, host=None):
        c = http.client.HTTPConnection("127.0.0.1", self.puerto, timeout=10)
        h = dict(cabeceras or {})
        if cuerpo is not None:
            h.setdefault("Content-Type", "application/json")
            h.setdefault("X-Confusb", "1")
            cuerpo = json.dumps(cuerpo)
        if host:
            c.putrequest(metodo, ruta, skip_host=True)
            c.putheader("Host", host)
            for k, v in h.items():
                c.putheader(k, v)
            c.putheader("Content-Length", str(len(cuerpo or "")))
            c.endheaders(cuerpo.encode() if cuerpo else None)
        else:
            c.request(metodo, ruta, body=cuerpo, headers=h)
        r = c.getresponse()
        datos = r.read()
        c.close()
        try:
            return r.status, r, json.loads(datos)
        except ValueError:
            return r.status, r, datos

    def entrar(self) -> dict:
        estado, r, _d = self.pedir("POST", "/api/entrar", {"token": self.token})
        self.assertEqual(estado, 200)
        cookie = r.getheader("Set-Cookie")
        self.assertIn("HttpOnly", cookie)
        self.assertIn("SameSite=Strict", cookie)
        return {"Cookie": cookie.split(";")[0]}

    def test_la_pagina_y_los_textos_son_publicos_y_la_api_no(self):
        for ruta in ("/", "/app.js", "/estilo.css", "/logo.svg", "/icono.svg", "/api/textos", "/fondo-oscuro.svg",
                     "/fondo-claro.svg", "/icono-claro.svg", "/logo-claro.svg"):
            self.assertEqual(self.pedir("GET", ruta)[0], 200, ruta)
        for ruta in ("/api/estado", "/api/dispositivo?ruta=1-5", "/api/software?ruta=1-5", "/api/sesion",
                     "/api/trabajo?id=x"):
            self.assertEqual(self.pedir("GET", ruta)[0], 401, ruta)

    def test_el_fondo_es_el_de_la_ventana_en_su_paleta_clara_y_oscura(self):
        _e, r, oscuro = self.pedir("GET", "/fondo-oscuro.svg")
        self.assertEqual(r.getheader("Content-Type"), "image/svg+xml")
        _e, _r, claro = self.pedir("GET", "/fondo-claro.svg")
        self.assertIn(b"<svg", oscuro)
        self.assertEqual(oscuro, fondosvg.svg(True).encode())
        self.assertEqual(claro, fondosvg.svg(False).encode())
        self.assertNotEqual(oscuro, claro)

    def test_el_emblema_y_el_logo_tienen_su_variante_para_el_tema_claro(self):
        for oscuro, claro in (("/icono.svg", "/icono-claro.svg"), ("/logo.svg", "/logo-claro.svg")):
            _e, r, d_oscuro = self.pedir("GET", oscuro)
            _e, r2, d_claro = self.pedir("GET", claro)
            self.assertEqual(r2.getheader("Content-Type"), "image/svg+xml")
            self.assertIn(b"#3fb950", d_oscuro)
            self.assertNotIn(b"#3fb950", d_claro)                                    # el verde de marca del tema claro
            self.assertIn(paleta.CLARO["brand"].encode(), d_claro)

    def test_cabeceras_de_seguridad(self):
        _e, r, _d = self.pedir("GET", "/")
        self.assertIn("script-src 'self'", r.getheader("Content-Security-Policy"))
        self.assertEqual(r.getheader("X-Frame-Options"), "DENY")
        self.assertEqual(r.getheader("X-Content-Type-Options"), "nosniff")
        self.assertEqual(r.getheader("Referrer-Policy"), "no-referrer")
        self.assertEqual(r.getheader("Server"), "confusb")

    def test_entrar_con_la_contrasena_mala(self):
        estado, r, _d = self.pedir("POST", "/api/entrar", {"token": "no"})
        self.assertEqual(estado, 401)
        self.assertIsNone(r.getheader("Set-Cookie"))

    def test_con_la_cookie_se_ve_el_estado_y_el_html_viene_como_dato(self):
        cookie = self.entrar()
        estado, _r, d = self.pedir("GET", "/api/estado", cabeceras=cookie)
        self.assertEqual(estado, 200)
        self.assertEqual(d["dispositivos"][0]["titulo"], "<img src=x onerror=alert(1)>")   # lo pinta textContent
        self.assertEqual(d["version"], web.__version__)
        self.assertIn("cpu", d)

    def test_tambien_vale_el_token_como_bearer(self):
        estado, _r, _d = self.pedir("GET", "/api/estado", cabeceras={"Authorization": "Bearer " + self.token})
        self.assertEqual(estado, 200)
        self.assertEqual(self.app.sesiones.activas, {})
        estado, _r, _d = self.pedir("GET", "/api/estado", cabeceras={"Authorization": "Bearer mal"})
        self.assertEqual(estado, 401)

    def test_salir_cierra_la_sesion(self):
        cookie = self.entrar()
        self.assertEqual(self.pedir("POST", "/api/salir", {}, cookie)[0], 200)
        self.assertEqual(self.pedir("GET", "/api/estado", cabeceras=cookie)[0], 401)

    def test_los_post_exigen_json_y_la_cabecera(self):
        c = http.client.HTTPConnection("127.0.0.1", self.puerto, timeout=10)
        c.request("POST", "/api/entrar", body=json.dumps({"token": self.token}), headers={"Content-Type": "application/json"})
        self.assertEqual(c.getresponse().status, 400)        # sin X-Confusb: un formulario de otra web no vale
        c = http.client.HTTPConnection("127.0.0.1", self.puerto, timeout=10)
        c.request("POST", "/api/entrar", body="token=" + self.token, headers={"X-Confusb": "1"})
        self.assertEqual(c.getresponse().status, 400)

    def test_un_origen_ajeno_se_rechaza(self):
        estado, _r, _d = self.pedir("POST", "/api/entrar", {"token": self.token}, {"Origin": "http://evil.example"})
        self.assertEqual(estado, 400)

    def test_nombre_de_host_ajeno_se_rechaza_en_local(self):
        self.assertEqual(self.pedir("GET", "/", host="evil.example:80")[0], 421)
        self.assertEqual(self.pedir("GET", "/", host=f"localhost:{self.puerto}")[0], 200)

    def test_ruta_de_dispositivo_inventada(self):
        cookie = self.entrar()
        for ruta in ("../../etc", "9-9", "", "1-5/../../x"):
            self.assertEqual(self.pedir("GET", "/api/dispositivo?ruta=" + ruta, cabeceras=cookie)[0], 404, ruta)

    def test_bloqueo_tras_demasiados_fallos(self):
        for _i in range(web.INTENTOS):
            with mock.patch("time.sleep"):
                self.pedir("POST", "/api/entrar", {"token": "no"})
        self.assertEqual(self.pedir("POST", "/api/entrar", {"token": self.token})[0], 429)

    def test_acciones_desactivadas(self):
        cookie = self.entrar()
        self.conf.guardar(acciones=False)
        estado, _r, _d = self.pedir("POST", "/api/accion", {"ruta": "1-5", "id": "x"}, cookie)
        self.assertEqual(estado, 403)

    def test_solo_se_ejecuta_lo_que_el_servidor_ofrecio(self):
        cookie = self.entrar()
        self.assertEqual(self.pedir("POST", "/api/accion", {"ruta": "1-5", "id": "inventado"}, cookie)[0], 404)
        self.assertEqual(self.pedir("POST", "/api/accion", {"ruta": 5, "id": []}, cookie)[0], 400)
        self.assertEqual(self.pedir("POST", "/api/accion", {"ruta": "1-5", "cmd": ["id"]}, cookie)[0], 400)
        self.app.busquedas.por_ruta["1-5"] = {"acciones": {"abc": ("capture", [sys.executable, "-c", "print('ok')"], "Eco")},
                                              "grupos": [], "listo": True, "inicio": time.time()}
        estado, _r, d = self.pedir("POST", "/api/accion", {"ruta": "1-5", "id": "abc"}, cookie)
        self.assertEqual(estado, 200)
        fin = time.time() + 10
        while time.time() < fin:
            _e, _r, t = self.pedir("GET", "/api/trabajo?id=" + d["trabajo"], cabeceras=cookie)
            if t["estado"] != "ejecutando":
                break
            time.sleep(0.05)
        self.assertEqual((t["estado"], t["salida"].strip()), ("hecho", "ok"))

    def test_una_accion_que_el_servidor_no_admite_no_se_ejecuta(self):
        cookie = self.entrar()
        self.app.busquedas.por_ruta["1-5"] = {"acciones": {"zzz": ("pkg", ["; reboot"], "Mala")},
                                              "grupos": [], "listo": True, "inicio": time.time()}
        self.assertEqual(self.pedir("POST", "/api/accion", {"ruta": "1-5", "id": "zzz"}, cookie)[0], 400)

    def test_textos_traducidos(self):
        _e, _r, en = self.pedir("GET", "/api/textos")
        self.assertEqual(en["salir"], "Sign out")
        i18n.activar("es")
        _e, _r, es = self.pedir("GET", "/api/textos")
        self.assertEqual(set(en), set(web.TEXTOS))
        self.assertEqual(es["subtitulo"], "Dispositivos USB")
        self.assertEqual(es["conectados_n"], "Dispositivos USB conectados: {n}")
        self.assertEqual(es["ver_info"], "Ver información →")             # los textos son los mismos que los de la ventana


class PruebasServicio(Base):
    def setUp(self):
        super().setUp()
        self.t = [1000.0]
        self.s = webservicio.Servicio(self.conf, self.estado_dir, reloj=lambda: self.t[0])
        self.addCleanup(self.parar)

    def parar(self):
        self.s._cerrar()
        if self.s.vigilante:
            self.s.vigilante.parar.set()

    def abierto(self, puerto: int) -> bool:
        try:
            socket.create_connection(("127.0.0.1", puerto), timeout=1).close()
            return True
        except OSError:
            return False

    def test_sin_habilitar_no_abre_ningun_puerto_ni_vigila(self):
        self.s.aplicar()
        self.assertIsNone(self.s.http)
        self.assertIsNone(self.s.vigilante)

    def test_habilitar_abre_el_puerto_y_deshabilitar_lo_cierra(self):
        puerto = libre()
        self.conf.guardar(habilitado=True, puerto=puerto)
        self.s.aplicar()
        self.assertTrue(self.abierto(puerto))
        self.assertEqual(self.s.direccion, ("127.0.0.1", puerto))
        self.conf.guardar(habilitado=False)
        self.s.aplicar()
        self.assertFalse(self.abierto(puerto))

    def test_cambiar_de_puerto(self):
        a, b = libre(), libre()
        self.conf.guardar(habilitado=True, puerto=a)
        self.s.aplicar()
        self.conf.guardar(puerto=b)
        self.s.aplicar()
        self.assertFalse(self.abierto(a))
        self.assertTrue(self.abierto(b))

    def test_puerto_ocupado_no_tumba_el_servicio(self):
        ocupado = socket.socket()
        ocupado.bind(("127.0.0.1", 0))
        ocupado.listen()
        self.addCleanup(ocupado.close)
        self.conf.guardar(habilitado=True, puerto=ocupado.getsockname()[1])
        self.s.aplicar()
        self.assertIsNone(self.s.http)
        self.s.aplicar()                      # no insiste en cada vuelta
        self.assertIsNone(self.s.http)

    def test_si_no_puede_abrir_el_puerto_lo_vuelve_a_intentar(self):
        """P. ej. al arrancar el servidor, antes de que la red tenga puesta la dirección en la que debe escuchar."""
        ocupado = socket.socket()
        ocupado.bind(("127.0.0.1", 0))
        ocupado.listen()
        puerto = ocupado.getsockname()[1]
        self.conf.guardar(habilitado=True, puerto=puerto)
        self.s.aplicar()
        self.assertIsNone(self.s.http)
        ocupado.close()                       # ya está libre
        self.t[0] += webservicio.REINTENTO - 1
        self.s.aplicar()
        self.assertIsNone(self.s.http)        # todavía no toca
        self.t[0] += 2
        self.s.aplicar()
        self.assertTrue(self.abierto(puerto))

    def test_un_token_nuevo_cierra_las_sesiones(self):
        self.conf.guardar(habilitado=True, puerto=libre())
        self.s.aplicar()
        sid = self.s.app.sesiones.entrar("x", self.conf.token())
        self.assertTrue(self.s.app.sesiones.valida(sid))
        self.conf.nuevo_token()
        self.assertFalse(self.s.app.sesiones.valida(sid))       # en el acto, sin esperar a que el servicio relea

    def test_el_idioma_sale_de_la_configuracion(self):
        self.conf.guardar(habilitado=True, puerto=libre(), idioma="es")
        self.s.aplicar()
        self.assertEqual(i18n.activo(), "es")
        self.conf.guardar(idioma="fr")                # un cambio de idioma se aplica sin cerrar el puerto
        self.s.aplicar()
        self.assertEqual(i18n.activo(), "fr")
        self.assertIsNotNone(self.s.http)

    def test_en_reposo_no_trae_el_servidor(self):
        import subprocess
        codigo = ("import sys; from confusb import webservicio, webconf; s = webservicio.Servicio(webconf.Configuracion(sys.argv[1])); "
                  "s.aplicar(); print('confusb.web' in sys.modules, 'gi' in sys.modules)")
        r = subprocess.run([sys.executable, "-c", codigo, self.conf_dir], capture_output=True, text=True,
                           cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        self.assertEqual(r.stdout.strip(), "False False", r.stderr)


if __name__ == "__main__":
    unittest.main()
