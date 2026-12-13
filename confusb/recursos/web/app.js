/* confusb: interfaz web. Sin dependencias.
 *
 * Todo lo que viene del servidor se pone con textContent (nunca innerHTML): los nombres de los dispositivos los dicta
 * el propio aparato USB y no son de fiar. Los textos de la página los traduce el servidor (/api/textos). */
"use strict";

const raiz = document.getElementById("raiz");
let T = {};                       // textos traducidos
let estado = null;                // la última respuesta de /api/estado
let vista = { tipo: "lista" };    // lista | detalle
let temporizador = null;
let fallos = 0;

// ------------------------------------------------------------------------------------------------- utilidades
function h(etiqueta, atributos, ...hijos) {
  const e = document.createElement(etiqueta);
  for (const [k, v] of Object.entries(atributos || {})) {
    if (v === false || v === null || v === undefined) continue;
    if (k === "class") e.className = v;
    else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else e.setAttribute(k, v === true ? "" : v);
  }
  for (const hijo of hijos.flat(Infinity)) {
    if (hijo === null || hijo === undefined || hijo === false) continue;
    e.append(hijo instanceof Node ? hijo : String(hijo));
  }
  return e;
}

function poner(el, ...hijos) {       // replaceChildren sin los «null»: no se escribirían como texto
  el.replaceChildren(...hijos.flat(Infinity).filter((x) => x !== null && x !== undefined && x !== false));
}

function texto(plantilla, valores) {
  return String(plantilla).replace(/\{(\w+)\}/g, (_m, k) => (k in valores ? valores[k] : ""));
}

function tam(bytes) {
  const unidades = ["B", "kB", "MB", "GB", "TB"];
  let i = 0, n = bytes;
  while (n >= 1000 && i < unidades.length - 1) { n /= 1000; i++; }
  return (i === 0 || n >= 100 ? Math.round(n) : n.toFixed(1)) + " " + unidades[i];
}

async function api(ruta, cuerpo) {
  const opciones = { credentials: "same-origin" };
  if (cuerpo !== undefined) {
    Object.assign(opciones, { method: "POST", headers: { "Content-Type": "application/json", "X-Confusb": "1" },
                              body: JSON.stringify(cuerpo) });
  }
  const r = await fetch(ruta, opciones);
  if (r.status === 401 && ruta !== "/api/entrar") { const e = new Error("401"); e.sesion = true; throw e; }
  const datos = await r.json().catch(() => ({}));
  if (!r.ok) { const e = new Error(datos.error || r.statusText); e.estado = r.status; throw e; }
  return datos;
}

function dibujar(canvas, historial, conBytes) {
  const escala = window.devicePixelRatio || 1;
  const ancho = canvas.clientWidth || 260, alto = canvas.clientHeight || 42;
  if (canvas.width !== Math.round(ancho * escala)) { canvas.width = Math.round(ancho * escala); canvas.height = Math.round(alto * escala); }
  const g = canvas.getContext("2d");
  g.setTransform(escala, 0, 0, escala, 0, 0);
  g.clearRect(0, 0, ancho, alto);
  const estilo = getComputedStyle(document.documentElement);
  const serie = (historial || []).map((m) => (conBytes ? m[0] + m[1] : m[2]));
  const maximo = Math.max(1, ...serie);
  const paso = ancho / Math.max(1, 59);
  const x0 = ancho - (serie.length - 1) * paso;
  g.strokeStyle = estilo.getPropertyValue("--borde"); g.beginPath(); g.moveTo(0, alto - 0.5); g.lineTo(ancho, alto - 0.5); g.stroke();
  if (serie.length < 2) return;
  g.beginPath();
  serie.forEach((v, i) => { const x = x0 + i * paso, y = alto - 2 - (v / maximo) * (alto - 6); i ? g.lineTo(x, y) : g.moveTo(x, y); });
  g.strokeStyle = estilo.getPropertyValue("--acento"); g.lineWidth = 1.6; g.stroke();
  g.lineTo(ancho, alto); g.lineTo(x0, alto); g.closePath();
  g.globalAlpha = 0.18; g.fillStyle = g.strokeStyle; g.fill(); g.globalAlpha = 1;
}

function velocidades(a) {
  return a.bytes ? "↓ " + tam(a.entrada) + "/s   ↑ " + tam(a.salida) + "/s" : (a.urbs > 0 ? a.urbs + " URB/s" : "");
}

// ------------------------------------------------------------------------------------------ marco de las vistas
// El emblema o el logo, con la variante de colores para el tema claro (como hace la ventana de escritorio).
function imagenMarca(clase, oscuro = "/icono.svg", claro = "/icono-claro.svg") {
  return h("picture", null, h("source", { media: "(prefers-color-scheme: light)", srcset: claro }),
           h("img", { class: clase, src: oscuro, alt: "" }));
}

async function salir() {
  try { await api("/api/salir", {}); } catch (e) { /* ya no hay sesión */ }
  pintarEntrada();
}

// La ventana: cabecera arriba, el contenido en medio, y (en la lista) el panel de abajo y la barra de estado.
function ventana(...partes) { return h("div", { class: "ventana" }, partes); }

function pintarEntrada(mensaje) {
  clearTimeout(temporizador);
  const campo = h("input", { type: "password", autocomplete: "current-password", autofocus: true, "aria-label": T.contrasena, placeholder: T.contrasena });
  const aviso = h("div", { class: "mal", role: "alert" }, mensaje || "");
  const formulario = h("form", { onsubmit: async (ev) => {
    ev.preventDefault();
    aviso.textContent = "";
    try { await api("/api/entrar", { token: campo.value }); arrancar(); }
    catch (e) { aviso.textContent = e.estado === 429 ? T.demasiados : T.mal; campo.select(); }
  } }, campo, h("button", { type: "submit" }, T.entrar), aviso);
  raiz.replaceChildren(h("main", { class: "entrada" }, imagenMarca("emblema", "/logo.svg", "/logo-claro.svg"), h("h1", null, T.acceso), formulario));
  campo.focus();
}

// ------------------------------------------------------------------------------------------------ cabecera
let cab = null;
function cabecera() {
  cab = { admin: h("div"), equipo: h("div", { class: "marca-sub equipo" }) };
  return h("header", { class: "cabecera" },
    imagenMarca("emblema"),
    h("div", { class: "marca" }, h("b", null, "CONFUSB"), h("span", { class: "marca-sub" }, T.subtitulo)),
    h("div", { class: "sistema" }, cab.admin, cab.equipo),
    h("div", { class: "botones-cabecera" },
      h("button", { onclick: () => refrescar() }, "🔄  " + T.actualizar),
      h("button", { class: "suave", onclick: salir }, T.salir)));
}

function actualizarCabecera() {
  if (!cab || !estado) return;
  cab.admin.className = estado.administrador ? "admin-ok" : "aviso-admin";
  cab.admin.textContent = (estado.administrador ? "✔  " + T.administrador : "⚠  " + T.no_administrador);
  const [usada, total] = estado.ram;
  cab.equipo.textContent = [estado.cpu, total ? T.ram + " " + tam(usada) + " / " + tam(total) : ""].filter(Boolean).join("  ·  ");
}

// La barra de abajo: etiqueta de color, cuántos dispositivos hay y, a la derecha, qué servidor es.
let barra = null;
function barraEstado() {
  barra = { texto: h("span"), servidor: h("span", { class: "derecha" }) };
  return h("footer", { class: "barra-estado" }, h("span", { class: "barra-etiqueta" }, "USB"), barra.texto, barra.servidor);
}

function actualizarBarra() {
  if (!barra || !estado) return;
  barra.texto.textContent = texto(T.conectados_n, { n: estado.dispositivos.filter((d) => !d.raiz).length });
  barra.servidor.textContent = estado.equipo + " · confusb " + estado.version;
}

// ------------------------------------------------------------------------------------------------ la lista
let lista = null;
const tarjetas = new Map();
const PAGINAS = [["actividad", () => T.actividad], ["puertos", () => T.puertos_libres], ["registro", () => T.registro]];

function flecha(signo, ayuda, sentido) {
  return h("button", { class: "flecha", title: ayuda, "aria-label": ayuda, onclick: () => {
    const c = lista.carril, una = c.firstElementChild ? c.firstElementChild.getBoundingClientRect().width + 12 : 340;
    c.scrollBy({ left: sentido * una, behavior: "smooth" });
  } }, signo);
}

function actualizarFlechas() {
  if (!lista) return;
  const c = lista.carril;
  lista.izquierda.disabled = c.scrollLeft <= 4;
  lista.derecha.disabled = c.scrollLeft + c.clientWidth >= c.scrollWidth - 4;
}

function elegirPagina(clave) {
  lista.pagina = lista.pagina === clave ? "" : clave;           // pulsar la abierta la recoge
  localStorage.setItem("confusb.panel", lista.pagina);
  pintarPanel();
  actualizarLista();
}

function pintarPanel() {
  lista.tarjetaPanel.hidden = !lista.pagina;
  lista.tarjetaPanel.replaceChildren();
  lista.lienzo = null;
  lista.firmaPuertos = null;
  if (lista.pagina === "actividad") {
    lista.lienzo = crearLienzo();
    lista.tarjetaPanel.append(
      h("div", { class: "cab-tarjeta" }, h("div", { class: "seccion" }, T.actividad),
        h("div", { class: "leyenda" }, h("span", { class: "hacia" }, h("i"), T.al_dispositivo), h("span", { class: "desde" }, h("i"), T.del_dispositivo))),
      lista.lienzo.caja, lista.lienzo.lectores);
  } else if (lista.pagina === "puertos") {
    lista.cuentaPuertos = h("span", { class: "dim" });
    lista.cuerpoPuertos = h("div", { class: "cuerpo-puertos" });
    lista.tarjetaPanel.append(h("div", { class: "cab-tarjeta" }, h("div", { class: "seccion" }, T.puertos_libres), lista.cuentaPuertos), lista.cuerpoPuertos);
  } else if (lista.pagina === "registro") {        // solo en la web: lo que se conectó y desconectó aunque nadie mirase
    lista.eventos = h("div", { class: "lista" });
    lista.tarjetaPanel.append(h("div", { class: "seccion" }, T.registro), lista.eventos);
  }
  for (const [clave, boton] of lista.lenguetas) boton.classList.toggle("activa", clave === lista.pagina);
}

function pintarLista() {
  tarjetas.clear();
  const mostrarHubs = h("input", { type: "checkbox", id: "hubs", onchange: () => { localStorage.setItem("confusb.hubs", mostrarHubs.checked ? "1" : ""); actualizarLista(); } });
  mostrarHubs.checked = localStorage.getItem("confusb.hubs") === "1";
  const guardada = localStorage.getItem("confusb.panel");
  lista = { mejoras: h("div", { class: "card mejoras", hidden: true }), carril: h("div", { class: "carril", onscroll: () => actualizarFlechas() }), vacio: h("p", { class: "tenue vacio" }, T.ninguno), hubs: mostrarHubs,
            izquierda: flecha("‹", T.izquierda, -1), derecha: flecha("›", T.derecha, 1),
            pagina: guardada === null ? "actividad" : guardada, tarjetaPanel: h("div", { class: "card tarjeta-panel" }), lenguetas: new Map() };
  for (const [clave, titulo] of PAGINAS) {
    lista.lenguetas.set(clave, h("button", { class: "lengueta", onclick: () => elegirPagina(clave) }, titulo()));
  }
  new ResizeObserver(() => actualizarFlechas()).observe(lista.carril);
  raiz.replaceChildren(ventana(cabecera(),
    h("div", { class: "cuerpo" },
      h("div", { class: "barra-hubs" }, h("label", { for: "hubs" }, mostrarHubs, " ", T.ver_hubs)),
      lista.mejoras,
      h("div", { class: "fila-tarjetas" }, lista.izquierda, lista.carril, lista.derecha), lista.vacio),
    h("div", { class: "panel" }, lista.tarjetaPanel, h("div", { class: "lenguetas" }, [...lista.lenguetas.values()])),
    barraEstado()));
  pintarPanel();
  actualizarLista();
}

function tarjetaDe(d) {
  const e = { el: null, icono: h("span", { class: "mod-icon" }), titulo: h("span", { class: "mod-name" }), driver: h("span", { class: "estado ok" }, T.con_driver),
              fabricante: h("div", { class: "dim" }), id: h("div", { class: "mod-big" }), datos: h("dl", { class: "datos" }),
              puerto: h("div", { class: "conectado-a", hidden: true }), firmaPuerto: null, pie: h("div", { class: "mod-pie" }, T.ver_info) };
  const abrir = () => { location.hash = "#/d/" + d.ruta; };
  e.el = h("div", { class: "modcard", role: "link", tabindex: "0",
                    onclick: (ev) => { if (!ev.target.closest(".no-abrir")) abrir(); },      // el desplegable de la ubicación no abre la tarjeta
                    onkeydown: (ev) => { if (ev.key === "Enter" && ev.target === ev.currentTarget) abrir(); } },
    h("div", { class: "cab" }, e.icono, e.titulo, e.driver), e.fabricante, e.id, e.datos, e.puerto, e.pie);
  return e;
}

function filasDe(d) {
  const f = [[T.tipo, d.clases.join(", ") || "—"]];
  if (d.capacidad) f.push([T.capacidad, tam(d.capacidad)]);
  f.push([T.puerto, d.ruta], [T.driver, d.drivers.join(", ") || T.ninguno_driver]);
  if (d.configuracion) f.push([T.configuracion, d.configuracion]);
  return f;
}

function actualizarTarjeta(e, d) {
  e.icono.textContent = d.emoji;
  e.titulo.textContent = d.titulo;
  e.driver.hidden = !d.controlador;
  e.fabricante.textContent = d.fabricante || T.fabricante_desconocido;
  e.id.textContent = d.id;
  e.datos.replaceChildren(...filasDe(d).flatMap(([k, v]) => [h("dt", null, k), h("dd", null, v)]));
  const firma = JSON.stringify([d.puerto, estado.acciones]);      // el bloque solo se rehace si cambia (si no, se cerraría el desplegable)
  if (e.firmaPuerto !== firma) {
    e.firmaPuerto = firma;
    e.puerto.hidden = !d.puerto;
    poner(e.puerto, d.puerto ? [h("div", { class: "seccion" }, T.conectado_a), casillaPuerto(d.puerto)] : null);
  }
}

// ------------------------------------------------------------------------------------------------ los puertos
// Un puerto: su tipo y la velocidad que admite, si está libre o a qué velocidad funciona lo que tiene enchufado, dónde
// está (y, si se puede, elegir dónde).
function casillaPuerto(p) {
  return h("div", { class: "puerto " + (p.libre ? "libre" : "ocupado") + (p.usb3 ? " usb3" : " usb2") },
    h("div", { class: "puerto-cab" }, h("span", { class: "puerto-tipo" }, p.tipo), h("span", { class: "dim" }, p.velocidad)),
    p.libre ? h("span", { class: "puerto-libre" }, T.libre) : (p.funciona_a ? h("span", { class: "dim" }, texto(T.funciona_a, { speed: p.funciona_a })) : null),
    h("span", { class: "dim" }, p.etiqueta),
    p.editable ? controlUbicacion(p) : null);
}

const UBICACIONES = [["", () => T.sin_indicar], ["front", () => T.delante], ["back", () => T.detras]];

function controlUbicacion(p) {
  const permitido = !!estado.acciones;
  const aviso = h("span", { class: "mal", role: "alert" });
  const desplegable = h("select", { "aria-label": T.ubicacion, disabled: !permitido, title: permitido ? null : T.solo_lectura,
                                    onchange: () => cambiarUbicacion(p.clave, desplegable, aviso) },
    UBICACIONES.map(([valor, nombre]) => h("option", { value: valor, selected: valor === p.ubicacion }, nombre())));
  return h("div", { class: "ubicacion no-abrir" }, h("label", { class: "dim" }, T.ubicacion + " ", desplegable), aviso);
}

async function cambiarUbicacion(clave, desplegable, aviso) {
  desplegable.disabled = true;
  aviso.textContent = "";
  try {
    await api("/api/puerto", { clave, lugar: desplegable.value });
    await refrescar();
  } catch (e) {
    if (e.sesion) return pintarEntrada();
    aviso.textContent = texto(T.error, { error: e.message });
    desplegable.disabled = false;
  }
}

function pintarPuertos() {
  const pu = estado.puertos;
  const firma = JSON.stringify([pu, estado.acciones]);
  if (firma === lista.firmaPuertos) return;                       // sin cambios: no se toca nada (un desplegable abierto seguiría abierto)
  lista.firmaPuertos = firma;
  lista.cuentaPuertos.textContent = pu.resumen;
  const rejilla = (ps) => h("div", { class: "puertos" }, ps.map(casillaPuerto));
  const propios = pu.libres.filter((p) => !p.id_hub);
  const hubs = new Map();
  for (const p of pu.libres.filter((q) => q.id_hub)) hubs.set(p.id_hub, [...(hubs.get(p.id_hub) || []), p]);
  poner(lista.cuerpoPuertos,
    pu.libres.length ? null : h("p", null, T.todos_ocupados),
    propios.length ? rejilla(propios) : null,
    [...hubs.values()].map((ps) => [h("div", { class: "seccion" }, texto(T.en_el_hub, { name: ps[0].hub })), rejilla(ps)]),
    h("p", { class: "dim" }, T.nota_tipo),
    pu.hay_ubicables ? h("p", { class: "dim" }, T.nota_uso + (pu.sin_usar ? " " + texto(T.sin_usar, { n: pu.sin_usar }) : "")) : null);
}

// «Podrían ir mejor conectados»: una tarjeta aparte, encima de las de los dispositivos, solo si hay algo que decir
function pintarMejoras() {
  const m = estado.puertos.mejoras;
  lista.mejoras.hidden = !m.length;
  poner(lista.mejoras, m.length ? [h("div", { class: "seccion" }, T.mejoras), h("div", { class: "dim" }, T.mejoras_texto),
    m.map((x) => h("div", { class: "mejora" }, h("span", { class: "mod-icon" }, "💡"),
                   h("div", null, h("div", { class: "mod-name" }, x.titulo), h("div", { class: "dim" }, x.texto))))] : null);
}

// -------------------------------------------------------------------------------------------- la actividad en vivo
// Los colores del dibujo salen de la hoja de estilos (la paleta de la ventana, clara u oscura según el sistema).
let coloresCache = null;
matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => { coloresCache = null; });
function colores() {
  if (!coloresCache) {
    const css = getComputedStyle(document.documentElement), v = (n) => css.getPropertyValue(n).trim();
    coloresCache = { texto: v("--texto"), tenue: v("--tenue"), borde: v("--borde"), nodo: v("--nodo"), entrada: v("--entrada"), salida: v("--salida") };
  }
  return coloresCache;
}

function crearLienzo() {
  const canvas = h("canvas", { class: "lienzo", role: "img", "aria-label": T.actividad });
  const l = { canvas, caja: h("div", { class: "lienzo-caja" }, canvas), lectores: h("ul", { class: "solo-lectores" }), ultimo: 0, ultimaMuestra: 0,
              ancho: 0, alto: 0,
              dibujo: new Lienzo({ colores, tam, peticiones: (n) => texto(T.peticiones, { n }),
                                   quieto: matchMedia("(prefers-reduced-motion: reduce)").matches }) };
  requestAnimationFrame((ahora) => animar(l, ahora));
  return l;
}

// Cada fotograma: avanza las partículas y, si algo se movió o cambió, dibuja. Se para solo cuando el dibujo ya no está en la página.
function animar(l, ahora) {
  if (!l.canvas.isConnected) return;
  const dt = l.ultimo ? Math.min(0.1, (ahora - l.ultimo) / 1000) : 0;
  l.ultimo = ahora;
  const movido = dt > 0 ? l.dibujo.mover(dt) : false;
  const ancho = Math.floor(l.caja.clientWidth);
  const disponible = Math.min(ACT.ALTO_MAX, Math.max(110, innerHeight * 0.4 - 90));       // lo que da el panel de abajo
  const alto = Math.round(l.dibujo.alto(disponible));
  const escala = window.devicePixelRatio || 1;
  const cambio = ancho !== l.ancho || alto !== l.alto || escala !== l.escala;
  if (cambio && ancho > 0) {
    Object.assign(l, { ancho, alto, escala });
    l.canvas.width = Math.round(ancho * escala);
    l.canvas.height = Math.round(alto * escala);
    l.canvas.style.height = alto + "px";
  }
  if (ancho > 0 && (movido || l.dibujo.sucio || cambio)) {
    const g = l.canvas.getContext("2d");
    g.setTransform(escala, 0, 0, escala, 0, 0);
    l.dibujo.pintar(g, ancho, alto, T.equipo);
  }
  requestAnimationFrame((t) => animar(l, t));
}

function alimentarLienzo(dispositivos) {
  const l = lista.lienzo, ahora = performance.now() / 1000;
  l.dibujo.poner(dispositivos);
  l.dibujo.aplicar(Object.fromEntries(dispositivos.map((d) => [d.ruta, d.actividad])), l.ultimaMuestra ? ahora - l.ultimaMuestra : ACT.MUESTREO_MS / 1000);
  l.ultimaMuestra = ahora;
  // el mismo dato, como texto, para quien no ve el dibujo
  poner(l.lectores, dispositivos.map((d) => h("li", null, d.titulo + ": " + l.dibujo.textoTasa(l.dibujo.filas.find((f) => f.ruta === d.ruta).tasa))));
}

function filaEvento(e) {
  const cuando = new Date(e.t * 1000).toLocaleString(undefined, { dateStyle: "short", timeStyle: "medium" });
  return h("div", { class: "fila" },
    h("span", { class: "tenue pequeno" }, cuando),
    h("span", { class: "etiqueta " + (e.tipo === "conectado" ? "ok" : "") }, e.tipo === "conectado" ? T.conectado : T.desconectado),
    h("span", { class: "quien" }, e.titulo, " ", h("span", { class: "tenue" }, e.id)),
    e.nuevo ? h("span", { class: "etiqueta nuevo" }, T.nuevo) : null);
}

function actualizarLista() {
  if (!estado || vista.tipo !== "lista" || !lista) return;
  actualizarCabecera();
  actualizarBarra();
  const verHubs = lista.hubs.checked;
  const visibles = estado.dispositivos.filter((d) => verHubs || !d.hub);
  const claves = new Set(visibles.map((d) => d.ruta));
  for (const [ruta, e] of tarjetas) if (!claves.has(ruta)) { e.el.remove(); tarjetas.delete(ruta); }
  visibles.forEach((d, i) => {
    let e = tarjetas.get(d.ruta);
    if (!e) { e = tarjetaDe(d); tarjetas.set(d.ruta, e); }
    if (lista.carril.children[i] !== e.el) lista.carril.insertBefore(e.el, lista.carril.children[i] || null);
    actualizarTarjeta(e, d);
  });
  lista.vacio.hidden = visibles.length > 0;
  pintarMejoras();
  actualizarFlechas();
  // como en la ventana, una lengüeta sin nada que enseñar no se ofrece (el registro es solo de la web y siempre está)
  const conectados = estado.dispositivos.filter((d) => !d.raiz);
  const hay = { actividad: conectados.length > 0, puertos: estado.puertos.hay, registro: true };
  for (const [clave, boton] of lista.lenguetas) boton.hidden = !hay[clave];
  if (lista.pagina && !hay[lista.pagina]) { lista.tarjetaPanel.hidden = true; return; }
  lista.tarjetaPanel.hidden = !lista.pagina;
  if (lista.pagina === "actividad") alimentarLienzo(conectados);
  else if (lista.pagina === "puertos") pintarPuertos();
  else if (lista.pagina === "registro") poner(lista.eventos, estado.eventos.length ? estado.eventos.map(filaEvento) : h("span", { class: "tenue" }, "—"));
}

// ----------------------------------------------------------------------------------------------- el detalle
let detalle = null;

async function pintarDetalle(ruta) {
  detalle = { ruta, lienzo: h("canvas", { class: "actividad" }), vel: h("span", { class: "tenue pequeno" }), baja: h("div", { class: "aviso-barra error-barra", hidden: true }, T.ya_no_esta),
              cuerpo: h("div"), software: h("div", null, h("p", { class: "tenue" }, T.buscando)), trabajo: h("div") };
  raiz.replaceChildren(ventana(cabecera(),
    h("div", { class: "cuerpo" }, h("main", { class: "contenido" },
      h("div", { class: "encabezado" }, h("button", { class: "suave", onclick: () => { location.hash = "#/"; } }, "← " + T.volver), h("h1", { id: "titulo-detalle" })),
      detalle.baja, h("div", { class: "tarjeta" }, detalle.lienzo, detalle.vel),
      detalle.cuerpo, h("h2", null, T.software), detalle.trabajo, detalle.software)),
    barraEstado()));
  actualizarCabecera();
  actualizarBarra();
  actualizarDetalle();
  try {
    const d = await api("/api/dispositivo?ruta=" + encodeURIComponent(ruta));
    if (vista.tipo !== "detalle" || vista.ruta !== ruta) return;
    document.getElementById("titulo-detalle").textContent = d.titulo + "  ·  " + d.id;
    detalle.cuerpo.replaceChildren(...cuerpoDetalle(d));
    buscarSoftware(ruta);
  } catch (e) {
    if (e.sesion) return pintarEntrada();
    detalle.cuerpo.replaceChildren(h("div", { class: "aviso-barra error-barra" }, e.estado === 404 ? T.ya_no_esta : texto(T.error, { error: e.message })));
    detalle.software.replaceChildren();
  }
}

function tabla(filas) {
  return h("table", { class: "filas" }, filas.map(([k, v]) => h("tr", null, h("td", null, k), h("td", null, v))));
}

function cuerpoDetalle(d) {
  const partes = d.secciones.filter((s) => s.filas.length).map((s) => h("div", { class: "tarjeta" }, h("h3", null, s.titulo), tabla(s.filas)));
  if (d.nodos.length) partes.push(h("div", { class: "tarjeta" }, h("h3", null, "/dev"), tabla(d.nodos)));
  if (d.interfaces.length) {
    partes.push(h("div", { class: "tarjeta" }, h("h3", null, T.interfaces), d.interfaces.map((i) => h("details", null,
      h("summary", null, i.nombre + " · " + i.clase + (i.controlador ? " · " + i.controlador : "")),
      tabla([["driver", i.controlador || "—"], ["modules", i.modulos.join(", ") || "—"], ...i.endpoints.map((e) => ["endpoint", e])])))));
  }
  for (const c of d.consejos) partes.push(h("div", { class: "consejo" }, c));
  if (d.lsusb) partes.push(h("div", { class: "tarjeta" }, h("details", null, h("summary", null, T.lsusb), h("pre", null, d.lsusb))));
  const props = Object.entries(d.propiedades);
  if (props.length) partes.push(h("div", { class: "tarjeta" }, h("details", null, h("summary", null, "udev"), tabla(props))));
  return partes;
}

function actualizarDetalle() {
  if (!estado || vista.tipo !== "detalle" || !detalle) return;
  actualizarCabecera();
  actualizarBarra();
  const d = estado.dispositivos.find((x) => x.ruta === detalle.ruta);
  detalle.baja.hidden = !!d;
  if (!d) return;
  detalle.vel.textContent = velocidades(d.actividad);
  dibujar(detalle.lienzo, d.historial, d.actividad.bytes);
}

async function buscarSoftware(ruta) {
  while (vista.tipo === "detalle" && vista.ruta === ruta) {
    let datos;
    try { datos = await api("/api/software?ruta=" + encodeURIComponent(ruta)); } catch (e) { return; }
    if (vista.tipo !== "detalle" || vista.ruta !== ruta) return;
    poner(detalle.software, datos.grupos.map(grupoSoftware), datos.listo ? null : h("p", { class: "tenue" }, T.buscando));
    if (datos.listo) return;
    await new Promise((r) => setTimeout(r, 1500));
  }
}

function grupoSoftware(g) {
  return h("div", { class: "tarjeta" }, h("h3", null, g.titulo), g.subtitulo ? h("div", { class: "tenue pequeno" }, g.subtitulo) : null,
    g.items.map((it) => h("div", { class: "elemento" },
      h("div", null, h("b", null, it.titulo), " ", it.estado ? h("span", { class: "etiqueta " + it.nivel }, it.estado) : null),
      it.desc ? h("div", { class: "desc" }, it.desc) : null,
      it.acciones.length ? h("div", { class: "botones" }, it.acciones.map((a) => botonAccion(a))) : null)));
}

function botonAccion(a) {
  if (a.tipo === "url") return h("a", { href: a.url, target: "_blank", rel: "noopener noreferrer" }, a.etiqueta);
  if (!estado || !estado.acciones) return h("span", { class: "tenue pequeno", title: T.solo_lectura }, a.etiqueta);
  const boton = h("button", { onclick: () => lanzar(a, boton) }, a.etiqueta);
  return boton;
}

async function lanzar(a, boton) {
  boton.disabled = true;
  const antes = boton.textContent;
  boton.textContent = T.trabajando;
  const salida = h("pre"), titulo = h("b", null, a.etiqueta);
  detalle.trabajo.replaceChildren(h("div", { class: "tarjeta" }, h("div", null, titulo, " ", h("span", { class: "tenue pequeno" }, T.salida)), salida));
  try {
    const { trabajo } = await api("/api/accion", { ruta: vista.ruta, id: a.id });
    for (;;) {
      const t = await api("/api/trabajo?id=" + trabajo);
      salida.textContent = t.salida;
      salida.scrollTop = salida.scrollHeight;
      if (t.estado !== "ejecutando") {
        titulo.textContent = a.etiqueta + " — " + (t.estado === "hecho" ? (a.tipo === "capture" ? "" : T.terminado) : T.fallo + " (" + t.codigo + ")");
        break;
      }
      await new Promise((r) => setTimeout(r, 1000));
    }
  } catch (e) {
    if (e.sesion) return pintarEntrada();
    salida.textContent = texto(T.error, { error: e.message });
  }
  boton.disabled = false;
  boton.textContent = antes;
  if (vista.tipo === "detalle") buscarSoftware(vista.ruta);
}

// ------------------------------------------------------------------------------------------------- el ciclo
function enrutar() {
  const m = /^#\/d\/(.+)$/.exec(location.hash);
  const ruta = m ? decodeURIComponent(m[1]) : null;
  if (ruta) { vista = { tipo: "detalle", ruta }; pintarDetalle(ruta); }
  else { vista = { tipo: "lista" }; pintarLista(); }
}

async function refrescar() {
  clearTimeout(temporizador);
  try {
    estado = await api("/api/estado");
    fallos = 0;
    document.documentElement.lang = estado.idioma || "en";
    document.title = "confusb · " + estado.equipo;
    vista.tipo === "detalle" ? actualizarDetalle() : actualizarLista();
  } catch (e) {
    if (e.sesion) return pintarEntrada();
    if (++fallos === 3) (document.querySelector(".ventana") || raiz).prepend(h("div", { class: "sin-conexion", id: "sin-conexion" }, T.sin_conexion));
    temporizador = setTimeout(refrescar, 5000);
    return;
  }
  document.getElementById("sin-conexion")?.remove();
  temporizador = setTimeout(refrescar, document.hidden ? 10000 : 2000);
}

async function arrancar() {
  try { estado = await api("/api/estado"); } catch (e) { return pintarEntrada(); }
  enrutar();
  temporizador = setTimeout(refrescar, 2000);
}

async function entrarConFragmento() {
  const m = /^#token=(.+)$/.exec(location.hash);
  if (!m) return true;
  history.replaceState(null, "", location.pathname + location.search);      // el token no se queda en la barra ni en el historial
  try { await api("/api/entrar", { token: decodeURIComponent(m[1]) }); return true; }
  catch (e) { pintarEntrada(e.estado === 429 ? T.demasiados : T.mal); return false; }
}

async function iniciar() {
  try { T = await (await fetch("/api/textos")).json(); } catch (e) { T = {}; }
  window.addEventListener("hashchange", async () => {
    if (/^#token=/.test(location.hash)) { if (await entrarConFragmento()) arrancar(); }   // un enlace con el token pegado en esta pestaña
    else if (estado) enrutar();
  });
  document.addEventListener("visibilitychange", () => { if (!document.hidden && estado) refrescar(); });
  if (await entrarConFragmento()) arrancar();      // el token viaja tras «#»: no llega al servidor ni a ningún registro
}

iniciar();
