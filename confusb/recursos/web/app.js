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
  const unidades = ["B", "KB", "MB", "GB", "TB"];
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

// --------------------------------------------------------------------------------------------------- entrada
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
  raiz.replaceChildren(h("main", { class: "entrada" }, h("img", { src: "/logo.svg", alt: "" }), h("h1", null, T.acceso), formulario));
  campo.focus();
}

// ------------------------------------------------------------------------------------------------ cabecera
let cab = null;
function cabecera() {
  cab = { equipo: h("span", { class: "tenue pequeno" }), cpu: h("span", { class: "ficha" }), barra: h("i"), ram: h("span", { class: "ficha" }) };
  cab.ram.append(h("span", { class: "texto" }), h("span", { class: "barra" }, cab.barra));
  return h("header", { class: "cabecera" },
    h("img", { src: "/icono.svg", alt: "" }),
    h("div", { class: "marca" }, h("b", null, "confusb"), cab.equipo),
    h("div", { class: "datos" }, cab.cpu, cab.ram,
      h("button", { class: "suave", onclick: async () => { try { await api("/api/salir", {}); } catch (e) { /* ya no hay sesión */ } pintarEntrada(); } }, T.salir)));
}

function actualizarCabecera() {
  if (!cab || !estado) return;
  cab.equipo.textContent = "v" + estado.version + " · " + estado.equipo;
  cab.cpu.textContent = estado.cpu || "";
  cab.cpu.hidden = !estado.cpu;
  const [usada, total] = estado.ram;
  cab.ram.hidden = !total;
  cab.ram.firstChild.textContent = T.ram + " " + tam(usada) + " / " + tam(total);
  cab.barra.style.width = total ? Math.min(100, Math.round((usada / total) * 100)) + "%" : "0%";
}

// ------------------------------------------------------------------------------------------------ la lista
let lista = null;
const tarjetas = new Map();

function pintarLista() {
  tarjetas.clear();
  const mostrarHubs = h("input", { type: "checkbox", id: "hubs", onchange: () => { localStorage.setItem("confusb.hubs", mostrarHubs.checked ? "1" : ""); actualizarLista(); } });
  mostrarHubs.checked = localStorage.getItem("confusb.hubs") === "1";
  lista = { rejilla: h("div", { class: "rejilla" }), vacio: h("p", { class: "tenue" }, T.ninguno), hubs: mostrarHubs,
            puertos: h("div", { class: "tarjeta" }), registro: h("div", { class: "tarjeta" }), resumen: h("span", { class: "tenue pequeno" }) };
  raiz.replaceChildren(h("main", null, cabecera(),
    h("h2", null, T.dispositivos, " ", h("label", { class: "tenue pequeno", for: "hubs" }, mostrarHubs, " ", T.ver_hubs)),
    lista.rejilla, lista.vacio,
    h("div", { class: "dos" },
      h("section", null, h("h2", null, T.puertos, " ", lista.resumen), lista.puertos),
      h("section", null, h("h2", null, T.registro), lista.registro))));
  actualizarLista();
}

function tarjetaDe(d) {
  const e = { el: null, titulo: h("div", { class: "titulo" }), sub: h("div", { class: "tenue pequeno" }), fichas: h("div", { class: "fichas" }),
              lienzo: h("canvas", { class: "actividad" }), vel: h("div", { class: "velocidades" }, h("span"), h("span")) };
  e.el = h("div", { class: "tarjeta dispositivo", role: "link", tabindex: "0", onclick: () => { location.hash = "#/d/" + d.ruta; },
                    onkeydown: (ev) => { if (ev.key === "Enter") location.hash = "#/d/" + d.ruta; } },
    e.titulo, e.sub, e.fichas, e.lienzo, e.vel);
  return e;
}

function fichasDe(d) {
  const f = [];
  if (d.hub) f.push(h("span", { class: "etiqueta" }, "Hub"));
  if (d.velocidad) f.push(h("span", { class: "etiqueta" }, d.velocidad));
  for (const c of d.clases.slice(0, 2)) f.push(h("span", { class: "etiqueta" }, c));
  if (!d.hub) f.push(h("span", { class: "etiqueta " + (d.controlador ? "ok" : "error") }, d.controlador ? T.con_driver : T.sin_driver));
  if (d.capacidad) f.push(h("span", { class: "etiqueta" }, tam(d.capacidad)));
  return f;
}

function actualizarTarjeta(e, d) {
  e.titulo.textContent = d.titulo;
  e.sub.textContent = [d.fabricante, d.id, d.puerto].filter(Boolean).join(" · ");
  e.fichas.replaceChildren(...fichasDe(d));
  e.vel.firstChild.textContent = velocidades(d.actividad);
  e.vel.lastChild.textContent = d.drivers.join(", ");
  dibujar(e.lienzo, d.historial, d.actividad.bytes);
}

function filaPuerto(p) {
  const quien = p.interno ? T.interno : (p.libre ? T.libre : p.dispositivo);
  return h("div", { class: "fila" },
    h("span", { class: "quien" }, h("b", null, p.etiqueta), " ", h("span", { class: "tenue" }, p.hub ? "· " + p.hub : "")),
    h("span", { class: "etiqueta" }, p.tipo),
    h("span", { class: p.libre ? "libre" : "" }, quien),
    p.funciona_a ? h("span", { class: "tenue pequeno" }, texto(T.funciona_a, { speed: p.funciona_a })) : null);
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
  const verHubs = lista.hubs.checked;
  const visibles = estado.dispositivos.filter((d) => verHubs || !d.hub);
  const claves = new Set(visibles.map((d) => d.ruta));
  for (const [ruta, e] of tarjetas) if (!claves.has(ruta)) { e.el.remove(); tarjetas.delete(ruta); }
  visibles.forEach((d, i) => {
    let e = tarjetas.get(d.ruta);
    if (!e) { e = tarjetaDe(d); tarjetas.set(d.ruta, e); }
    if (lista.rejilla.children[i] !== e.el) lista.rejilla.insertBefore(e.el, lista.rejilla.children[i] || null);
    actualizarTarjeta(e, d);
  });
  lista.vacio.hidden = visibles.length > 0;
  lista.resumen.textContent = estado.puertos.resumen;
  const ps = estado.puertos.lista.map(filaPuerto);
  const mejoras = estado.puertos.mejoras.map((m) => h("div", { class: "consejo" }, h("b", null, m.titulo), h("div", { class: "tenue pequeno" }, m.texto)));
  poner(lista.puertos, h("div", { class: "lista" }, ps), mejoras.length ? h("div", null, h("div", { class: "pequeno tenue" }, T.mejoras), mejoras) : null);
  poner(lista.registro, h("div", { class: "lista" }, estado.eventos.length ? estado.eventos.map(filaEvento) : h("span", { class: "tenue" }, "—")));
}

// ----------------------------------------------------------------------------------------------- el detalle
let detalle = null;

async function pintarDetalle(ruta) {
  detalle = { ruta, lienzo: h("canvas", { class: "actividad" }), vel: h("span", { class: "tenue pequeno" }), baja: h("div", { class: "aviso-barra error-barra", hidden: true }, T.ya_no_esta),
              cuerpo: h("div"), software: h("div", null, h("p", { class: "tenue" }, T.buscando)), trabajo: h("div") };
  raiz.replaceChildren(h("main", null, cabecera(),
    h("div", { class: "encabezado" }, h("button", { class: "suave", onclick: () => { location.hash = "#/"; } }, "← " + T.volver), h("h1", { id: "titulo-detalle" })),
    detalle.baja, h("div", { class: "tarjeta" }, detalle.lienzo, detalle.vel),
    detalle.cuerpo, h("h2", null, T.software), detalle.trabajo, detalle.software));
  actualizarCabecera();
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
    if (++fallos === 3) raiz.prepend(h("div", { class: "aviso-barra error-barra", id: "sin-conexion" }, T.sin_conexion));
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
