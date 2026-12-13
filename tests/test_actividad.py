# SPDX-License-Identifier: GPL-3.0-or-later
"""La actividad de los dispositivos (la tarjeta de la ventana principal): de dónde salen los caudales, cómo se
convierten en bytes por segundo, cuántas partículas se dibujan y hacia dónde van. Con un sysfs falso."""
import json
import os
import tempfile
import unittest
from unittest import mock

from gi.repository import GLib

from confusb import actividad, ajustes, grafica, i18n, preferencias
from confusb.actividad import Lectura, Seguimiento, Tasa
from confusb.usbinfo import DeviceInfo


def falso_sysfs(ficheros: dict[str, str]):
    return lambda ruta: ficheros.get(ruta)


class PruebasFuentes(unittest.TestCase):
    def test_disco_son_sectores_de_512_bytes_leidos_y_escritos(self):
        # campos de /sys/class/block/X/stat: lecturas, fusiones, SECTORES LEÍDOS, ms, escrituras, fusiones, SECTORES ESCRITOS…
        stat = "  100  5  2048  30  40  2  4096  12  0  50  42"
        with mock.patch.object(actividad, "read", falso_sysfs({"/sys/class/block/sdb/stat": stat})):
            self.assertEqual(actividad.disco("sdb"), (2048 * 512, 4096 * 512))

    def test_disco_que_ya_no_esta(self):
        with mock.patch.object(actividad, "read", falso_sysfs({})):
            self.assertIsNone(actividad.disco("sdb"))

    def test_red_recibidos_y_enviados(self):
        base = "/sys/class/net/enx1/statistics/"
        with mock.patch.object(actividad, "read", falso_sysfs({base + "rx_bytes": "1500", base + "tx_bytes": "700"})):
            self.assertEqual(actividad.red("enx1"), (1500, 700))
        with mock.patch.object(actividad, "read", falso_sysfs({base + "rx_bytes": "1500"})):
            self.assertIsNone(actividad.red("enx1"))

    def test_audio_en_marcha_es_frecuencia_por_canales_por_bytes(self):
        params = "access: RW_INTERLEAVED\nformat: S16_LE\nchannels: 2\nrate: 48000 (48000/1)\n"
        self.assertEqual(actividad.caudal_audio("state: RUNNING\nowner_pid   : 99", params), 48000 * 2 * 2)
        params24 = "format: S24_3LE\nchannels: 1\nrate: 44100 (44100/1)\n"
        self.assertEqual(actividad.caudal_audio("state: RUNNING", params24), 44100 * 3)

    def test_audio_parado_o_cerrado_no_mueve_nada(self):
        params = "format: S16_LE\nchannels: 2\nrate: 48000 (48000/1)\n"
        self.assertEqual(actividad.caudal_audio("state: PREPARED", params), 0.0)
        self.assertEqual(actividad.caudal_audio("closed", "closed"), 0.0)
        self.assertEqual(actividad.caudal_audio("state: RUNNING", "closed"), 0.0)


def info(ruta="/sys/devices/usb1/1-1") -> DeviceInfo:
    return DeviceInfo(ruta)


class PruebasSeguimiento(unittest.TestCase):
    def seguimiento(self, lecturas: list[Lectura], instantes: list[float]):
        lecturas, instantes = iter(lecturas), iter(instantes)
        return Seguimiento(leer=lambda _i: next(lecturas), reloj=lambda: next(instantes))

    def test_la_primera_lectura_no_da_caudal(self):
        s = self.seguimiento([Lectura(entrada=100, salida=50, urbs=10)], [0.0])
        t = s.actualizar([info()])["/sys/devices/usb1/1-1"]
        self.assertEqual((t.entrada, t.salida, t.urbs, t.activa), (0.0, 0.0, 0.0, False))

    def test_caudal_es_la_diferencia_entre_el_tiempo(self):
        s = self.seguimiento([Lectura(entrada=1000, salida=0, urbs=10), Lectura(entrada=3000, salida=500, urbs=30)],
                             [10.0, 12.0])
        s.actualizar([info()])
        t = s.actualizar([info()])["/sys/devices/usb1/1-1"]
        self.assertEqual((t.entrada, t.salida, t.urbs), (1000.0, 250.0, 10.0))     # en 2 s
        self.assertTrue(t.con_bytes and t.activa)

    def test_la_direccion_es_la_del_equipo(self):
        """«salida» es lo que el equipo envía al dispositivo; «entrada», lo que el dispositivo envía al equipo."""
        s = self.seguimiento([Lectura(entrada=0, salida=0), Lectura(entrada=0, salida=4096)], [0.0, 1.0])
        s.actualizar([info()])
        t = s.actualizar([info()])["/sys/devices/usb1/1-1"]
        self.assertEqual((t.entrada, t.salida), (0.0, 4096.0))

    def test_solo_peticiones_no_inventa_bytes(self):
        s = self.seguimiento([Lectura(urbs=0), Lectura(urbs=8)], [0.0, 2.0])
        s.actualizar([info()])
        t = s.actualizar([info()])["/sys/devices/usb1/1-1"]
        self.assertFalse(t.con_bytes)
        self.assertEqual((t.entrada, t.salida, t.urbs), (0.0, 0.0, 4.0))

    def test_un_contador_que_vuelve_a_cero_no_da_caudal_negativo(self):
        s = self.seguimiento([Lectura(entrada=9000, salida=9000, urbs=500), Lectura(entrada=10, salida=10, urbs=2)],
                             [0.0, 1.0])
        s.actualizar([info()])
        t = s.actualizar([info()])["/sys/devices/usb1/1-1"]
        self.assertEqual((t.entrada, t.salida, t.urbs), (0.0, 0.0, 0.0))

    def test_el_audio_en_marcha_se_suma_como_caudal_nominal(self):
        s = self.seguimiento([Lectura(nominal_salida=192000.0, nominal_entrada=96000.0)], [0.0])
        t = s.actualizar([info()])["/sys/devices/usb1/1-1"]
        self.assertEqual((t.salida, t.entrada, t.con_bytes), (192000.0, 96000.0, True))

    def test_se_olvidan_los_dispositivos_desconectados(self):
        urbs = {"/a": 0, "/b": 1000}
        instantes = iter([0.0, 1.0, 2.0])
        s = Seguimiento(leer=lambda i: Lectura(urbs=urbs[i.syspath]), reloj=lambda: next(instantes))
        s.actualizar([info("/a"), info("/b")])
        s.actualizar([info("/a")])
        self.assertEqual(set(s._previo), {"/a"})
        # «b» vuelve con un contador muy distinto: empieza de cero y no da un salto falso
        urbs["/b"] = 5
        t = s.actualizar([info("/a"), info("/b")])
        self.assertEqual(t["/b"].urbs, 0.0)


class PruebasDibujo(unittest.TestCase):
    def test_particulas_por_segundo_crece_con_el_caudal_y_tiene_tope(self):
        self.assertEqual(actividad.particulas_por_segundo(0), 0.0)
        self.assertEqual(actividad.particulas_por_segundo(0.5), 0.0)
        valores = [actividad.particulas_por_segundo(b) for b in (1, 1e3, 1e5, 1e7, 1e9, 1e12)]
        self.assertEqual(valores, sorted(valores))
        self.assertGreaterEqual(valores[0], 1.0)          # cualquier caudal se ve
        self.assertLess(valores[1], valores[3])           # mil bytes/s se distingue de diez megas
        self.assertEqual(valores[-1], 12.0)               # y hay un tope

    def test_particulas_por_peticion(self):
        self.assertEqual(actividad.particulas_por_peticion(0), 0.0)
        self.assertGreater(actividad.particulas_por_peticion(1), 0.0)
        self.assertLessEqual(actividad.particulas_por_peticion(1e6), 10.0)

    def test_bezier_empieza_y_acaba_en_los_extremos(self):
        p = [(0.0, 0.0), (10.0, 0.0), (10.0, 20.0), (20.0, 20.0)]
        self.assertEqual(actividad.bezier(*p, 0.0), (0.0, 0.0))
        self.assertEqual(actividad.bezier(*p, 1.0), (20.0, 20.0))
        x, y = actividad.bezier(*p, 0.5)
        self.assertEqual((x, y), (10.0, 10.0))            # curva simétrica: el punto medio es el centro


class PruebasParticulas(unittest.TestCase):
    """Hacia dónde viajan las partículas de un hilo (0 = el equipo, 1 = el dispositivo)."""

    def avanzar(self, fila: grafica.Fila, segundos: float, paso=0.05):
        for _ in range(round(segundos / paso)):
            grafica.Lienzo._mover(fila, paso)

    def test_lo_que_se_envia_al_dispositivo_sale_del_equipo_y_va_hacia_el(self):
        f = grafica.Fila("/a", "x", "🔌", Tasa(salida=1e6, con_bytes=True))
        self.avanzar(f, 1.0)
        self.assertTrue(f.salida)
        self.assertFalse(f.entrada)
        self.assertEqual(f.salida, sorted(f.salida, reverse=True))        # las más antiguas, más lejos
        self.assertTrue(all(0.0 <= p <= 1.0 for p in f.salida))

    def test_lo_que_el_dispositivo_envia_viaja_hacia_el_equipo(self):
        f = grafica.Fila("/a", "x", "🔌", Tasa(entrada=1e6, con_bytes=True))
        self.avanzar(f, 1.0)
        self.assertTrue(f.entrada)
        self.assertFalse(f.salida)
        self.assertLess(min(f.entrada), 1.0)                              # han salido de 1.0 (el dispositivo) hacia 0.0

    def test_sin_bytes_las_partículas_van_en_los_dos_sentidos(self):
        f = grafica.Fila("/a", "x", "🔌", Tasa(urbs=40.0))
        self.avanzar(f, 1.0)
        self.assertEqual({s for _p, s in f.mixtas}, {1, -1})

    def test_todas_las_partículas_son_azules_o_verdes(self):
        """Con bytes y sin ellos (ratones, teclados…): las que van al dispositivo, azules; las que vuelven, verdes."""
        con_bytes = grafica.Fila("/a", "x", "🔌", Tasa(salida=1e6, entrada=1e6, con_bytes=True))
        solo_actividad = grafica.Fila("/b", "x", "🔌", Tasa(urbs=40.0))
        for f in (con_bytes, solo_actividad):
            self.avanzar(f, 1.0)
            colores = {nombre for posiciones, nombre in grafica.grupos(f) if posiciones}
            self.assertEqual(colores, {"azul", "verde"}, f.syspath)
        # y el total de partículas dibujadas es el de las que hay
        self.assertEqual(sum(len(p) for p, _n in grafica.grupos(solo_actividad)), len(solo_actividad.mixtas))
        self.assertEqual(sum(len(p) for p, _n in grafica.grupos(con_bytes)), len(con_bytes.salida) + len(con_bytes.entrada))

    def test_sin_actividad_no_hay_partículas_y_se_vacian(self):
        f = grafica.Fila("/a", "x", "🔌", Tasa(salida=1e6, entrada=1e6, con_bytes=True))
        self.avanzar(f, 1.0)
        f.tasa = Tasa()
        self.avanzar(f, 5.0)
        self.assertEqual((f.salida, f.entrada, f.mixtas), ([], [], []))

    def test_hay_un_tope_de_partículas_por_hilo(self):
        f = grafica.Fila("/a", "x", "🔌", Tasa(salida=1e12, con_bytes=True))
        for _ in range(100):
            grafica.Lienzo._mover(f, 0.01)
        self.assertLessEqual(len(f.salida), grafica.MAX_PARTICULAS)

    def test_texto_del_caudal(self):
        i18n.activar("en")
        self.assertEqual(grafica.texto_tasa(Tasa()), "—")
        self.assertEqual(grafica.texto_tasa(Tasa(entrada=0.0, salida=0.0, con_bytes=True)), "—")
        self.assertEqual(grafica.texto_tasa(Tasa(urbs=12.4)), "12 requests/s")
        texto = grafica.texto_tasa(Tasa(entrada=2_000_000, salida=1500, con_bytes=True))
        self.assertIn("→", texto)
        self.assertIn("MB/s", texto)


@unittest.skipUnless(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"), "necesita una pantalla")
class PruebasTarjeta(unittest.TestCase):
    """La tarjeta con widgets de verdad: qué dibuja y cómo reparte lo que mide."""

    def setUp(self):
        i18n.activar("en")
        from gi.repository import Gtk
        Gtk.init()
        self.tarjeta = grafica.TarjetaActividad(lambda _i: "🔌")

    def dispositivo(self, ruta: str, vid: str = "093a") -> DeviceInfo:
        i = DeviceInfo(ruta)
        i.vid = vid
        return i

    def test_la_leyenda_usa_los_colores_del_dibujo(self):
        self.tarjeta.poner([self.dispositivo("/a")])
        marcado = self.tarjeta.leyenda.get_label()
        self.assertIn(grafica.azul(), marcado)
        self.assertIn(grafica.verde(), marcado)
        self.assertNotEqual(grafica.azul(), grafica.verde())

    def test_no_dibuja_los_concentradores_raiz(self):
        self.tarjeta.poner([self.dispositivo("/a"), self.dispositivo("/hub", vid="1d6b")])
        self.assertEqual([f.syspath for f in self.tarjeta.lienzo.filas], ["/a"])
        self.assertTrue(self.tarjeta.hay)

    def test_sin_dispositivos_no_hay_nada_que_mostrar(self):
        self.tarjeta.poner([])
        self.assertFalse(self.tarjeta.hay)

    def test_un_dispositivo_que_sigue_conectado_conserva_sus_particulas(self):
        self.tarjeta.poner([self.dispositivo("/a")])
        fila = self.tarjeta.lienzo.filas[0]
        fila.salida.append(0.4)
        self.tarjeta.poner([self.dispositivo("/a"), self.dispositivo("/b")])
        self.assertIs(self.tarjeta.lienzo.filas[0], fila)
        self.assertEqual(fila.salida, [0.4])

    def test_los_caudales_se_suavizan_y_el_ruido_se_apaga(self):
        self.tarjeta.poner([self.dispositivo("/a")])
        lienzo = self.tarjeta.lienzo
        lienzo.aplicar({"/a": Tasa(entrada=1000.0, con_bytes=True)})
        primera = lienzo.filas[0].tasa.entrada
        self.assertTrue(0 < primera < 1000.0)
        for _ in range(30):
            lienzo.aplicar({"/a": Tasa(con_bytes=True)})
        self.assertEqual(lienzo.filas[0].tasa.entrada, 0.0)               # ya no queda rastro


@unittest.skipUnless(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"), "necesita una pantalla")
class PruebasPanel(unittest.TestCase):
    """La tarjeta de actividad con su lengüeta: se recoge, se despliega y se acuerda de cómo se dejó."""

    def setUp(self):
        i18n.activar("en")
        from gi.repository import Gtk
        Gtk.init()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        parche = mock.patch.object(GLib, "get_user_config_dir", return_value=self.tmp.name)
        parche.start()
        self.addCleanup(parche.stop)
        # los ajustes de la ventana (AJUSTES) apuntan a la carpeta temporal y no regeneran el CSS de la pantalla
        ruta, valores = ajustes.AJUSTES.ruta, ajustes.AJUSTES.valores
        ajustes.AJUSTES.ruta = os.path.join(self.tmp.name, "confusb", "ajustes.json")
        ajustes.AJUSTES.valores = dict(preferencias.DEFECTOS)
        self.addCleanup(lambda: (setattr(ajustes.AJUSTES, "ruta", ruta), setattr(ajustes.AJUSTES, "valores", valores)))
        parche = mock.patch.object(ajustes.AJUSTES, "_regenerar")
        parche.start()
        self.addCleanup(parche.stop)

    def panel(self, con_actividad=True, con_puertos=True):
        from gi.repository import Gtk

        from confusb.panelinferior import PanelInferior
        panel = PanelInferior(lambda _i: "🔌")
        if con_actividad:
            d = DeviceInfo("/a")
            d.vid = "093a"
            panel.poner([d])
        if con_puertos:
            panel.poner_puertos(Gtk.Label(label="puertos"))
        return panel

    def elegida(self, panel):
        return panel.pila.get_visible_child_name() if panel.revelador.get_reveal_child() else None

    def test_las_lenguetas_son_contiguas_y_cada_una_lleva_su_titulo(self):
        panel = self.panel()
        self.assertEqual(panel.lenguetas.get_spacing(), 0)
        etiquetas = []
        b = panel.lenguetas.get_first_child()
        while b is not None:
            etiquetas.append(b.get_label())
            b = b.get_next_sibling()
        self.assertEqual(len(etiquetas), 2)
        self.assertEqual(etiquetas, ["Device activity", "Free USB ports"])

    def test_las_lenguetas_estan_debajo_de_la_tarjeta_y_no_cambian_al_abrir_o_recoger(self):
        from gi.repository import Gtk
        panel = self.panel()
        encima = panel.get_first_child()
        self.assertIsInstance(encima, Gtk.Overlay)
        self.assertIs(encima.get_child(), panel.revelador)              # la tarjeta arriba…
        self.assertIs(encima.get_last_child(), panel.lenguetas)         # …y las lengüetas encima de su borde de abajo
        self.assertEqual(panel.lenguetas.get_valign(), Gtk.Align.END)
        antes = [b.get_label() for b in panel.botones.values()]
        panel.botones["actividad"].emit("clicked")                      # recoge
        panel.botones["puertos"].emit("clicked")                        # abre otra
        self.assertEqual([b.get_label() for b in panel.botones.values()], antes)    # el texto no cambia
        self.assertIs(encima.get_last_child(), panel.lenguetas)

    def test_las_tarjetas_llevan_dentro_el_sitio_de_su_sombra(self):
        """El revelador y el desplazamiento recortan lo que se sale de ellos: si el margen de la tarjeta estuviera
        fuera (como estaba), su sombra se cortaba y las de abajo no tenían sombra como las de arriba."""
        from gi.repository import Gtk

        from confusb.panelinferior import MARGEN, SOMBRA
        panel = self.panel()
        for tarjeta in (panel.actividad, panel.caja_puertos):
            self.assertEqual((tarjeta.get_margin_start(), tarjeta.get_margin_end()), (MARGEN, MARGEN))
            self.assertGreaterEqual(tarjeta.get_margin_top(), SOMBRA)
        desplazable = panel.caja_puertos.get_ancestor(Gtk.ScrolledWindow)
        self.assertEqual((desplazable.get_margin_start(), desplazable.get_margin_end()), (0, 0))
        # debajo de la tarjeta hay un hueco tan alto como las lengüetas (comparten tamaño): ahí cae la sombra
        self.assertIn(panel.espacio, panel.igualar.get_widgets())
        self.assertIn(panel.lenguetas, panel.igualar.get_widgets())

    def reparto(self, panel):
        from gi.repository import Gtk

        from confusb.panelinferior import reparto
        arriba = Gtk.ScrolledWindow(child=Gtk.Label(label="tarjeta\n" * 200), vexpand=True)
        return arriba, reparto(arriba, panel)

    def alturas(self, arriba, caja, panel, alto, ancho=1000):
        from gi.repository import Gtk
        caja.measure(Gtk.Orientation.VERTICAL, ancho)
        caja.allocate(ancho, alto, -1, None)
        return arriba.get_height(), panel.get_height()

    def test_el_panel_no_quita_mas_del_40_por_ciento_de_la_altura_a_las_tarjetas(self):
        """Con la altura justa, el panel (que mide menos que las tarjetas) se quedaba con toda la suya y las tarjetas
        solo veían una franja, cortadas por él: ahora es el panel el que se recoge (y se desplaza por dentro)."""
        panel = self.panel()
        arriba, caja = self.reparto(panel)
        for alto in (400, 480, 700):          # por debajo, ni el mínimo del panel cabe en el 40 %
            sobre, bajo = self.alturas(arriba, caja, panel, alto)
            self.assertLessEqual(bajo, int(alto * 0.4), alto)
            self.assertEqual(sobre + bajo, alto)                      # nada se monta ni queda hueco
        sobre, bajo = self.alturas(arriba, caja, panel, 480)
        self.assertGreaterEqual(sobre, 480 - int(480 * 0.4))

    def test_con_altura_de_sobra_el_panel_se_queda_con_lo_que_necesita_y_no_mas(self):
        from gi.repository import Gtk
        panel = self.panel()
        arriba, caja = self.reparto(panel)
        natural = panel.measure(Gtk.Orientation.VERTICAL, 1000)[1]
        sobre, bajo = self.alturas(arriba, caja, panel, natural * 4)
        self.assertEqual(bajo, natural)
        self.assertEqual(sobre, natural * 4 - natural)

    def test_sin_panel_las_tarjetas_ocupan_todo(self):
        panel = self.panel(con_actividad=False, con_puertos=False)
        self.assertFalse(panel.get_visible())
        arriba, caja = self.reparto(panel)
        self.assertEqual(self.alturas(arriba, caja, panel, 500), (500, panel.get_height()))

    def test_las_dos_tarjetas_miden_lo_mismo_y_la_de_puertos_marca_la_altura(self):
        """Las tarjetas que se despliegan son todas del mismo tamaño: el de la de puertos, y el dibujo de actividad
        se adapta (con puertos pide poco por sí solo; sin ellos, su alto de siempre)."""
        from gi.repository import Gtk

        from confusb.grafica import ALTO_MAX
        from confusb.panelinferior import ALTO_DIBUJO_CON_PUERTOS
        panel = self.panel(con_puertos=False)
        self.assertEqual(panel.actividad.desplazable.get_max_content_height(), ALTO_MAX)
        alta = Gtk.Box()
        alta.set_size_request(-1, 300)
        panel.poner_puertos(alta)
        self.assertEqual(panel.actividad.desplazable.get_max_content_height(), ALTO_DIBUJO_CON_PUERTOS)
        self.assertTrue(panel.pila.get_vhomogeneous())
        pagina_puertos = alta.get_ancestor(Gtk.ScrolledWindow)
        self.assertEqual(panel.pila.measure(Gtk.Orientation.VERTICAL, 1000)[1],
                         pagina_puertos.measure(Gtk.Orientation.VERTICAL, 1000)[1])
        # y con exactamente los mismos márgenes: la tarjeta de actividad ocupa lo mismo que la de puertos
        self.assertEqual(panel.actividad.get_margin_bottom(), panel.caja_puertos.get_margin_bottom())
        self.assertEqual(panel.actividad.get_margin_top(), panel.caja_puertos.get_margin_top())

    def test_el_dibujo_de_actividad_comprime_las_filas_hasta_un_minimo(self):
        from gi.repository import Gtk

        from confusb import grafica
        lienzo = grafica.Lienzo()
        lienzo.filas = [grafica.Fila(str(i), "n", "e") for i in range(7)]
        minimo, natural, _a, _b = lienzo.measure(Gtk.Orientation.VERTICAL, 800)
        self.assertEqual(minimo, 2 * grafica.RELLENO + 7 * grafica.FILA_MIN)
        self.assertEqual(natural, 2 * grafica.RELLENO + 7 * grafica.FILA)
        self.assertEqual(lienzo._fila(natural), grafica.FILA)                 # con sitio, la fila cómoda
        self.assertEqual(lienzo._fila(100000), grafica.FILA)                  # y no más
        self.assertEqual(lienzo._fila(2 * grafica.RELLENO + 7 * 34), 34)      # con menos, la que cabe
        self.assertEqual(lienzo._fila(0), grafica.FILA_MIN)                   # hasta un mínimo: luego se desplaza

    def test_con_muchos_dispositivos_las_filas_los_iconos_y_el_texto_se_encogen_en_vez_de_cortarse(self):
        """La tarjeta mide lo mismo con 3 que con 14 dispositivos (es la altura de la de puertos): lo que cambia es el
        tamaño de las filas, de los iconos y del texto, que se achican para que quepan todos, sin cortar el de arriba."""
        from gi.repository import Gtk

        from confusb import grafica
        alto = 216                                       # lo que le queda al dibujo en una ventana normal
        lienzo = grafica.Lienzo()
        anterior = None
        for n in (3, 6, 8, 10, 12, 14):
            lienzo.filas = [grafica.Fila(str(i), "n", "e") for i in range(n)]
            minimo = lienzo.measure(Gtk.Orientation.VERTICAL, 800)[0]
            self.assertLessEqual(minimo, alto, n)        # nunca obliga a la tarjeta a crecer ni a desplazarse
            fila = lienzo._fila(alto)
            self.assertLessEqual(n * fila + 2 * grafica.RELLENO, alto + 1e-6, n)       # caben todos
            radio, texto = lienzo.medidas_de_fila(fila)
            self.assertLessEqual(2 * radio, fila, n)     # el icono cabe en su fila
            self.assertGreaterEqual(texto, grafica.ESCALA_TEXTO_MIN)
            if anterior is not None:                     # y cuantos más dispositivos, más pequeños
                self.assertLessEqual(radio, anterior[0])
                self.assertLessEqual(texto, anterior[1])
            anterior = (radio, texto)
        # con sitio de sobra no se toca el tamaño de siempre
        self.assertEqual(lienzo.medidas_de_fila(grafica.FILA), (grafica.RADIO_NODO, 1.0))
        self.assertEqual(lienzo.medidas_de_fila(34)[1], 1.0)

    def test_por_defecto_se_ve_la_actividad_y_las_dos_lenguetas(self):
        panel = self.panel()
        self.assertTrue(panel.get_visible())
        self.assertEqual(self.elegida(panel), "actividad")
        self.assertTrue(panel.botones["puertos"].get_visible())
        self.assertTrue(panel.botones["actividad"].has_css_class("activa"))
        self.assertFalse(panel.botones["puertos"].has_css_class("activa"))

    def test_pulsar_otra_lengueta_cambia_de_tarjeta_y_pulsar_la_abierta_recoge_el_panel(self):
        panel = self.panel()
        panel.botones["puertos"].emit("clicked")
        self.assertEqual(self.elegida(panel), "puertos")              # una sola tarjeta abierta a la vez
        self.assertEqual(preferencias.Preferencias().panel_abajo, "puertos")
        panel.botones["puertos"].emit("clicked")
        self.assertIsNone(self.elegida(panel))
        self.assertEqual(preferencias.Preferencias().panel_abajo, "ninguno")
        self.assertTrue(panel.botones["actividad"].get_visible())     # las lengüetas siguen ahí
        panel.botones["actividad"].emit("clicked")
        self.assertEqual(self.elegida(panel), "actividad")

    def test_arranca_como_se_dejo(self):
        ajustes.AJUSTES.cambiar(panel_abajo="puertos")
        self.assertEqual(self.elegida(self.panel()), "puertos")
        ajustes.AJUSTES.cambiar(panel_abajo="ninguno")
        self.assertIsNone(self.elegida(self.panel()))

    def test_sin_puertos_no_hay_lengueta_de_puertos_pero_no_se_pierde_lo_elegido(self):
        ajustes.AJUSTES.cambiar(panel_abajo="puertos")
        from gi.repository import Gtk
        panel = self.panel(con_puertos=False)
        self.assertFalse(panel.botones["puertos"].get_visible())
        self.assertIsNone(self.elegida(panel))                       # lo elegido no se puede mostrar ahora…
        self.assertEqual(preferencias.Preferencias().panel_abajo, "puertos")   # …pero se recuerda
        panel.poner_puertos(Gtk.Label(label="x"))
        self.assertEqual(self.elegida(panel), "puertos")

    def test_los_ajustes_ocultan_las_lenguetas(self):
        panel = self.panel()
        ajustes.AJUSTES.cambiar(puertos=False)
        panel.refrescar()
        self.assertFalse(panel.botones["puertos"].get_visible())
        ajustes.AJUSTES.cambiar(actividad=False)
        panel.refrescar()
        self.assertFalse(panel.get_visible())                         # sin ninguna lengüeta no queda panel
        self.assertFalse(panel.hay)

    def test_sin_dispositivos_no_hay_actividad_que_enseñar(self):
        panel = self.panel(con_actividad=False, con_puertos=False)
        self.assertFalse(panel.get_visible())


class BaseAjustes(unittest.TestCase):
    def setUp(self):
        i18n.activar("en")
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        parche = mock.patch.object(GLib, "get_user_config_dir", return_value=self.tmp.name)
        parche.start()
        self.addCleanup(parche.stop)

    def escribir(self, datos: dict):
        os.makedirs(os.path.join(self.tmp.name, "confusb"), exist_ok=True)
        with open(os.path.join(self.tmp.name, "confusb", "ajustes.json"), "w") as f:
            json.dump(datos, f)


class PruebasAjusteActividad(BaseAjustes):
    def test_por_defecto_se_muestra(self):
        self.assertTrue(preferencias.Preferencias().actividad)

    def test_se_puede_ocultar_y_se_recuerda(self):
        preferencias.Preferencias().cambiar(actividad=False)
        self.assertFalse(preferencias.Preferencias().actividad)

    def test_un_valor_que_no_es_booleano_se_ignora(self):
        self.escribir({"actividad": "no", "esquema": 2})
        self.assertTrue(preferencias.Preferencias().actividad)

    def test_restablecer_la_vuelve_a_mostrar(self):
        p = preferencias.Preferencias()
        p.cambiar(actividad=False)
        p.restablecer()
        self.assertTrue(p.actividad)


class PruebasAjustePanelAbajo(BaseAjustes):
    def test_por_defecto_se_ve_la_actividad_y_se_recuerda_lo_que_se_elige(self):
        self.assertEqual(preferencias.Preferencias().panel_abajo, "actividad")
        for clave in ("puertos", "ninguno", "actividad"):
            preferencias.Preferencias().cambiar(panel_abajo=clave)
            self.assertEqual(preferencias.Preferencias().panel_abajo, clave)

    def test_un_valor_que_no_vale_se_ignora(self):
        self.escribir({"panel_abajo": "otra", "esquema": 2})
        self.assertEqual(preferencias.Preferencias().panel_abajo, "actividad")

    def test_el_ajuste_de_la_0_2_6_se_conserva(self):
        self.escribir({"actividad_plegada": True, "esquema": 2})         # la actividad recogida pasa a «ninguno»
        self.assertEqual(preferencias.Preferencias().panel_abajo, "ninguno")
        self.escribir({"actividad_plegada": False, "esquema": 2})
        self.assertEqual(preferencias.Preferencias().panel_abajo, "actividad")
        self.escribir({"actividad_plegada": True, "panel_abajo": "puertos", "esquema": 2})   # el nuevo manda
        self.assertEqual(preferencias.Preferencias().panel_abajo, "puertos")

    def test_restablecer_vuelve_a_la_actividad(self):
        p = preferencias.Preferencias()
        p.cambiar(panel_abajo="puertos")
        p.restablecer()
        self.assertEqual(p.panel_abajo, "actividad")


class PruebasAjusteCamaraAuto(BaseAjustes):
    """«camara_auto»: la comprobación automática de cámaras es opcional y está desactivada por defecto."""

    def test_por_defecto_no_se_toca_la_camara(self):
        self.assertFalse(preferencias.Preferencias().camara_auto)

    def test_se_activa_y_se_recuerda_y_otro_proceso_lo_ve_al_recargar(self):
        servicio = preferencias.Preferencias()
        preferencias.Preferencias().cambiar(camara_auto=True)      # la ventana (otro proceso) lo activa
        self.assertFalse(servicio.camara_auto)
        servicio.recargar()
        self.assertTrue(servicio.camara_auto)

    def test_un_valor_que_no_es_booleano_se_ignora(self):
        self.escribir({"camara_auto": "si", "esquema": 2})
        self.assertFalse(preferencias.Preferencias().camara_auto)

    def test_restablecer_la_desactiva(self):
        p = preferencias.Preferencias()
        p.cambiar(camara_auto=True)
        p.restablecer()
        self.assertFalse(p.camara_auto)


if __name__ == "__main__":
    unittest.main()
