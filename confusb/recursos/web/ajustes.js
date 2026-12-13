/* confusb: los ajustes de aspecto de la página. Son los de «Settings» de la ventana de escritorio (preferencias.py) con los
 * mismos nombres, valores por defecto y límites, pero cada navegador guarda los suyos (en localStorage): la web no escribe
 * nada en el servidor por ellos.
 *
 * Sin DOM: solo cuentas con los valores, para probarlas sin navegador (tests/test_web_ajustes.py). Poner el resultado en la
 * página es cosa de app.js. */
"use strict";

// Los de preferencias.py (un test comprueba que siguen siendo los mismos).
const AJ = {
  DEFECTOS: { opacidad: 80, titulo: "normal", marco: "resaltado", sombra: false, esquinas: 12, pie: true, actividad: true,
              cristal: false, cristal_desenfoque: 18, puertos: true, fondo: "imagen", color_fondo: "#0a1120" },
  LIMITES: { opacidad: [20, 100], esquinas: [0, 24], cristal_desenfoque: [2, 40] },
  TITULOS: { normal: null, azul: "#4fa3ff", verde: "#3fb950", cian: "#39c5cf", violeta: "#a78bfa", rosa: "#f472b6",
             ambar: "#e3b341", gris: "#a9b4bf" },
  MARCOS: ["resaltado", "suave", "sin"],
  FONDOS: ["imagen", "color"],
  FACTOR_CRISTAL: 0.62,     // ajustes.py: con el cristal las tarjetas son así de opacas respecto a la opacidad elegida
  CLAVE: "confusb.ajustes",
};
const BOOLEANOS = ["sombra", "pie", "actividad", "cristal", "puertos"];

function esEntero(x) { return typeof x === "number" && Number.isInteger(x); }

// Lo que haya guardado (puede venir roto o de otra versión): solo se acepta lo que vale; lo demás, el valor por defecto.
function limpiar(crudo) {
  const v = { ...AJ.DEFECTOS };
  if (!crudo || typeof crudo !== "object" || Array.isArray(crudo)) return v;
  for (const [k, [min, max]] of Object.entries(AJ.LIMITES)) if (esEntero(crudo[k])) v[k] = Math.max(min, Math.min(max, crudo[k]));
  if (typeof crudo.titulo === "string" && Object.prototype.hasOwnProperty.call(AJ.TITULOS, crudo.titulo)) v.titulo = crudo.titulo;
  if (AJ.MARCOS.includes(crudo.marco)) v.marco = crudo.marco;
  if (AJ.FONDOS.includes(crudo.fondo)) v.fondo = crudo.fondo;
  if (typeof crudo.color_fondo === "string" && /^#[0-9a-fA-F]{6}$/.test(crudo.color_fondo)) v.color_fondo = crudo.color_fondo.toLowerCase();
  for (const k of BOOLEANOS) if (typeof crudo[k] === "boolean") v[k] = crudo[k];
  return v;
}

// La opacidad del tinte de las tarjetas (ajustes.py: alfa_tarjeta): la elegida y, con el cristal, menor para que se vea a su través.
function alfaTarjeta(v) {
  const op = v.opacidad / 100;
  return v.cristal ? op * AJ.FACTOR_CRISTAL : op;
}

// Lo que los ajustes hacen a la página: variables del CSS (null = quitarla) y clases de <html> (verdadero = ponerla).
function aspecto(v) {
  const alfa = Math.round(alfaTarjeta(v) * 1000) / 1000;
  return {
    variables: { "--op": String(alfa), "--esquinas": v.esquinas + "px", "--desenfoque": v.cristal_desenfoque + "px",
                 "--color-titulo": AJ.TITULOS[v.titulo] || null },
    clases: { "marco-suave": v.marco === "suave", "marco-sin": v.marco === "sin", sombra: v.sombra, cristal: v.cristal,
              "sin-pie": !v.pie, "titulo-color": !!AJ.TITULOS[v.titulo] },
  };
}

if (typeof module !== "undefined") module.exports = { AJ, limpiar, alfaTarjeta, aspecto };
