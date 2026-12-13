# SPDX-License-Identifier: GPL-3.0-or-later
"""Busca drivers y aplicaciones para un dispositivo USB.

Fuentes (de más rápida a más lenta; cada grupo se emite en cuanto está listo):
  1. Estado del driver del kernel (sysfs/modules.alias)
  2. Aplicaciones relacionadas: las instaladas que sirven para lo que ES el dispositivo (aplicaciones.py) y, si no hay
     ninguna, las que ofrece «Software». Nunca por las palabras del nombre del dispositivo.
  3. Conocimiento integrado por clase USB y fabricante (kb.py)
  4. Firmware gestionado por fwupd
  5. Enlaces web (búsqueda del fabricante, linux-hardware.org)

No se envía nada a Internet salvo que el usuario pulse un enlace.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import urllib.parse
from dataclasses import dataclass, field
from typing import Callable

from . import aplicaciones, jerarquia, kb, paquetes, sandbox
from .i18n import N_, _
from .usbinfo import CLASS_NAMES, ENV, DeviceInfo, run


@dataclass
class Action:
    label: str
    kind: str                     # pkg (paquetes de la distribución) | flatpak | launch | terminal | capture | url
    payload: list[str] | str
    enabled: bool = True
    tooltip: str = ""


@dataclass
class Item:
    title: str
    desc: str = ""
    status: str = ""              # texto corto a la derecha (p. ej. "Instalado")
    actions: list[Action] = field(default_factory=list)


@dataclass
class Group:
    title: str
    items: list[Item]
    subtitle: str = ""


# Los estados se identifican por su texto fuente (inglés) y se traducen al mostrarlos
STATUS_CLASS = {
    "ok": {N_("Installed"), N_("Active driver"), N_("User space"), N_("OK"), N_("Supported"), N_("Has driver"),
           N_("Configurable")},
    "aviso": {N_("Needs installing"), N_("Not bound"), N_("Maybe configurable"), N_("Could not check")},
    "error": {N_("No driver"), N_("Not in the repositories"), N_("Problem")},
}


def nivel_estado(estado: str) -> str:
    """«ok», «aviso» o «error» según el estado (el texto fuente en inglés); «» si no es ninguno."""
    return next((nivel for nivel, estados in STATUS_CLASS.items() if estado in estados), "")


# ------------------------------------------------------------------ utilidades

def pkg_states(pkgs: list[str]) -> dict[str, str]:
    """installed | available | missing de los paquetes de esta distribución que corresponden a esos paquetes de kb.py
    (que usa nombres de Debian). La clave es el nombre en esta distribución, el que sale en `paquetes.nativos`."""
    return paquetes.estados(sorted({n for p in pkgs for n in paquetes.nativos(p)}))


def terminal_cmd() -> list[str] | None:
    for t, args in (("gnome-terminal", ["--"]), ("kgx", ["-e"]), ("konsole", ["-e"]),
                    ("xfce4-terminal", ["-x"]), ("x-terminal-emulator", ["-e"]), ("xterm", ["-e"])):
        if shutil.which(t):
            return [t, *args]
    return None


def pkg_version(pkg: str) -> str:
    return paquetes.version(pkg)


SIN_SANDBOX = N_("Not available inside the Flatpak sandbox.")


def adaptar_al_sandbox(act: Action) -> Action:
    """Lo que una acción puede hacer dentro de un sandbox de Flatpak: no puede lanzar programas del sistema ni instalar
    paquetes (se ven desactivadas, con la razón) y para instalar una aplicación de Flatpak enseña su página en Flathub."""
    if not sandbox.en_flatpak():
        return act
    if act.kind in ("launch", "terminal", "capture", "pkg"):
        return Action(act.label, act.kind, act.payload, enabled=False, tooltip=_(SIN_SANDBOX))
    if act.kind == "flatpak" and isinstance(act.payload, str):
        return Action(_("View {id} on Flathub").format(id=act.payload), "url", "https://flathub.org/apps/" + act.payload)
    return act


def flatpaks_instalados() -> set[str]:
    if sandbox.en_flatpak():              # sin la orden «flatpak»: las aplicaciones exportadas son las instaladas
        return {f[:-8] for c in sandbox.exports_de_flatpak() for f in os.listdir(os.path.join(c, "applications"))
                if f.endswith(".desktop")}
    if not shutil.which("flatpak"):
        return set()
    return set(run(["flatpak", "list", "--app", "--columns=application"], timeout=10).split())


def detectar_externa(ext: dict, states: dict[str, str]) -> tuple[bool, str]:
    """¿Está instalada una aplicación que no viene de los repositorios ni de Flatpak? (por paquete o por comando)."""
    for p in (n for q in ext.get("paquetes", []) for n in paquetes.nativos(q)):
        if states.get(p) == "installed":
            return True, pkg_version(p)
    if any(shutil.which(c) for c in ext.get("comandos", [])):
        return True, ""
    return False, ""


def make_item_from_kb(entry: dict, states: dict[str, str], flatpaks: set[str] | frozenset = frozenset()) -> Item:
    """Elemento ofrecido: siempre dice si ya está instalado y solo ofrece instalar lo que falta.
    El estado (item.status) es el texto fuente en inglés: la interfaz lo clasifica y lo traduce."""
    # Sin gestor de paquetes que se reconozca no se sabe nada de paquetes: ni se dice que falten ni se ofrece instalarlos
    pkgs = [n for p in entry.get("packages", []) for n in paquetes.nativos(p)] if paquetes.gestor_actual() else []
    instalados = [p for p in pkgs if states.get(p) == "installed"]
    missing = [p for p in pkgs if states.get(p) == "available"]
    unavailable = [p for p in pkgs if states.get(p) == "missing"]
    desc = _(entry["desc"]).format(**entry["desc_args"]) if entry.get("desc_args") else _(entry.get("desc", ""))
    item = Item(_(entry["title"]), desc)
    notas: list[str] = []
    falta = bool(missing)

    if pkgs:
        notas.append(_("Packages: {list}").format(list=", ".join(pkgs)))
        if instalados and (missing or unavailable):
            notas.append(_("Already installed: {list}").format(list=", ".join(instalados)))
        if unavailable:
            notas.append(_("Not in the repositories: {list}").format(list=", ".join(unavailable)))
        if missing and paquetes.se_puede_instalar():
            item.actions.append(Action(_("Install {packages}").format(packages=", ".join(missing)), "pkg", missing))

    ext = entry.get("externa")
    if ext and sandbox.en_flatpak():
        # No se puede saber si está instalada (sus órdenes no se ven desde el sandbox): solo se ofrece su descarga
        item.actions.append(Action(_("Download {name}").format(name=ext["nombre"]), "url", ext["url"]))
    elif ext:
        puesta, version = detectar_externa(ext, states)
        if puesta:
            notas.append(_("The application is already installed on your computer (version {version}).").format(version=version)
                         if version else _("The application is already installed on your computer."))
            if ext.get("lanzar"):
                exe = ext["lanzar"][0]
                item.actions.append(Action(_("Open {name}").format(name=ext["nombre"]), "launch", ext["lanzar"],
                                           enabled=shutil.which(exe) is not None,
                                           tooltip="" if shutil.which(exe) else _("«{exe}» not found").format(exe=exe)))
        else:
            falta = True
            notas.append(_("It is not installed."))
            item.actions.append(Action(_("Download {name}").format(name=ext["nombre"]), "url", ext["url"]))

    fp = entry.get("flatpak")
    if fp:
        if fp in flatpaks:
            notas.append(_("Already installed as a Flatpak ({id}).").format(id=fp))
            item.actions.append(Action(_("Open (Flatpak)"), "launch", ["flatpak", "run", fp]))
        else:
            falta = True
            item.actions.append(Action(_("Install Flatpak {id}").format(id=fp), "flatpak", fp))

    if falta:
        item.status = "Needs installing"
    elif unavailable:
        item.status = "Not in the repositories"
    elif (pkgs or fp) or (ext and not sandbox.en_flatpak()):
        item.status = "Installed"
    if item.status == "Installed" and pkgs and not ext and not fp:
        notas.append(_("Already installed on your computer."))
    item.desc = "\n".join([item.desc, *notas]).strip()

    for app in entry.get("apps", []):
        exe = app["cmd"][0]
        ok = shutil.which(exe) is not None
        necesario = app.get("needs", exe)
        tip = "" if ok else _("Install «{name}» first").format(name=(paquetes.nativos(necesario) or [necesario])[0])
        kind = "capture" if app.get("capture") else ("terminal" if app.get("terminal") else "launch")
        item.actions.append(Action(_(app["label"]), kind, app["cmd"], enabled=ok, tooltip=tip))
    return item


# -------------------------------------------------------------------- grupos

def kernel_group(info: DeviceInfo, subtitulo: str = "") -> Group:
    items: list[Item] = []
    if info.is_hub:
        items.append(Item(_("USB hub"), _("Managed by the kernel's «hub» driver."), "OK"))
    for i in info.interfaces:
        cname = _(CLASS_NAMES[i.cls]) if i.cls in CLASS_NAMES else "?"
        label = _("Interface {number} · {label}").format(number=i.number, label=i.label or cname)
        mods = ", ".join(i.modules) if i.modules else _("none found")
        if i.driver:
            items.append(Item(label, _("Driver: {driver}").format(driver=i.driver) + "\n"
                              + _("Candidate modules: {modules}").format(modules=mods), "Active driver"))
        elif i.cls == 0x0B:
            items.append(Item(label, _("Normal: CCID smart card readers do not use a kernel driver; they are "
                                       "managed by the pcscd daemon (user space) with libccid."), "User space"))
        elif i.modules:
            items.append(Item(label, _("No driver bound, but there are candidate modules: {modules}.").format(modules=mods)
                              + "\n" + _("Try: sudo modprobe <module>"), "Not bound"))
        else:
            items.append(Item(label, _("The kernel has no module for this interface.") + "\n"
                              + _("It probably needs user-space software (see below) or an external driver."), "No driver"))
    if not items:
        items.append(Item(_("No interfaces"), _("The device's interfaces could not be read.")))
    return Group(_("Kernel driver status"), items, subtitle=subtitulo)


def kb_groups(info: DeviceInfo) -> list[Group]:
    entries: list[tuple[str, dict]] = []
    for cls in sorted(info.classes):
        nombre = _(CLASS_NAMES[cls]) if cls in CLASS_NAMES else str(cls)
        for e in kb.CLASS_KB.get(cls, []):
            entries.append((_("Recommended for the «{name}» class").format(name=nombre), e))
    for e in kb.VENDOR_KB.get(info.vid, []):
        entries.append((_("Recommended for the manufacturer ({vid})").format(vid=info.vid), e))
    if not entries:
        return []
    all_pkgs = sorted({p for _t, e in entries for p in (*e.get("packages", []), *e.get("externa", {}).get("paquetes", []))})
    states = pkg_states(all_pkgs)
    flatpaks = flatpaks_instalados() if any(e.get("flatpak") for _t, e in entries) else set()
    groups: dict[str, list[Item]] = {}
    for title, e in entries:
        groups.setdefault(title, []).append(make_item_from_kb(e, states, flatpaks))
    return [Group(t, items) for t, items in groups.items()]


def aplicaciones_group(info: DeviceInfo, entradas: dict[str, aplicaciones.Entrada] | None = None) -> Group | None:
    """«Aplicaciones relacionadas»: las instaladas que sirven para este dispositivo (una cámara web, un lector de
    tarjetas…). Si no hay ninguna, las más adecuadas que ofrece «Software», o al menos un acceso a su búsqueda. Si no se
    sabe qué es el dispositivo, nada: no se enseña una aplicación por enseñar alguna."""
    perfiles = aplicaciones.perfiles_de(info)
    if not perfiles:
        return None
    entradas = entradas if entradas is not None else aplicaciones.instaladas()
    encontradas: dict[str, aplicaciones.Entrada] = {}
    for p in perfiles:
        for e in aplicaciones.relacionadas(kb.APLICACIONES[p], entradas, info.vid):
            encontradas.setdefault(e.id, e)
    if encontradas:
        items = []
        for e in encontradas.values():
            orden = aplicaciones.abrir_entrada(e)
            items.append(Item(e.nombre, e.comentario, "Installed",
                              [Action(_("Open"), "launch", orden, enabled=orden is not None)] if orden else []))
        return Group(_("Related applications"), items)

    # ninguna instalada: a «Software», a buscar la que de verdad corresponde
    items = []
    for p in perfiles:
        for c in aplicaciones.sugerencias(kb.APLICACIONES[p], info.vid, entradas):
            orden = aplicaciones.abrir_ficha(c.id)
            if orden and c.id not in {i.title for i in items}:
                items.append(Item(c.nombre, c.resumen, "", [Action(_("Show in Software"), "launch", orden)]))
    consultas = [kb.APLICACIONES[p]["buscar"] for p in perfiles if kb.APLICACIONES[p].get("buscar")
                 and kb.APLICACIONES[p].get("sugerir", True)]
    orden = aplicaciones.abrir_busqueda(consultas[0]) if consultas else None
    if orden:
        items.append(Item("Software", _("Search: «{query}»").format(query=consultas[0]), "",
                          [Action(_("Search in Software"), "launch", orden)]))
    if not items:
        return None
    return Group(_("Related applications"), items,
                 subtitle=_("No installed application is meant for this device. Suggestions from Software:") if len(items) > 1
                 else _("No installed application is meant for this device."))


def fwupd_group(info: DeviceInfo) -> Group | None:
    """Si fwupd conoce el dispositivo (o, en un hub, algo de lo que lleva dentro: las bases de conexión se actualizan así)."""
    if not shutil.which("fwupdmgr") or not info.vid:
        return None
    candidatos = [info, *jerarquia.integrados(info)] if info.is_hub else [info]
    out = run(["fwupdmgr", "get-devices", "--json"], timeout=25).upper()
    if not any(f"VID_{c.vid.upper()}&PID_{c.pid.upper()}" in out for c in candidatos if c.vid):
        return None
    return Group("Firmware (fwupd)", [Item(
        _("fwupd recognizes this device"),
        _("Official firmware updates from the manufacturer (LVFS) can be checked and applied."),
        "Supported",
        [Action(_("Check for updates"), "capture", ["fwupdmgr", "get-updates", "--no-unreported-check"])],
    )])


def web_group(info: DeviceInfo) -> Group:
    name = f"{info.vendor} {info.product}".strip() or info.usb_id
    q = lambda s: urllib.parse.quote_plus(s)
    consulta1 = f"{name} linux driver download"
    consulta2 = f"{info.vendor} support downloads"
    return Group(_("Manufacturer website and databases"), [
        Item(_("Search for the manufacturer's official driver"), _("Search: «{query}»").format(query=consulta1), "",
             [Action(_("Open search"), "url", "https://duckduckgo.com/?q=" + q(consulta1))]),
        Item(_("Official site / support"), _("Search: «{query}»").format(query=consulta2), "",
             [Action(_("Open search"), "url", "https://duckduckgo.com/?q=" + q(consulta2))]),
        Item("Linux Hardware Database",
             _("Probes from other users with this same device and the driver they used."), "",
             [Action(_("Open"), "url", f"https://linux-hardware.org/?id=usb:{info.vid}-{info.pid}")]),
        Item(_("USB ID database"), _("Page for ID {id}.").format(id=info.usb_id), "",
             [Action(_("Open"), "url", f"https://devicehunt.com/view/type/usb/vendor/{info.vid.upper()}/device/{info.pid.upper()}")]),
        *_class_links(info),
    ])


def _class_links(info: DeviceInfo) -> list[Item]:
    if 0x0B in info.classes:
        return [
            Item(_("DNIe: official portal"), _("Drivers, PKCS#11 module and guides for the Spanish electronic ID card."),
                 "", [Action(_("Open the DNIe portal"), "url", "https://www.dnielectronico.es/")]),
        ]
    return []


# ----------------------------------------------------------------------- API

def resolve(info: DeviceInfo, emit: Callable[[Group], None]) -> None:
    """Calcula los grupos y llama a emit(group) a medida que están listos (hilo de trabajo). En un hub se añaden los de
    lo que lleva dentro (una base de conexión): su Ethernet, su adaptador de vídeo… son los que necesitan controlador."""
    integrados = jerarquia.integrados(info) if info.is_hub else []

    def de_hijo(g: Group, hijo: DeviceInfo) -> Group:
        g.subtitle = _("Built into the hub: {name}").format(name=hijo.title)
        return g

    emit(kernel_group(info))
    for hijo in integrados:
        emit(de_hijo(kernel_group(hijo), hijo))
    try:
        g = aplicaciones_group(info)
    except Exception as e:  # una fuente fallida no debe tumbar las demás
        g = Group(_("Search error"), [Item(_("Error while querying"), str(e))])
    if g:
        emit(g)
    for g in kb_groups(info):
        emit(g)
    for hijo in integrados:
        for g in kb_groups(hijo):
            emit(de_hijo(g, hijo))
    try:
        g = fwupd_group(info)
    except Exception as e:
        g = Group(_("Search error"), [Item(_("Error while querying"), str(e))])
    if g:
        emit(g)
    emit(web_group(info))
