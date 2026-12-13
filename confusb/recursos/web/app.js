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
let idiomaDePagina = "";          // el idioma en que se pidieron los textos: si el servicio cambia de idioma, la página se recarga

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

// ------------------------------------------------------------------------------------------ marco de las vistas
// El emblema o el logo, con la variante de colores para el tema claro (como hace la ventana de escritorio). Van las dos
// imágenes y la hoja de estilos enseña la del tema que toca: el del sistema o el que fuerza un fondo de color liso.
function imagenMarca(clase, oscuro = "/icono.svg", claro = "/icono-claro.svg") {
  return [h("img", { class: clase + " marca-oscura", src: oscuro, alt: "" }), h("img", { class: clase + " marca-clara", src: claro, alt: "" })];
}

async function salir() {
  try { await api("/api/salir", {}); } catch (e) { /* ya no hay sesión */ }
  pintarEntrada();
}

// La ventana: cabecera arriba, el contenido en medio, y (en la lista) el panel de abajo y la barra de estado.
function ventana(clase, ...partes) { return h("div", { class: "ventana " + clase }, partes); }

function pintarEntrada(mensaje) {
  clearTimeout(temporizador);
  document.body.classList.remove("secundaria");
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
  cab = { admin: h("div"), equipo: h("div", { class: "marca-sub equipo" }), idioma: selectorIdioma() };
  return h("header", { class: "cabecera" },
    imagenMarca("emblema"),
    h("div", { class: "marca" }, h("b", null, "CONFUSB"), h("span", { class: "marca-sub" }, T.subtitulo)),
    h("div", { class: "sistema" }, cab.admin, cab.equipo),
    h("div", { class: "botones-cabecera" },
      h("button", { class: "suave", id: "boton-ajustes", onclick: abrirAjustes }, "🎨  " + T.ajustes),
      cab.idioma,
      h("button", { onclick: () => refrescar() }, "🔄  " + T.actualizar),
      h("button", { class: "suave", onclick: salir }, T.salir)));
}

function actualizarCabecera() {
  if (!cab || !estado) return;
  cab.admin.className = estado.administrador ? "admin-ok" : "aviso-admin";
  cab.admin.textContent = (estado.administrador ? "✔  " + T.administrador : "⚠  " + T.no_administrador);
  const [usada, total] = estado.ram;
  cab.equipo.textContent = [estado.cpu, total ? T.ram + " " + tam(usada) + " / " + tam(total) : ""].filter(Boolean).join("  ·  ");
  cab.idioma.disabled = !estado.acciones;                  // cambiar el idioma se guarda en el servidor: con acciones apagadas, no
  cab.idioma.title = estado.acciones ? T.idioma : T.solo_lectura;
  if (cab.idioma.value !== estado.idioma && document.activeElement !== cab.idioma) cab.idioma.value = estado.idioma;
}

// ----------------------------------------------------------------------------------- idioma y ajustes de aspecto
// El idioma es el del servicio (el de lo que el servidor traduce): cambiarlo se guarda en su configuración, como
// «confusb --web enable --lang». Los ajustes de aspecto (ajustes.js) son de cada navegador y no se mandan a ningún sitio.
let apariencia = null;            // lo que ofrece /api/apariencia: los idiomas y los nombres de las opciones
let aparienciaPendiente = null;

function cargarApariencia() {
  if (!aparienciaPendiente) {
    aparienciaPendiente = api("/api/apariencia").then((d) => { apariencia = d; return d; }, (e) => { aparienciaPendiente = null; throw e; });
  }
  return aparienciaPendiente;
}

function selectorIdioma() {
  const sel = h("select", { class: "idioma", title: T.idioma, "aria-label": T.idioma, disabled: true });
  const poblar = (d) => {
    sel.replaceChildren(...d.idiomas.map(([codigo, bandera, nombre]) => h("option", { value: codigo }, bandera + " " + codigo.toUpperCase() + "   " + nombre)));
    if (estado) sel.value = estado.idioma;
    if (estado) sel.disabled = !estado.acciones;
  };
  if (apariencia) poblar(apariencia); else cargarApariencia().then(poblar, () => {});
  sel.addEventListener("change", async () => {
    const antes = estado ? estado.idioma : "";
    sel.disabled = true;
    try { await api("/api/idioma", { idioma: sel.value }); location.reload(); }                  // todos los textos se piden de nuevo
    catch (e) {
      if (e.sesion) return pintarEntrada();
      sel.value = antes;
      sel.disabled = !(estado && estado.acciones);
      avisar(texto(T.error, { error: e.message }));
    }
  });
  return sel;
}

let ajustes = cargarAjustes();
let variablesDePaleta = [];       // las variables que el fondo de color liso tiene puestas ahora en <html>
let pedidoPaleta = 0;
const PALETA_GUARDADA = "confusb.paleta";

function cargarAjustes() {
  try { return limpiar(JSON.parse(localStorage.getItem(AJ.CLAVE))); } catch (e) { return limpiar(null); }
}

function guardarAjustes() {
  try { localStorage.setItem(AJ.CLAVE, JSON.stringify(ajustes)); } catch (e) { /* sin almacenamiento: valen mientras esté la página */ }
}

// Pone (o quita, con null) la paleta de un fondo de color liso: el tema que hace falta para leer sobre él y sus colores.
function ponerPaleta(p) {
  const raizHtml = document.documentElement;
  for (const n of variablesDePaleta) raizHtml.style.removeProperty(n);
  variablesDePaleta = [];
  raizHtml.classList.toggle("tema-oscuro", !!p && p.oscuro);
  raizHtml.classList.toggle("tema-claro", !!p && !p.oscuro);
  if (p) for (const [n, v] of Object.entries({ ...p.variables, "--fondo": "none" })) { raizHtml.style.setProperty(n, v); variablesDePaleta.push(n); }
  coloresCache = null;                                       // el dibujo de la actividad lee los colores de la hoja de estilos
  if (lista && lista.lienzo) lista.lienzo.dibujo.sucio = true;
}

// La paleta de un color la deduce el servidor, con la cuenta de la ventana de escritorio (color.derivar). La última se
// guarda para que la página nazca ya con ella y no cambie de color al cargar.
async function pedirPaleta(colorFondo) {
  const pedido = ++pedidoPaleta;
  try {
    const p = await api("/api/paleta?color=" + encodeURIComponent(colorFondo));
    if (pedido !== pedidoPaleta || ajustes.fondo !== "color" || ajustes.color_fondo !== colorFondo) return;
    ponerPaleta(p);
    try { localStorage.setItem(PALETA_GUARDADA, JSON.stringify({ color: colorFondo, ...p })); } catch (e) { /* no se guarda */ }
  } catch (e) { /* sin sesión todavía: se vuelve a pedir al entrar */ }
}

function aplicarAspecto() {
  const a = aspecto(ajustes), raizHtml = document.documentElement;
  for (const [n, v] of Object.entries(a.variables)) { if (v === null) raizHtml.style.removeProperty(n); else raizHtml.style.setProperty(n, v); }
  for (const [c, puesta] of Object.entries(a.clases)) raizHtml.classList.toggle(c, puesta);
  if (ajustes.fondo !== "color") { pedidoPaleta++; return ponerPaleta(null); }
  let guardada = null;
  try { guardada = JSON.parse(localStorage.getItem(PALETA_GUARDADA)); } catch (e) { /* nada guardado */ }
  if (guardada && guardada.color === ajustes.color_fondo && guardada.variables) ponerPaleta(guardada);
  pedirPaleta(ajustes.color_fondo);
}

function cambiarAjustes(cambio) {
  ajustes = limpiar({ ...ajustes, ...cambio });
  guardarAjustes();
  aplicarAspecto();
  if (vista.tipo === "lista" && estado) actualizarLista();       // las lengüetas del panel de abajo salen o no
  if (panelAjustes) panelAjustes.refrescar();                     // lo que depende de lo elegido (el desenfoque, el color del fondo)
}

function restablecerAjustes() {
  ajustes = limpiar(null);
  guardarAjustes();
  aplicarAspecto();
  if (vista.tipo === "lista" && estado) actualizarLista();
  const nuevo = pintarAjustes();
  panelAjustes.replaceWith(nuevo);
  panelAjustes = nuevo;
}

let panelAjustes = null;

function cerrarAjustes() {
  if (!panelAjustes) return;
  panelAjustes.remove();
  panelAjustes = null;
  document.removeEventListener("keydown", teclaAjustes);
  document.getElementById("boton-ajustes")?.focus();
}

function teclaAjustes(ev) { if (ev.key === "Escape") cerrarAjustes(); }

async function abrirAjustes() {
  if (panelAjustes) return cerrarAjustes();
  try { await cargarApariencia(); } catch (e) { /* sin los nombres de las opciones sale con sus claves */ }
  if (panelAjustes) return;
  panelAjustes = pintarAjustes();
  document.body.append(panelAjustes);
  document.addEventListener("keydown", teclaAjustes);
  panelAjustes.querySelector("input, select").focus();
}

// El diálogo «Settings» de la ventana, con lo que tiene sentido en una página: el aspecto de las tarjetas y del fondo.
// Lo de avisar al conectar un dispositivo, las cámaras y el propio acceso web son de la ventana (de la sesión del usuario).
function pintarAjustes() {
  const casilla = (texto_, clave, inactiva = false) => {
    const caja = h("input", { type: "checkbox", checked: ajustes[clave], onchange: () => cambiarAjustes({ [clave]: caja.checked }) });
    return h("label", { class: "casilla" + (inactiva ? " inactiva" : "") }, caja, h("span", null, texto_));
  };
  const deslizador = (texto_, clave, sufijo, inactivo = false) => {
    const [min, max] = AJ.LIMITES[clave];
    const valor = h("span", { class: "ajuste-valor" }, ajustes[clave] + sufijo);
    const campo = h("input", { type: "range", min, max, value: ajustes[clave], disabled: inactivo, "aria-label": texto_, oninput: () => {
      valor.textContent = campo.value + sufijo;
      cambiarAjustes({ [clave]: Number(campo.value) });
    } });
    return h("div", { class: "ajuste-fila deslizador" + (inactivo ? " inactiva" : "") }, h("span", null, texto_), campo, valor);
  };
  const radios = (nombre, claves, etiquetas, elegida) => claves.map((k) => {
    const r = h("input", { type: "radio", name: nombre, value: k, checked: k === elegida, onchange: () => { if (r.checked) cambiarAjustes({ [nombre]: k }); } });
    return h("label", { class: "casilla" }, r, h("span", null, etiquetas[k] || k));
  });
  const nombres = (lista_) => Object.fromEntries((lista_ || []).map(([k, t]) => [k, t]));
  const ap = apariencia || { colores: Object.keys(AJ.TITULOS).map((k) => [k, k, AJ.TITULOS[k]]), marcos: [], fondos: [] };
  const colorTitulo = h("select", { "aria-label": T.color_titulo, onchange: () => cambiarAjustes({ titulo: colorTitulo.value }) },
    ap.colores.map(([k, t]) => h("option", { value: k, selected: k === ajustes.titulo }, t)));
  const colorFondo = h("input", { type: "color", value: ajustes.color_fondo, disabled: ajustes.fondo !== "color", "aria-label": T.color_fondo,
                                  onchange: () => cambiarAjustes({ color_fondo: colorFondo.value }) });
  const desenfoque = deslizador(T.desenfoque, "cristal_desenfoque", " px", !ajustes.cristal);
  const filaColor = h("div", { class: "ajuste-fila" + (ajustes.fondo === "color" ? "" : " inactiva") }, h("span", null, T.color_fondo), colorFondo);
  const cuerpo = h("div", { class: "ajustes-cuerpo" },
    h("div", { class: "rubrica" }, T.ajustes_tarjetas.toLocaleUpperCase()),
    deslizador(T.opacidad, "opacidad", " %"),
    deslizador(T.esquinas, "esquinas", " px"),
    casilla(T.cristal, "cristal"),
    desenfoque,
    h("div", { class: "ajuste-fila" }, h("span", null, T.color_titulo), colorTitulo),
    h("div", null, T.marco),
    radios("marco", AJ.MARCOS, nombres(ap.marcos), ajustes.marco),
    casilla(T.sombra, "sombra"),
    casilla(T.pie_tarjetas, "pie"),
    casilla(T.ver_actividad, "actividad"),
    casilla(T.ver_puertos, "puertos"),
    h("div", { class: "rubrica" }, T.fondo_ventana.toLocaleUpperCase()),
    radios("fondo", AJ.FONDOS, nombres(ap.fondos), ajustes.fondo),
    filaColor);
  const panel = h("aside", { class: "ajustes", role: "dialog", "aria-label": T.ajustes },
    h("div", { class: "ajustes-cabeza" }, "🎨  " + T.ajustes),
    cuerpo,
    h("div", { class: "ajustes-pie" },
      h("button", { class: "suave", onclick: restablecerAjustes }, T.restablecer),
      h("button", { onclick: cerrarAjustes }, T.cerrar)));
  panel.refrescar = () => {              // el desenfoque solo vale con el cristal y el color solo con el fondo de color
    desenfoque.querySelector("input").disabled = !ajustes.cristal;
    desenfoque.classList.toggle("inactiva", !ajustes.cristal);
    colorFondo.disabled = ajustes.fondo !== "color";
    filaColor.classList.toggle("inactiva", ajustes.fondo !== "color");
  };
  return panel;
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
  const guardada = localStorage.getItem("confusb.panel");
  lista = { mejoras: h("div", { class: "card mejoras", hidden: true }), carril: h("div", { class: "carril", onscroll: () => actualizarFlechas() }), vacio: h("p", { class: "tenue vacio" }, T.ninguno),
            izquierda: flecha("‹", T.izquierda, -1), derecha: flecha("›", T.derecha, 1),
            pagina: guardada === null ? "actividad" : guardada, tarjetaPanel: h("div", { class: "card tarjeta-panel" }), lenguetas: new Map() };
  for (const [clave, titulo] of PAGINAS) {
    lista.lenguetas.set(clave, h("button", { class: "lengueta", onclick: () => elegirPagina(clave) }, titulo()));
  }
  new ResizeObserver(() => actualizarFlechas()).observe(lista.carril);
  raiz.replaceChildren(ventana("", cabecera(),
    h("div", { class: "cuerpo" },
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
              puerto: h("div", { class: "conectado-a", hidden: true }), firmaPuerto: null,
              hub: h("div", { class: "bloque-hub", hidden: true }), firmaHub: null, pie: h("div", { class: "mod-pie" }, T.ver_info) };
  const abrir = () => { location.hash = "#/d/" + d.ruta; };
  e.el = h("div", { class: "modcard", role: "link", tabindex: "0",
                    onclick: (ev) => { if (!ev.target.closest(".no-abrir")) abrir(); },      // el desplegable de la ubicación no abre la tarjeta
                    onkeydown: (ev) => { if (ev.key === "Enter" && ev.target === ev.currentTarget) abrir(); } },
    h("div", { class: "cab" }, e.icono, e.titulo, e.driver), e.fabricante, e.id, e.datos, e.puerto, e.hub, e.pie);
  return e;
}

function filasDe(d) {
  const f = [[T.tipo, d.clases.join(", ") || "—"]];
  if (d.capacidad) f.push([T.capacidad, tam(d.capacidad)]);
  f.push([T.puerto, d.gemelo ? d.ruta + " · " + d.gemelo : d.ruta], [T.driver, d.drivers.join(", ") || T.ninguno_driver]);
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
  const firmaHub = d.hub ? JSON.stringify([d.cuenta, d.arbol]) : "";
  if (e.firmaHub !== firmaHub) {
    e.firmaHub = firmaHub;
    e.hub.hidden = !d.hub;
    poner(e.hub, d.hub ? bloqueDeHub(d, true) : null);
  }
}

// ------------------------------------------------------------------------------------- lo que cuelga de un hub
// Una fila del árbol: el icono, el nombre y, debajo, el fabricante, el identificador y lo que ofrece. Se pulsa para abrir su detalle.
function filaArbol(n, conFunciones) {
  const abrir = () => { location.hash = "#/d/" + n.ruta; };
  return h("div", { class: "arbol-fila no-abrir", role: "link", tabindex: "0", onclick: abrir, onkeydown: (ev) => { if (ev.key === "Enter") abrir(); } },
    h("span", { class: "arbol-icono" }, n.emoji),
    h("div", { class: "arbol-texto" },
      h("div", { class: "arbol-arriba" }, h("span", { class: "arbol-nombre" }, n.titulo), n.integrado ? h("span", { class: "estado" }, T.integrado) : null),
      h("div", { class: "dim" }, (n.fabricante || T.fabricante_desconocido) + " · " + n.id),
      conFunciones || !n.integrado ? n.funciones.map((f) => h("div", { class: "dim" }, f.titulo + " · " + f.resumen)) : null));
}

// Todo lo que cuelga del hub, con sangría y una línea guía a la izquierda. `conFunciones` falso omite lo que ofrece lo que
// va dentro del hub (se cuenta aparte, en «What this hub offers»).
function arbolDe(nodos, conFunciones, sangrar) {
  return h("div", { class: sangrar ? "arbol-hijos" : "arbol" }, nodos.map((n) => [filaArbol(n, conFunciones), n.hijos.length ? arbolDe(n.hijos, conFunciones, true) : null]));
}

function bloqueDeHub(d, conFunciones) {
  return [h("div", { class: "seccion" }, T.colgado_del_hub),
          d.arbol.length ? [h("div", { class: "dim" }, d.cuenta), arbolDe(d.arbol, conFunciones, false)] : h("div", { class: "dim" }, T.hub_vacio)];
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
  const porRuta = new Map(estado.dispositivos.map((d) => [d.ruta, d]));
  const visibles = estado.tarjetas.map((r) => porRuta.get(r)).filter(Boolean);      // lo que cuelga de un hub va dentro de su tarjeta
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
  const hay = { actividad: conectados.length > 0 && ajustes.actividad, puertos: estado.puertos.hay && ajustes.puertos, registro: true };
  for (const [clave, boton] of lista.lenguetas) boton.hidden = !hay[clave];
  if (lista.pagina && !hay[lista.pagina]) { lista.tarjetaPanel.hidden = true; return; }
  lista.tarjetaPanel.hidden = !lista.pagina;
  if (lista.pagina === "actividad") alimentarLienzo(conectados);
  else if (lista.pagina === "puertos") pintarPuertos();
  else if (lista.pagina === "registro") poner(lista.eventos, estado.eventos.length ? estado.eventos.map(filaEvento) : h("span", { class: "tenue" }, "—"));
}

// ----------------------------------------------------------------------------------------------- el detalle
// La ventana de detalle del escritorio: cabecera con el nombre y «Volver» / «Copiar», tres pestañas (información, controladores
// y aplicaciones, configuración) con tarjetas en columnas, y la barra de abajo con el estado de la conexión.
let detalle = null;
const PESTANAS = [["info", () => T.informacion], ["sw", () => T.software], ["conf", () => T.configuracion]];

function dispositivoDe(ruta) { return estado && estado.dispositivos.find((x) => x.ruta === ruta); }
function vigente(ruta) { return vista.tipo === "detalle" && vista.ruta === ruta; }

// Una consulta lenta (búsquedas, sondas, configuración): se repite hasta que el servidor dice que ha terminado.
async function seguir(url, ruta, recibir) {
  while (vigente(ruta)) {
    let datos;
    try { datos = await api(url + encodeURIComponent(ruta)); }
    catch (e) { if (e.sesion) pintarEntrada(); else if (vigente(ruta)) recibir({ listo: true, error: e.message, ausente: e.estado === 404 }); return; }
    if (!vigente(ruta)) return;
    recibir(datos);
    if (datos.listo) return;
    await new Promise((r) => setTimeout(r, 1500));
  }
}

function pintarDetalle(ruta) {
  const pestanas = new Map(PESTANAS.map(([clave, nombre]) => [clave, h("button", { class: "pastilla", onclick: () => elegirPestana(clave) }, nombre())]));
  detalle = { ruta, pagina: "info", datos: null, sondeo: null, firmaArbol: null, firmaInfo: "", pestanas,
              titulo: h("div", { class: "titulo-subventana" }), baja: h("div", { class: "aviso-barra error-barra", hidden: true }, T.ya_no_esta),
              info: h("div", { class: "pagina" }), sw: h("div", { class: "masonry" }), conf: h("div", { class: "masonry" }),
              trabajo: h("div"), punto: h("span", { class: "punto conectado" }), conectado: h("span", null, T.conectado),
              izquierda: h("span"), texto: "" };
  detalle.sw.append(h("div", { class: "card cargando" }, T.buscando));
  detalle.conf.append(h("div", { class: "card cargando" }, T.comprobando_config));
  detalle.info.append(h("div", { class: "card cargando" }, "…"));
  document.body.classList.add("secundaria");
  raiz.replaceChildren(ventana("secundaria",
    h("header", { class: "cabecera" }, detalle.titulo,
      h("div", { class: "botones-cabecera" },
        h("button", { title: T.volver_ayuda, onclick: () => { location.hash = "#/"; } }, "←  " + T.volver),
        h("button", { title: T.copiar_ayuda, onclick: copiar }, "📋  " + T.copiar))),
    h("nav", { class: "pastillas" }, [...pestanas.values()]),
    h("div", { class: "cuerpo" }, h("main", { class: "contenido" }, detalle.baja, detalle.trabajo,
      detalle.info, detalle.sw, detalle.conf)),
    h("footer", { class: "barra-estado" }, h("span", { class: "barra-etiqueta" }, "USB"), detalle.izquierda,
      h("span", { class: "derecha" }, detalle.punto, " ", detalle.conectado))));
  elegirPestana("info");
  actualizarDetalle();
  cargarDetalle(ruta);
  seguir("/api/sondeo?ruta=", ruta, (d) => { if (d.error) return; detalle.sondeo = d; pintarInfo(); });
  buscarSoftware(ruta);
  buscarConfiguracion(ruta);
}

function elegirPestana(clave) {
  detalle.pagina = clave;
  for (const [k, boton] of detalle.pestanas) boton.classList.toggle("activa", k === clave);
  detalle.info.hidden = clave !== "info";
  detalle.sw.hidden = clave !== "sw";
  detalle.conf.hidden = clave !== "conf";
}

async function cargarDetalle(ruta) {
  try {
    const d = await api("/api/dispositivo?ruta=" + encodeURIComponent(ruta));
    if (!vigente(ruta)) return;
    detalle.datos = d;
    detalle.texto = d.texto;
    pintarInfo();
  } catch (e) {
    if (e.sesion) return pintarEntrada();
    if (!vigente(ruta)) return;
    if (e.estado === 404) {           // ya no está: el aviso de arriba lo dice (y si hubo datos antes, siguen a la vista)
      detalle.baja.hidden = false;
      if (!detalle.datos) { detalle.info.replaceChildren(); detalle.titulo.textContent = ruta; }
      return;
    }
    detalle.info.replaceChildren(h("div", { class: "aviso-barra error-barra" }, texto(T.error, { error: e.message })));
  }
}

// Copiar toda la información: la del propio dispositivo y, si ya han terminado, lo que dijeron las sondas.
async function copiar() {
  const contenido = detalle.sondeo && detalle.sondeo.listo && detalle.sondeo.texto ? detalle.sondeo.texto : detalle.texto;
  if (!contenido) return;
  let hecho = false;
  try { await navigator.clipboard.writeText(contenido); hecho = true; } catch (e) { /* sin permiso o sin HTTPS: se prueba el otro modo */ }
  if (!hecho) {
    const area = h("textarea", { class: "oculto", "aria-hidden": "true" });
    area.value = contenido;
    document.body.append(area);
    area.select();
    try { hecho = document.execCommand("copy"); } catch (e) { hecho = false; }
    area.remove();
  }
  avisar(hecho ? T.copiado : texto(T.error, { error: "clipboard" }));
}

function avisar(mensaje) {
  document.querySelector(".aviso-flotante")?.remove();
  const a = h("div", { class: "aviso-flotante", role: "status" }, mensaje);
  document.body.append(a);
  setTimeout(() => a.remove(), 2600);
}

// ---- piezas comunes
function tarjetaD(titulo, subtitulo, ...contenido) {
  return h("div", { class: "card detalle-card" }, titulo ? h("div", { class: "seccion" }, titulo) : null, subtitulo ? h("div", { class: "dim" }, subtitulo) : null, contenido);
}

// etiqueta a la izquierda, valor (en monoespaciada, seleccionable) a la derecha
function datosDe(filas) {
  return h("div", { class: "lista-datos" }, filas.map(([k, v]) => h("div", { class: "dato" }, h("span", { class: "dato-k" }, k), h("span", { class: "dato-v" }, v))));
}

function insignia(texto, nivel) { return h("span", { class: "estado " + (nivel || "") }, texto); }

function desplegable(titulo, contenido) {
  return h("details", null, h("summary", null, titulo), h("pre", { class: "bruto" }, contenido));
}

// ---- «Information»
function pintarInfo() {
  const d = detalle.datos;
  if (!d) return;
  const dev = dispositivoDe(detalle.ruta), so = detalle.sondeo;
  const cabeza = h("div", { class: "card cab-info" }, h("span", { class: "mod-icon grande" }, d.emoji),
    h("div", { class: "cab-texto" }, h("div", { class: "mod-name" }, d.titulo),
      h("div", { class: "dim" }, (d.fabricante || T.fabricante_desconocido) + " · USB ID " + d.id),
      d.capacidad ? h("div", { class: "dim" }, T.capacidad + ": " + tam(d.capacidad)) : null,
      so && so.resumen ? h("div", { class: "dim" }, so.resumen) : null));
  const tarjetas = [];
  if (d.puede_tardar && !(so && so.listo)) tarjetas.push(h("div", { class: "card cargando" }, T.leyendo_mas));
  if (so && so.consejos && so.consejos.length) tarjetas.push(tarjetaD(T.consejos, "", so.consejos.map((c) => h("div", { class: "dim" }, c))));
  for (const sec of (so && so.secciones) || []) tarjetas.push(tarjetaD(sec.titulo, "", datosDe(sec.filas)));
  if (d.funciones.length) {
    tarjetas.push(tarjetaD(d.hub ? T.que_ofrece_hub : T.que_ofrece, "", h("div", { class: "cajas" }, d.funciones.map((f) =>
      h("div", { class: "caja" }, h("div", { class: "arriba" }, h("span", { class: "mod-name" }, f.titulo), f.estado ? insignia(f.estado, f.nivel) : null),
        h("div", { class: "dim" }, f.resumen), f.filas.length ? datosDe(f.filas) : null)))));
  }
  if (d.hub && dev) tarjetas.push(h("div", { class: "card detalle-card" }, bloqueDeHub(dev, !d.funciones.length)));         // si hay tarjeta de funciones, ahí están
  for (const sec of d.secciones) if (sec.filas.length) tarjetas.push(tarjetaD(sec.titulo, "", datosDe(sec.filas)));
  if (d.interfaces.length) {
    tarjetas.push(tarjetaD(T.interfaces, T.interfaces_ayuda, d.interfaces.map((i) => [
      h("div", { class: "rubrica" }, texto(T.interfaz_n, { number: i.numero, label: i.etiqueta }).toLocaleUpperCase()),
      datosDe([[T.clase, i.clase], [T.subclase_protocolo, i.subclase_protocolo], [T.driver_enlazado, i.controlador || T.ninguno_driver],
               [T.modulos, i.modulos.join(", ") || T.no_hay], ["Modalias", i.modalias || "—"], ...i.endpoints.map((e) => ["Endpoint", e])])])));
  }
  if (d.nodos.length) tarjetas.push(tarjetaD(T.nodos, "", datosDe(d.nodos.map(([sub, nodo]) => [nodo, sub]))));
  const props = Object.entries(d.propiedades);
  const crudos = [desplegable(texto(T.propiedades_udev, { n: props.length }), props.map(([k, v]) => k + "=" + v).join("\n"))];
  if (d.lsusb) crudos.push(desplegable(T.lsusb, d.lsusb));
  for (const c of (so && so.crudos) || []) crudos.push(desplegable(c.titulo, c.texto));
  tarjetas.push(tarjetaD(T.crudos, "", crudos));

  // sin cambios no se toca nada (se cerrarían los desplegables que el usuario haya abierto)
  const firma = JSON.stringify([d, so, dev && d.hub ? [dev.cuenta, dev.arbol] : null]);
  if (firma === detalle.firmaInfo) return;
  detalle.firmaInfo = firma;
  const abiertos = new Set([...detalle.info.querySelectorAll("details[open] summary")].map((x) => x.textContent));
  poner(detalle.info, cabeza, h("div", { class: "masonry" }, tarjetas));
  for (const x of detalle.info.querySelectorAll("details")) if (abiertos.has(x.firstChild.textContent)) x.open = true;
  detalle.titulo.textContent = d.titulo + "  ·  " + d.id;
  detalle.izquierda.textContent = d.id + " · " + (d.fabricante || T.fabricante_desconocido);
}

function actualizarDetalle() {
  if (!estado || vista.tipo !== "detalle" || !detalle) return;
  actualizarCabecera();
  const d = dispositivoDe(detalle.ruta);
  detalle.baja.hidden = !!d;
  detalle.punto.className = "punto " + (d ? "conectado" : "desconectado");
  detalle.conectado.textContent = d ? T.conectado : T.desconectado;
  if (!d) return;
  if (!detalle.izquierda.textContent) detalle.izquierda.textContent = d.id + " · " + (d.fabricante || T.fabricante_desconocido);
  if (!detalle.titulo.textContent) detalle.titulo.textContent = d.titulo + "  ·  " + d.id;
  if (d.hub) {         // se ha enchufado o desenchufado algo en el hub: se vuelve a leer lo que ofrece por dentro
    const firma = JSON.stringify(d.arbol);
    if (detalle.firmaArbol !== null && firma !== detalle.firmaArbol) cargarDetalle(detalle.ruta);
    detalle.firmaArbol = firma;
  }
  pintarInfo();
}

// ---- «Drivers and applications» y «Configuration»: grupos de elementos con sus acciones
function grupoSoftware(g) {
  return tarjetaD(g.titulo, g.subtitulo, g.items.map((it) => h("div", { class: "caja" },
    h("div", { class: "arriba" }, h("span", { class: "mod-name" }, it.titulo), it.estado ? insignia(it.estado, it.nivel) : null),
    it.desc ? h("div", { class: "dim desc" }, it.desc) : null,
    it.acciones.length ? h("div", { class: "botones" }, it.acciones.map((a) => botonAccion(a))) : null)));
}

function buscarSoftware(ruta) {
  return seguir("/api/software?ruta=", ruta, (datos) => {
    if (datos.error) return poner(detalle.sw, datos.ausente ? null : h("div", { class: "aviso-barra error-barra" }, texto(T.error, { error: datos.error })));
    poner(detalle.sw, datos.grupos.map(grupoSoftware), datos.listo ? null : h("div", { class: "card cargando" }, T.buscando));
  });
}

function buscarConfiguracion(ruta) {
  return seguir("/api/configuracion?ruta=", ruta, (c) => {
    if (!c.listo) return;
    if (c.error) return poner(detalle.conf, c.ausente ? null : h("div", { class: "aviso-barra error-barra" }, texto(T.error, { error: c.error })));
    poner(detalle.conf,
      h("div", { class: "card detalle-card" }, h("div", { class: "arriba" }, h("span", { class: "seccion" }, T.se_puede_configurar), insignia(c.nivel_texto, c.nivel_estado)),
        c.razones.map((r) => h("div", { class: "dim" }, "• " + r))),
      c.grupos.map(grupoSoftware));
  });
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
  detalle.trabajo.replaceChildren(h("div", { class: "card salida-orden" }, h("div", null, titulo, " ", h("span", { class: "tenue pequeno" }, T.salida)), salida));
  const ruta = vista.ruta;
  try {
    const { trabajo } = await api("/api/accion", { ruta, id: a.id });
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
  if (vigente(ruta)) { buscarSoftware(ruta); buscarConfiguracion(ruta); }       // lo que se ve (instalado o no) ha podido cambiar
}

// ------------------------------------------------------------------------------------------------- el ciclo
function enrutar() {
  const m = /^#\/d\/(.+)$/.exec(location.hash);
  const ruta = m ? decodeURIComponent(m[1]) : null;
  document.body.classList.remove("secundaria");          // el detalle, como las ventanas secundarias del escritorio, lleva fondo liso
  if (ruta) { vista = { tipo: "detalle", ruta }; pintarDetalle(ruta); }
  else { vista = { tipo: "lista" }; pintarLista(); }
}

async function refrescar() {
  clearTimeout(temporizador);
  try {
    estado = await api("/api/estado");
    fallos = 0;
    if (idiomaDePagina && estado.idioma !== idiomaDePagina) return location.reload();     // lo cambió otra pestaña u otro navegador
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
  idiomaDePagina = estado.idioma;
  aplicarAspecto();                 // con un fondo de color, ya hay sesión para pedir su paleta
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

aplicarAspecto();                    // lo guardado en este navegador, antes de dibujar nada
iniciar();
