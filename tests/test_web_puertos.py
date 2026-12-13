# SPDX-License-Identifier: GPL-3.0-or-later
"""Los puertos en la web: el servicio aprende cuáles son conectores de verdad (los que han tenido algo enchufado), lo
guarda en /var/lib/confusb, cuenta en la tarjeta de cada dispositivo a qué puerto está enchufado y deja decir dónde está
cada puerto del equipo (todo con un sysfs falso y sin red)."""
import http.client
import json
import os
import tempfile
import threading
import unittest
from unittest import mock

from confusb import i18n, puertos, usbinfo, web, webconf

try:
    from .test_puertos_usuario import P2, P3, P5, desenchufar, enchufar, equipo_pci
except ImportError:          # «unittest discover -s tests» (como en la construcción del paquete): sin paquete «tests»
    from test_puertos_usuario import P2, P3, P5, desenchufar, enchufar, equipo_pci


def dispositivo(nombre, titulo="Pen drive"):
    info = usbinfo.DeviceInfo(syspath=f"/sys/devices/x/{nombre}", vid="058f", pid="9540", product=titulo)
    info.drivers = ["usb-storage"]
    info.velocidad = 480
    return info


class Base(unittest.TestCase):
    def setUp(self):
        i18n.activar("en")
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.s = equipo_pci()
        self.addCleanup(self.s.borrar)
        self.addCleanup(__import__("shutil").rmtree, self.s.raiz + ".dev", True)
        self.carpeta = os.path.join(self.tmp.name, "estado")
        self.v = web.Vigilante(self.carpeta)
        self.fichero = os.path.join(self.carpeta, "puertos.json")

    def leer(self):
        """Lo que ve el servicio en este momento: los puertos del sysfs falso, como los pasa a la página."""
        self.v.poner_puertos(puertos.leer_puertos(self.s.raiz))
        return web.datos_puertos(self.v.puertos, [])

    def libres(self):
        return {p["clave"]: p for p in self.leer()["libres"]}


class PruebasAprendizaje(Base):
    def test_solo_cuentan_los_puertos_que_han_tenido_algo_enchufado(self):
        d = self.leer()
        self.assertEqual(d["libres"], [])                      # el puerto 2 está libre pero no se ha usado nunca
        self.assertEqual(d["resumen"], "0 free of 2")          # los dos con algo enchufado
        self.assertEqual(d["sin_usar"], 1)
        self.assertTrue(d["hay_ubicables"])
        self.assertEqual(sorted(puertos.leer_datos(self.fichero)), [P3, P5])

    def test_un_puerto_usado_sigue_siendo_un_conector_al_desenchufar(self):
        self.leer()
        desenchufar(self.s, "usb1", 5)
        libres = self.libres()
        self.assertEqual(list(libres), [P5])
        self.assertEqual((libres[P5]["tipo"], libres[P5]["velocidad"], libres[P5]["libre"]), ("USB 2.0", "480 Mb/s", True))
        self.assertEqual(self.leer()["resumen"], "1 free of 2")

    def test_lo_aprendido_se_recuerda_tras_reiniciar_el_servicio(self):
        self.leer()
        desenchufar(self.s, "usb1", 5)
        otro = web.Vigilante(self.carpeta)
        otro.poner_puertos(puertos.leer_puertos(self.s.raiz))
        self.assertEqual([p["clave"] for p in web.datos_puertos(otro.puertos, [])["libres"]], [P5])

    def test_un_puerto_nuevo_con_algo_enchufado_se_aprende(self):
        self.leer()
        enchufar(self.s, "usb1", 2, "1-2")
        self.leer()
        self.assertIn(P2, puertos.leer_datos(self.fichero))
        self.assertEqual(self.leer()["sin_usar"], 0)

    def test_un_fichero_roto_no_tumba_nada(self):
        os.makedirs(self.carpeta, exist_ok=True)
        with open(self.fichero, "w") as f:
            f.write("{no es json")
        self.assertEqual(self.leer()["resumen"], "0 free of 2")
        self.assertEqual(sorted(puertos.leer_datos(self.fichero)), [P3, P5])      # y lo vuelve a escribir bien

    def test_si_no_se_puede_guardar_el_servicio_sigue(self):
        with mock.patch.object(puertos, "escribir_datos", return_value=False):
            d = self.leer()
        self.assertEqual(d["resumen"], "0 free of 2")


class PruebasUbicacion(Base):
    def setUp(self):
        super().setUp()
        self.leer()
        desenchufar(self.s, "usb1", 5)
        self.leer()

    def test_se_puede_decir_donde_esta_un_puerto_y_se_guarda(self):
        self.assertTrue(self.v.situar_puerto(P5, "back"))
        p = self.libres()[P5]
        self.assertEqual(p["ubicacion"], "back")
        self.assertIn("Rear", p["etiqueta"])
        self.assertEqual(puertos.leer_datos(self.fichero)[P5], {"fisico": True, "lugar": "back"})

    def test_se_puede_dejar_sin_indicar(self):
        self.v.situar_puerto(P5, "front")
        self.assertTrue(self.v.situar_puerto(P5, ""))
        self.assertNotIn("lugar", puertos.leer_datos(self.fichero)[P5])

    def test_no_se_admite_cualquier_cosa(self):
        for clave, lugar in ((P5, "top"), (P5, None), ("no-existe", "back"), ("", "back"), (P5 + "x", "front"),
                             ("0000:02:00.0#1", "back")):               # el 1 está cableado por dentro
            with self.subTest(clave=clave, lugar=lugar):
                self.assertFalse(self.v.situar_puerto(clave, lugar))
        self.assertEqual(puertos.leer_datos(self.fichero)[P5], {"fisico": True})

    def test_lo_elegido_se_recuerda_tras_reiniciar(self):
        self.v.situar_puerto(P5, "front")
        otro = web.Vigilante(self.carpeta)
        otro.poner_puertos(puertos.leer_puertos(self.s.raiz))
        (p,) = web.datos_puertos(otro.puertos, [])["libres"]
        self.assertEqual((p["clave"], p["ubicacion"]), (P5, "front"))


class PruebasTarjetaDelDispositivo(Base):
    def test_el_dispositivo_sabe_en_que_puerto_esta_enchufado(self):
        self.v.infos["1-3"] = dispositivo("1-3", "Portable SSD")
        self.v.poner_puertos(puertos.leer_puertos(self.s.raiz))
        (d,) = self.v.estado()["dispositivos"]
        p = d["puerto"]
        self.assertEqual((p["tipo"], p["velocidad"], p["libre"], p["usb3"]), ("USB 2.0", "480 Mb/s", False, False))
        self.assertEqual(p["funciona_a"], "USB 2.0 · 480 Mb/s")
        self.assertEqual((p["clave"], p["editable"]), (P3, True))
        self.assertIn("Bus 1, port 3", p["etiqueta"])

    def test_un_dispositivo_fuera_de_los_puertos_de_usuario_no_lleva_bloque(self):
        self.v.infos["1-9"] = dispositivo("1-9")
        self.v.poner_puertos(puertos.leer_puertos(self.s.raiz))
        (d,) = self.v.estado()["dispositivos"]
        self.assertIsNone(d["puerto"])

    def test_el_estado_lleva_los_puertos_para_el_panel(self):
        self.v.poner_puertos(puertos.leer_puertos(self.s.raiz))
        e = self.v.estado()["puertos"]
        self.assertEqual(set(e), {"resumen", "hay", "libres", "hay_ubicables", "sin_usar", "mejoras"})
        self.assertTrue(e["hay"])

    def test_la_tarjeta_de_puertos_no_aparece_si_no_hay_ninguno_usable(self):
        e = self.v.estado()["puertos"]
        self.assertEqual((e["resumen"], e["hay"]), ("0 free of 0", False))


class PruebasServidor(Base):
    """POST /api/puerto, con el servidor HTTP de verdad."""

    def setUp(self):
        super().setUp()
        self.conf = webconf.Configuracion(os.path.join(self.tmp.name, "conf"))
        self.conf.guardar(habilitado=True)
        self.token = self.conf.token()
        self.leer()
        desenchufar(self.s, "usb1", 5)
        self.leer()
        self.app = web.Aplicacion(self.conf, self.v)
        self.http = web._HTTP("127.0.0.1", 0, self.app)
        threading.Thread(target=self.http.serve_forever, daemon=True).start()
        self.addCleanup(self.cerrar)
        self.cookie = self.pedir("POST", "/api/entrar", {"token": self.token})[1].getheader("Set-Cookie").split(";")[0]

    def cerrar(self):
        self.http.shutdown()
        self.http.server_close()

    def pedir(self, metodo, ruta, cuerpo=None, cabeceras=None):
        c = http.client.HTTPConnection("127.0.0.1", self.http.server_address[1], timeout=10)
        h = dict(cabeceras or {})
        if cuerpo is not None:
            h.setdefault("Content-Type", "application/json")
            h.setdefault("X-Confusb", "1")
            cuerpo = json.dumps(cuerpo)
        c.request(metodo, ruta, body=cuerpo, headers=h)
        r = c.getresponse()
        datos = r.read()
        c.close()
        try:
            return r.status, r, json.loads(datos or b"{}")
        except ValueError:
            return r.status, r, datos

    def situar(self, clave, lugar, sesion=True):
        return self.pedir("POST", "/api/puerto", {"clave": clave, "lugar": lugar},
                          {"Cookie": self.cookie} if sesion else None)[0]

    def test_pide_sesion(self):
        self.assertEqual(self.situar(P5, "back", sesion=False), 401)
        self.assertNotIn("lugar", puertos.leer_datos(self.fichero)[P5])

    def test_se_apunta_donde_esta_el_puerto(self):
        self.assertEqual(self.situar(P5, "back"), 200)
        self.assertEqual(puertos.leer_datos(self.fichero)[P5]["lugar"], "back")
        e = self.pedir("GET", "/api/estado", cabeceras={"Cookie": self.cookie})[2]
        self.assertEqual([(p["clave"], p["ubicacion"]) for p in e["puertos"]["libres"]], [(P5, "back")])

    def test_con_el_servidor_en_solo_lectura_no_se_apunta_nada(self):
        self.conf.guardar(acciones=False)
        self.assertEqual(self.situar(P5, "back"), 403)
        self.assertNotIn("lugar", puertos.leer_datos(self.fichero)[P5])

    def test_lo_que_no_es_valido_se_rechaza(self):
        self.assertEqual(self.situar("no-existe", "back"), 404)
        self.assertEqual(self.situar(P5, "top"), 404)
        self.assertEqual(self.pedir("POST", "/api/puerto", {"clave": 5, "lugar": "back"}, {"Cookie": self.cookie})[0], 400)
        self.assertEqual(self.pedir("POST", "/api/puerto", {"clave": P5}, {"Cookie": self.cookie})[0], 400)
        self.assertEqual(self.pedir("POST", "/api/puerto", {"clave": P5, "lugar": "back"},
                                    {"Cookie": self.cookie, "X-Confusb": "0"})[0], 400)
        self.assertNotIn("lugar", puertos.leer_datos(self.fichero)[P5])

    def test_la_pagina_de_los_puertos_se_sirve(self):
        self.assertEqual(self.pedir("GET", "/lienzo.js")[0], 200)


if __name__ == "__main__":
    unittest.main()
