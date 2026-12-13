# SPDX-License-Identifier: GPL-3.0-or-later
"""El dibujo de la actividad de la web (recursos/web/lienzo.js) es el de la ventana de escritorio (grafica.py): los mismos
números y las mismas cuentas. El JavaScript se prueba con Node, si está (sin navegador: dibuja en un contexto 2D falso)."""
import json
import os
import re
import shutil
import subprocess
import unittest
from types import SimpleNamespace

from confusb import actividad

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIENZO = os.path.join(RAIZ, "confusb", "recursos", "web", "lienzo.js")
GRAFICA = os.path.join(RAIZ, "confusb", "grafica.py")
CON_NODE = unittest.skipUnless(shutil.which("node"), "necesita Node.js para ejecutar el JavaScript")


def node(codigo: str):
    """Ejecuta `codigo` (el cuerpo de una función que devuelve un valor) con el módulo cargado en `L` y da su resultado."""
    guion = f"const L = require({json.dumps(LIENZO)}); const r = (() => {{ {codigo} }})(); console.log(JSON.stringify(r));"
    r = subprocess.run(["node", "-e", guion], capture_output=True, text=True, timeout=60)
    if r.returncode:
        raise AssertionError(r.stderr)
    return json.loads(r.stdout)


# Un contexto 2D que lo apunta todo; el texto mide 6 px por letra
CONTEXTO = """
function contexto() {
  const llamadas = [];
  const g = new Proxy({ font: "", fillStyle: "", strokeStyle: "", globalAlpha: 1, lineWidth: 1, textAlign: "", textBaseline: "" }, {
    get(o, k) {
      if (k in o) return o[k];
      if (k === "llamadas") return llamadas;
      if (k === "measureText") return (t) => ({ width: String(t).length * 6 });
      return (...a) => { llamadas.push([k, ...a]); };
    },
    set(o, k, v) { o[k] = v; return true; },
  });
  return g;
}
const colores = () => ({ texto: "#fff", tenue: "#999", borde: "#333", nodo: "#111", entrada: "#48f", salida: "#3b5" });
const tam = (n) => n + " B";
const nuevo = (extra) => new L.Lienzo(Object.assign({ colores, tam, peticiones: (n) => n + " req/s" }, extra));
const disp = (ruta, titulo) => ({ ruta, titulo, emoji: "🖱️" });
const tasa = (entrada, salida, urbs, bytes) => ({ entrada, salida, urbs, bytes });
"""


class PruebasNumeros(unittest.TestCase):
    def test_las_constantes_son_las_del_escritorio(self):
        with open(GRAFICA, encoding="utf-8") as f:
            py = {k: float(v) for k, v in re.findall(r"^([A-Z_]+)\s*=\s*([0-9.]+)", f.read(), re.M)}
        with open(LIENZO, encoding="utf-8") as f:
            codigo = f.read()
        bloque = re.search(r"const ACT = \{(.*?)\n\};", codigo, re.S).group(1)
        js = {k: float(v) for k, v in re.findall(r"^\s*([A-Z_]+):\s*([0-9.]+)", bloque, re.M)}
        comunes = set(js) & set(py)
        self.assertGreaterEqual(len(comunes), 12)
        self.assertEqual({k: js[k] for k in comunes}, {k: py[k] for k in comunes})
        self.assertEqual(sorted(set(js) - set(py)), [])         # no hay números de más que el escritorio no tenga
        self.assertEqual(py["MUESTREO_MS"], js["MUESTREO_MS"])


@CON_NODE
class PruebasCuentas(unittest.TestCase):
    def test_las_particulas_por_segundo_salen_igual(self):
        valores = [0, 0.4, 1, 10, 1000, 123456, 1e6, 1e8, 1e11]
        js = node(f"return {json.dumps(valores)}.map((v) => L.particulasPorSegundo(v));")
        for v, j in zip(valores, js):
            self.assertAlmostEqual(j, actividad.particulas_por_segundo(v), places=9, msg=str(v))

    def test_las_particulas_por_peticion_salen_igual(self):
        valores = [0, 0.05, 1, 10, 100, 5000, 1e6]
        js = node(f"return {json.dumps(valores)}.map((v) => L.particulasPorPeticion(v));")
        for v, j in zip(valores, js):
            self.assertAlmostEqual(j, actividad.particulas_por_peticion(v), places=9, msg=str(v))

    def test_la_curva_del_hilo_sale_igual(self):
        ctrl = [(70, 100), (200, 100), (200, 30), (330, 30)]
        for t in (0, 0.07, 0.5, 0.93, 1):
            js = node(f"return L.bezier(...{json.dumps(ctrl)}, {t});")
            esperado = actividad.bezier(*ctrl, t)
            self.assertAlmostEqual(js[0], esperado[0], places=9)
            self.assertAlmostEqual(js[1], esperado[1], places=9)

    def test_las_medidas_de_cada_fila_salen_igual_que_en_el_escritorio(self):
        try:
            from confusb import grafica
        except (ImportError, ValueError):
            self.skipTest("necesita GTK para comparar con el escritorio")
        filas = [14, 17, 20, 26, 30, 38, 46]
        js = node(f"return {json.dumps(filas)}.map((f) => L.medidasDeFila(f));")
        for f, (radio, texto) in zip(filas, js):
            r, t = grafica.Lienzo.medidas_de_fila(f)
            self.assertAlmostEqual(radio, r, places=9, msg=str(f))
            self.assertAlmostEqual(texto, t, places=9, msg=str(f))
        altos = [(100, 1), (100, 5), (280, 5), (200, 12), (60, 30)]
        js = node(f"return {json.dumps(altos)}.map(([a, n]) => L.altoDeFila(a, n));")
        for (alto, n), j in zip(altos, js):
            self.assertAlmostEqual(j, grafica.Lienzo._fila(SimpleNamespace(filas=[0] * n), alto), places=9)


@CON_NODE
class PruebasComportamiento(unittest.TestCase):
    def test_las_particulas_van_en_la_direccion_del_dato(self):
        r = node(CONTEXTO + """
          const l = nuevo(); l.poner([disp("1-1", "Disco")]);
          l.aplicar({ "1-1": tasa(0, 5e6, 0, true) }, 2);          // solo escribe: del equipo al dispositivo
          l.mover(0.5);
          const f = l.filas[0];
          return [f.salida.length, f.entrada.length, f.mixtas.length, f.salida.every((p) => p > 0 && p <= 1)];
        """)
        self.assertGreater(r[0], 0)
        self.assertEqual(r[1:3], [0, 0])
        self.assertTrue(r[3])
        r = node(CONTEXTO + """
          const l = nuevo(); l.poner([disp("1-1", "Disco")]);
          l.aplicar({ "1-1": tasa(5e6, 0, 0, true) }, 2);          // solo lee: del dispositivo al equipo
          l.mover(0.5);
          return [l.filas[0].salida.length, l.filas[0].entrada.length];
        """)
        self.assertEqual(r[0], 0)
        self.assertGreater(r[1], 0)

    def test_sin_bytes_cada_peticion_va_y_vuelve(self):
        r = node(CONTEXTO + """
          const l = nuevo(); l.poner([disp("1-2", "Ratón")]);
          l.aplicar({ "1-2": tasa(0, 0, 80, false) }, 2);
          for (let i = 0; i < 10; i++) l.mover(0.1);
          return l.filas[0].mixtas.map(([p, s]) => s);
        """)
        self.assertIn(1, r)
        self.assertIn(-1, r)

    def test_las_particulas_se_acaban_al_llegar(self):
        r = node(CONTEXTO + """
          const l = nuevo(); l.poner([disp("1-1", "Disco")]);
          l.aplicar({ "1-1": tasa(1e6, 1e6, 0, true) }, 2);
          l.mover(0.5);
          l.aplicar({ "1-1": tasa(0, 0, 0, true) }, 60);           // se para
          const antes = l.filas[0].salida.length + l.filas[0].entrada.length;
          let movido = true; for (let i = 0; i < 100 && movido; i++) movido = l.mover(0.1);
          return [antes, l.filas[0].salida.length, l.filas[0].entrada.length, movido];
        """)
        self.assertGreater(r[0], 0)
        self.assertEqual(r[1:], [0, 0, False])

    def test_con_movimiento_reducido_no_hay_particulas(self):
        r = node(CONTEXTO + """
          const l = nuevo({ quieto: true }); l.poner([disp("1-1", "Disco")]);
          l.aplicar({ "1-1": tasa(1e6, 1e6, 0, true) }, 2);
          l.mover(1);
          return [l.filas[0].salida.length, l.filas[0].entrada.length];
        """)
        self.assertEqual(r, [0, 0])

    def test_el_suavizado_es_el_del_escritorio_para_el_tiempo_que_pasa(self):
        r = node(CONTEXTO + """
          const l = nuevo(); l.poner([disp("1-1", "Disco")]);
          l.aplicar({ "1-1": tasa(1000, 0, 0, true) }, 0.5);       // el primer dato se toma tal cual
          const primero = l.filas[0].tasa.entrada;
          l.aplicar({ "1-1": tasa(0, 0, 0, true) }, 0.5);          // medio segundo: la mitad (SUAVIZADO = 0.5)
          const segundo = l.filas[0].tasa.entrada;
          l.aplicar({ "1-1": tasa(0, 0, 0, true) }, 2);            // dos segundos: casi todo
          return [primero, segundo, l.filas[0].tasa.entrada];
        """)
        self.assertEqual(r[0], 1000)
        self.assertAlmostEqual(r[1], 500)
        self.assertAlmostEqual(r[2], 500 * 0.5 ** 4)               # dos segundos son cuatro muestreos del escritorio

    def test_los_que_ya_estaban_conservan_sus_particulas(self):
        r = node(CONTEXTO + """
          const l = nuevo(); l.poner([disp("1-1", "Disco")]);
          l.aplicar({ "1-1": tasa(0, 1e6, 0, true) }, 2); l.mover(0.5);
          const antes = l.filas[0].salida.length;
          l.poner([disp("1-0", "Otro"), disp("1-1", "Disco")]);
          return [antes, l.filas[1].salida.length, l.filas[0].salida.length];
        """)
        self.assertGreater(r[0], 0)
        self.assertEqual(r[1], r[0])
        self.assertEqual(r[2], 0)

    def test_el_texto_del_caudal(self):
        r = node(CONTEXTO + """
          const l = nuevo();
          return [l.textoTasa(tasa(2000, 3000, 0, true)), l.textoTasa(tasa(0, 0, 12, false)), l.textoTasa(tasa(0, 0, 0, false)),
                  l.textoTasa(tasa(0, 0, 7, true))];
        """)
        self.assertEqual(r, ["→ 3000 B/s    ← 2000 B/s", "12 req/s", "—", "7 req/s"])

    def test_el_alto_pedido(self):
        r = node(CONTEXTO + """
          const l = nuevo(); const n = (k) => { l.poner(Array.from({ length: k }, (_, i) => disp("1-" + i, "d" + i))); return l.alto(280); };
          return [n(0), n(1), n(5), n(8), n(40)];
        """)
        # sin dispositivos pide lo de una fila, como el escritorio; con 5 caben a su altura normal; con 8 se comprimen
        # hasta el máximo; con 40 no caben ni a la altura mínima y el dibujo se desplaza
        self.assertEqual(r, [12 + 46, 12 + 46, 12 + 5 * 46, 280, 12 + 40 * 14])

    def test_dibuja_el_equipo_cada_dispositivo_y_un_hilo_por_dispositivo(self):
        r = node(CONTEXTO + """
          const l = nuevo(); l.poner([disp("1-1", "Disco"), disp("1-2", "Ratón")]);
          l.aplicar({ "1-1": tasa(0, 5e6, 0, true), "1-2": tasa(0, 0, 30, false) }, 2); l.mover(0.5);
          const g = contexto(); l.pintar(g, 700, 120, "Computer");
          const textos = g.llamadas.filter((c) => c[0] === "fillText").map((c) => c[1]);
          return [textos, g.llamadas.filter((c) => c[0] === "bezierCurveTo").length, l.sucio];
        """)
        textos, hilos, sucio = r
        self.assertIn("Computer", textos)
        self.assertIn("Disco", textos)
        self.assertIn("Ratón", textos)
        self.assertTrue(any("5000000 B/s" in t for t in textos))
        self.assertTrue(any("req/s" in t for t in textos))
        self.assertEqual(hilos, 2)
        self.assertFalse(sucio)

    def test_no_dibuja_nada_sin_dispositivos_ni_en_un_ancho_minusculo(self):
        r = node(CONTEXTO + """
          const l = nuevo(); const g = contexto(); l.pintar(g, 700, 120, "Computer");
          l.poner([disp("1-1", "Disco")]); l.pintar(g, 150, 120, "Computer");
          return g.llamadas.filter((c) => c[0] !== "clearRect").length;
        """)
        self.assertEqual(r, 0)

    def test_un_nombre_largo_se_recorta_con_puntos_suspensivos(self):
        r = node(CONTEXTO + """
          const l = nuevo(); l.poner([disp("1-1", "Un nombre larguísimo de dispositivo que no cabe ni de broma en el hueco")]);
          const g = contexto(); l.pintar(g, 400, 120, "Computer");
          return g.llamadas.filter((c) => c[0] === "fillText").map((c) => c[1]);
        """)
        self.assertTrue(any(t.endswith("…") and t.startswith("Un nombre") for t in r), r)

    def test_con_muchos_dispositivos_las_filas_se_comprimen_y_siguen_dibujandose_todos(self):
        r = node(CONTEXTO + """
          const l = nuevo(); l.poner(Array.from({ length: 30 }, (_, i) => disp("1-" + i, "Dispositivo " + i)));
          const g = contexto(); l.pintar(g, 700, l.alto(280), "Computer");
          return [g.llamadas.filter((c) => c[0] === "bezierCurveTo").length,
                  g.llamadas.filter((c) => c[0] === "fillText" && String(c[1]).startsWith("Dispositivo")).length];
        """)
        self.assertEqual(r, [30, 30])


if __name__ == "__main__":
    unittest.main()
