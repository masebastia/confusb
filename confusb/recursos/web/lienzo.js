/* confusb: el dibujo de «Actividad de los dispositivos». Es el de la ventana de escritorio (confusb/grafica.py) con los
 * mismos números: a la izquierda el equipo, a la derecha cada dispositivo y, entre ellos, un hilo por el que viajan
 * partículas en la dirección real del dato (del equipo al dispositivo, azul; del dispositivo al equipo, verde). Más
 * partículas cuanto más caudal, en escala logarítmica para que se vea tanto 1 kB/s como 100 MB/s. Sin bytes medidos
 * (ratones, teclados…) solo se sabe que hay peticiones: cada una va al dispositivo y su respuesta vuelve.
 *
 * No toca la página: dibuja en el contexto 2D que le den, así que se puede probar sin navegador (tests/test_web.py). */
"use strict";

// Los números del escritorio (grafica.py): un test comprueba que siguen siendo los mismos.
const ACT = {
  FILA: 46,                 // alto de la fila de cada dispositivo cuando hay sitio de sobra
  FILA_COMPACTA: 38,        // por debajo de este alto, el nombre y el caudal van en una sola línea
  FILA_TEXTO: 26,           // con filas más bajas que esto, el texto y las partículas se encogen con ellas
  FILA_MIN: 14,             // lo más que se comprime la fila antes de desplazar el dibujo
  ESCALA_TEXTO_MIN: 0.6,    // lo más que se encoge el texto (más pequeño no se lee)
  RELLENO: 6,
  RADIO_NODO: 15,
  RADIO_EQUIPO: 22,
  VELOCIDAD: 0.30,          // fracción del hilo que recorre una partícula por segundo
  MAX_PARTICULAS: 24,       // por sentido y dispositivo
  ALTO_MAX: 280,            // alto máximo del dibujo: con más dispositivos se comprime y, si ni así caben, se desplaza
  MUESTREO_MS: 500,         // cada cuánto muestrea el escritorio (la web recibe una muestra cada pocos segundos)
  SUAVIZADO: 0.5,           // peso de la muestra nueva: los caudales no dan saltos bruscos
};
const TEXTO_BASE = 13;      // px: el tamaño del texto de la página
const EMOJI_BASE = 15;      // px: el del icono de cada nodo
const TIPOGRAFIA = 'system-ui, "Noto Sans", "Segoe UI", Roboto, sans-serif';
const TIPOGRAFIA_EMOJI = '"Noto Color Emoji", "Segoe UI Emoji", sans-serif';

/** Partículas por segundo para un caudal (actividad.particulas_por_segundo): de 1 a unas 12; 0 si no hay caudal. */
function particulasPorSegundo(bytesPs) {
  if (bytesPs < 1) return 0;
  return Math.min(12, Math.max(1, 1.5 * (Math.log10(bytesPs) - 1)));
}

/** Lo mismo para dispositivos sin bytes medidos, según sus peticiones por segundo (actividad.particulas_por_peticion). */
function particulasPorPeticion(urbsPs) {
  if (urbsPs <= 0) return 0;
  return Math.min(10, 1 + 3 * Math.log10(1 + urbsPs) / 2);
}

/** Un punto de una curva de Bézier cúbica. */
function bezier(p0, p1, p2, p3, t) {
  const u = 1 - t;
  return [0, 1].map((i) => u ** 3 * p0[i] + 3 * u * u * t * p1[i] + 3 * u * t * t * p2[i] + t ** 3 * p3[i]);
}

/** El alto de cada fila: el que cabe (entre FILA_MIN y FILA) para que se vean todos los dispositivos. */
function altoDeFila(alto, n) {
  return Math.max(ACT.FILA_MIN, Math.min(ACT.FILA, (alto - 2 * ACT.RELLENO) / Math.max(1, n)));
}

/** [radio de los nodos, escala del texto y las partículas] para filas de ese alto: cuantos más dispositivos, más baja es la
 * fila y más pequeños son los iconos y el texto, así caben todos en el mismo alto. Con filas de 26 px o más, a su tamaño. */
function medidasDeFila(fila) {
  const radio = Math.min(ACT.RADIO_NODO * Math.max(0.75, Math.min(1, fila / ACT.FILA)), (fila - 3) / 2);
  const texto = Math.max(ACT.ESCALA_TEXTO_MIN, Math.min(1, fila / ACT.FILA_TEXTO));
  return [Math.max(radio, 2), texto];
}

function tasaVacia() { return { entrada: 0, salida: 0, urbs: 0, bytes: false }; }
function tasaActiva(t) { return t.entrada > 0 || t.salida > 0 || t.urbs > 0; }

class Lienzo {
  /** opciones: colores() → {texto, tenue, borde, nodo, entrada, salida} (colores CSS); tam(bytes) → «1.5 MB»;
   * peticiones(n) → «12 requests/s» (ya traducido); quieto: sin partículas en movimiento (prefers-reduced-motion). */
  constructor(opciones) {
    this.colores = opciones.colores;
    this.tam = opciones.tam;
    this.peticiones = opciones.peticiones;
    this.quieto = !!opciones.quieto;
    this.filas = [];
    this.sucio = true;
    this.recortes = new Map();
  }

  // ---------------------------------------------------------------- datos
  /** Los dispositivos a dibujar, como {ruta, titulo, emoji}. Los que ya estaban conservan sus partículas. */
  poner(dispositivos) {
    const previas = new Map(this.filas.map((f) => [f.ruta, f]));
    const nuevas = dispositivos.map((d) => {
      const f = previas.get(d.ruta) || { ruta: d.ruta, tasa: tasaVacia(), nueva: true, salida: [], entrada: [], mixtas: [],
                                         accSalida: 0, accEntrada: 0, accMixto: 0, alterna: 1 };
      f.nombre = d.titulo;
      f.emoji = d.emoji;
      return f;
    });
    this.filas = nuevas;
    this.sucio = true;
  }

  /** Los caudales nuevos ({ruta: {entrada, salida, urbs, bytes}}). `segundos` es el tiempo que pasó desde la muestra
   * anterior: el suavizado del escritorio (SUAVIZADO por cada MUESTREO_MS) se aplica a ese tiempo. */
  aplicar(tasas, segundos) {
    const alfa = 1 - Math.pow(1 - ACT.SUAVIZADO, Math.max(0, segundos * 1000) / ACT.MUESTREO_MS);
    for (const f of this.filas) {
      const n = tasas[f.ruta];
      if (!n) continue;
      const a = f.nueva ? 1 : alfa;            // el primer dato de un dispositivo se toma tal cual: no hay nada que suavizar
      f.nueva = false;
      const t = f.tasa;
      t.entrada = a * n.entrada + (1 - a) * t.entrada;
      t.salida = a * n.salida + (1 - a) * t.salida;
      t.urbs = a * n.urbs + (1 - a) * t.urbs;
      t.bytes = !!n.bytes;
      if (t.entrada < 1) t.entrada = 0;
      if (t.salida < 1) t.salida = 0;
      if (t.urbs < 0.05) t.urbs = 0;
    }
    this.sucio = true;
  }

  /** Lo que se escribe junto a cada dispositivo: caudales en bytes si se miden y, si no, peticiones por segundo. */
  textoTasa(t) {
    if (t.bytes && (t.entrada >= 1 || t.salida >= 1)) return "→ " + this.tam(t.salida) + "/s    ← " + this.tam(t.entrada) + "/s";
    if (t.urbs > 0) return this.peticiones(Math.round(t.urbs));
    return "—";
  }

  // ------------------------------------------------------------ animación
  /** Avanza las partículas `dt` segundos. Devuelve si hay algo en movimiento (si no, no hace falta volver a dibujar). */
  mover(dt) {
    let movido = false;
    for (const f of this.filas) movido = this.moverFila(f, dt) || movido;
    return movido;
  }

  moverFila(f, dt) {
    const t = f.tasa;
    if (!this.quieto) {
      if (t.bytes) {
        f.accSalida += particulasPorSegundo(t.salida) * dt;
        f.accEntrada += particulasPorSegundo(t.entrada) * dt;
      } else {
        f.accMixto += particulasPorPeticion(t.urbs) * dt;
      }
    }
    while (f.accSalida >= 1 && f.salida.length < ACT.MAX_PARTICULAS) { f.accSalida -= 1; f.salida.push(0); }
    while (f.accEntrada >= 1 && f.entrada.length < ACT.MAX_PARTICULAS) { f.accEntrada -= 1; f.entrada.push(1); }
    while (f.accMixto >= 1 && f.mixtas.length < ACT.MAX_PARTICULAS) {
      f.accMixto -= 1;
      f.alterna = -f.alterna;
      f.mixtas.push([f.alterna > 0 ? 0 : 1, f.alterna]);
    }
    f.accSalida = Math.min(f.accSalida, 1);
    f.accEntrada = Math.min(f.accEntrada, 1);
    f.accMixto = Math.min(f.accMixto, 1);
    const hay = f.salida.length > 0 || f.entrada.length > 0 || f.mixtas.length > 0;
    const paso = ACT.VELOCIDAD * dt;
    f.salida = f.salida.map((p) => p + paso).filter((p) => p <= 1);
    f.entrada = f.entrada.map((p) => p - paso).filter((p) => p >= 0);
    f.mixtas = f.mixtas.map(([p, s]) => [p + s * paso, s]).filter(([p]) => p >= 0 && p <= 1);
    return hay;
  }

  /** Las partículas de un hilo por color: «azul» (van al dispositivo) y «verde» (vuelven al equipo). */
  static grupos(f) {
    return [[f.salida, "azul"], [f.entrada, "verde"],
            [f.mixtas.filter(([, s]) => s > 0).map(([p]) => p), "azul"], [f.mixtas.filter(([, s]) => s < 0).map(([p]) => p), "verde"]];
  }

  // ----------------------------------------------------------- medidas
  /** El alto que pide el dibujo: lo que ocupan sus filas a su altura normal, sin pasar de `maximo`, pero nunca menos de lo
   * que ocupan a la altura mínima (entonces se desplaza). */
  alto(maximo) {
    const n = Math.max(1, this.filas.length);
    return Math.max(2 * ACT.RELLENO + n * ACT.FILA_MIN, Math.min(2 * ACT.RELLENO + n * ACT.FILA, maximo));
  }

  // ------------------------------------------------------------- dibujo
  recortar(g, texto, ancho) {
    const clave = g.font + "|" + ancho + "|" + texto;
    let r = this.recortes.get(clave);
    if (r !== undefined) return r;
    r = texto;
    if (g.measureText(texto).width > ancho) {
      let n = texto.length;
      while (n > 1 && g.measureText(texto.slice(0, n) + "…").width > ancho) n--;
      r = texto.slice(0, n) + "…";
    }
    if (this.recortes.size > 500) this.recortes.clear();
    this.recortes.set(clave, r);
    return r;
  }

  /** Escribe un texto con su centro vertical en y (y, si `centrado`, el horizontal en x). Devuelve lo que mide. */
  texto(g, texto, x, y, color, { escala = 1, negrita = false, ancho = -1, centrado = false } = {}) {
    g.font = (negrita ? "700 " : "") + (TEXTO_BASE * escala) + "px " + TIPOGRAFIA;
    g.textAlign = centrado ? "center" : "left";
    g.textBaseline = "middle";
    g.fillStyle = color;
    g.globalAlpha = 1;
    const t = ancho > 0 ? this.recortar(g, texto, ancho) : texto;
    g.fillText(t, x, y);
    return g.measureText(t).width;
  }

  static circulo(g, x, y, r, color, alfa = 1) {
    g.globalAlpha = alfa;
    g.fillStyle = color;
    g.beginPath();
    g.arc(x, y, r, 0, 2 * Math.PI);
    g.fill();
    g.globalAlpha = 1;
  }

  nodo(g, cx, cy, r, emoji, borde, alfaBorde, fondo, escala) {
    Lienzo.circulo(g, cx, cy, r, borde, alfaBorde);
    Lienzo.circulo(g, cx, cy, r - 1.6, fondo);
    g.font = (EMOJI_BASE * (r > 18 ? 1.25 : escala)) + "px " + TIPOGRAFIA_EMOJI;
    g.textAlign = "center";
    g.textBaseline = "middle";
    g.fillStyle = "#ffffff";
    g.fillText(emoji, cx, cy + 1);
  }

  /** Dibuja todo en un lienzo de `ancho` × `alto` píxeles (el contexto ya está escalado a píxeles de CSS). */
  pintar(g, ancho, alto, equipo) {
    this.sucio = false;
    g.clearRect(0, 0, ancho, alto);
    const n = this.filas.length;
    if (!n || ancho < 200) return;
    const c = this.colores();
    const hx = ACT.RADIO_EQUIPO + 24, hy = alto / 2;
    const dx = Math.max(hx + 160, ancho - 300);
    const fila = altoDeFila(alto, n);
    const [radio, e] = medidasDeFila(fila);        // con las filas comprimidas, nodos y texto más pequeños
    const y0 = (alto - n * fila) / 2;              // el bloque, centrado si sobra altura

    // hilos (debajo de todo)
    const recorridos = this.filas.map((f, i) => {
      const ry = y0 + fila * i + fila / 2;
      const x0 = hx + ACT.RADIO_EQUIPO, x1 = dx - radio, medio = (x0 + x1) / 2;
      const ctrl = [[x0, hy], [medio, hy], [medio, ry], [x1, ry]];
      g.beginPath();
      g.moveTo(...ctrl[0]);
      g.bezierCurveTo(...ctrl[1], ...ctrl[2], ...ctrl[3]);
      g.strokeStyle = c.texto;
      g.lineWidth = 2;
      g.globalAlpha = tasaActiva(f.tasa) || f.salida.length || f.entrada.length || f.mixtas.length ? 0.34 : 0.14;
      g.stroke();
      g.globalAlpha = 1;
      return ctrl;
    });

    // partículas
    this.filas.forEach((f, i) => {
      for (const [posiciones, nombre] of Lienzo.grupos(f)) {
        const color = nombre === "azul" ? c.entrada : c.salida;
        for (const t of posiciones) {
          const [x, y] = bezier(...recorridos[i], t);
          const desvanece = Math.min(1, t / 0.07, (1 - t) / 0.07);
          Lienzo.circulo(g, x, y, 6 * e, color, 0.25 * desvanece);        // el halo
          Lienzo.circulo(g, x, y, 3.3 * e, color, desvanece);
        }
      }
    });

    // nodos
    this.nodo(g, hx, hy, ACT.RADIO_EQUIPO, "🖥️", c.borde, 1, c.nodo, 1);
    this.texto(g, equipo, hx, hy + ACT.RADIO_EQUIPO + 11, c.tenue, { escala: 0.8, centrado: true });
    const desfase = fila * 0.2;
    const compacta = fila < ACT.FILA_COMPACTA;
    this.filas.forEach((f, i) => {
      const ry = y0 + fila * i + fila / 2;
      const activo = tasaActiva(f.tasa);          // con actividad, el borde del nodo es el color del texto a media opacidad
      this.nodo(g, dx, ry, radio, f.emoji, activo ? c.texto : c.borde, activo ? 0.5 : 1, c.nodo, radio / ACT.RADIO_NODO);
      const x = dx + radio + 12;
      const anchoTxt = Math.max(40, Math.floor(ancho - x - 4));
      if (compacta) {        // una línea: el nombre y, a continuación, el caudal
        const w = this.texto(g, f.nombre, x, ry, c.texto, { escala: 0.95 * e, negrita: true, ancho: Math.floor(anchoTxt * 0.62) });
        this.texto(g, this.textoTasa(f.tasa), x + w + 10, ry, c.tenue, { escala: 0.85 * e, ancho: Math.max(30, anchoTxt - w - 10) });
      } else {
        this.texto(g, f.nombre, x, ry - desfase, c.texto, { negrita: true, ancho: anchoTxt });
        this.texto(g, this.textoTasa(f.tasa), x, ry + desfase, c.tenue, { escala: 0.85, ancho: anchoTxt });
      }
    });
  }
}

if (typeof module !== "undefined") {
  module.exports = { ACT, Lienzo, particulasPorSegundo, particulasPorPeticion, bezier, altoDeFila, medidasDeFila };
}
