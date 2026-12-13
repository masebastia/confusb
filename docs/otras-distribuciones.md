# confusb en otras distribuciones

El programa es uno solo, con el mismo código en todas partes: lo único que cambia es cómo se empaqueta y qué
gestor de paquetes usa para instalar lo que sugiere (`confusb/paquetes.py`: apt, dnf, pacman o zypper). Hay tres
formatos de paquete, cada uno con los mismos tres paquetes que en Debian (**`confusb-common`**, sin GTK; **`confusb`**,
la aplicación de escritorio; **`confusb-web`**, el acceso web para servidores), y además un Flatpak (que es una sola
aplicación y funciona con menos permisos, ver más abajo):

| Formato | Archivo | Distribuciones |
| --- | --- | --- |
| `.deb` | `debian/` (ver [debian.md](debian.md)) | Debian, Ubuntu y derivadas |
| `.rpm` | `packaging/rpm/confusb.spec` | Fedora, openSUSE (y derivadas de RPM) |
| Arch | `packaging/arch/PKGBUILD` y `confusb-web.install` | Arch Linux y derivadas |
| Flatpak | `packaging/flatpak/es.masebastia.confusb.yml` | cualquiera con Flatpak (con menos funciones: ver [Flatpak](#flatpak)) |

Todo sale de **un único conjunto de archivos**: los módulos de `confusb/` (qué módulo va a qué paquete lo dicen
`debian/*.install`, las listas del spec y las del PKGBUILD, y `tests/test_empaquetado.py` vigila que sean idénticas), y
la página de manual, las dos unidades de systemd, los `.desktop` y el metainfo de `data/` (`debian/` enlaza a las
unidades). Lo que usa el spec o el PKGBUILD tiene que estar en el tarball, y `debian/` no está (`export-ignore`): por
eso esos archivos viven en `data/`.

## Qué está probado y qué no

Probado en contenedores (`systemd-nspawn`, sistemas de archivos limpios de las imágenes oficiales de Fedora 45,
openSUSE Tumbleweed y Arch Linux; fecha: 13-dic-2026), con los paquetes de esta carpeta:

- Compilan desde el tarball y pasan las 583 pruebas (`%check` / `check()`), `desktop-file-validate` y
  `appstreamcli validate`.
- `rpmlint` (Fedora y openSUSE) y `namcap` (Arch) sin errores que no estén explicados abajo.
- Se instalan en un sistema recién descargado **solo con lo que declaran** (dependencias de los repositorios) y
  funcionan: `confusb --version`, `--list`, las traducciones, la página de manual, la ventana (con una pantalla
  virtual, Broadway) y las unidades de systemd (con el contenedor arrancado: el servicio web arranca y no abre
  ningún puerto en reposo).
- `rpm -V` y `pacman -Qkk` limpios.

**No está probado**: un escritorio real de ninguna de las tres (los contenedores comparten el núcleo y la red del
anfitrión, así que `confusb --list` muestra los dispositivos del anfitrión pero no hay un GNOME en marcha, ni
portal, ni sesión de usuario con su servicio), distribuciones inmutables (Silverblue, Kinoite…: `confusb` no
ofrece instalar nada allí), otras versiones de esas distribuciones ni derivadas (Manjaro, Mageia…).

## Construir

El paquete se construye desde el tarball de la etiqueta (`https://github.com/masebastia/confusb/archive/refs/tags/vX.Y.Z.tar.gz`).
**Los archivos de `packaging/` y `data/confusb*` solo están en las etiquetas desde la 0.2.16**; la 0.2.15 no los trae.

    # Fedora, openSUSE: rpm-build (y en Fedora rpmdevtools); BuildRequires con «dnf builddep» o «zypper install»
    git archive --prefix=confusb-X.Y.Z/ -o ~/rpmbuild/SOURCES/confusb-X.Y.Z.tar.gz vX.Y.Z
    rpmbuild -ba packaging/rpm/confusb.spec

    # Arch: en una carpeta vacía con PKGBUILD y confusb-web.install; makepkg no funciona como root
    updpkgsums && makepkg -s

En openSUSE, `rpmbuild` usa `/usr/src/packages` si no se le dice otra cosa: `--define "_topdir $HOME/rpmbuild"`.

### Al publicar una versión

Las pruebas obligan a ello: `Version:` del spec y su primera línea de `%changelog`, `pkgver` del PKGBUILD y la
versión de `confusb/__init__.py` tienen que coincidir (el changelog de Debian se actualiza aparte), y el `sha256sums`
del PKGBUILD (`SKIP` mientras no hay publicación) se rellena con `updpkgsums`. Los paquetes nuevos (`.rpm`, `.pkg.tar.zst`) no se
publican en ningún repositorio todavía: la AUR y un COPR/OBS son decisiones aparte.

## Particularidades de cada formato

- **Fedora**: no genera dependencias `typelib()`, así que el paquete pide los paquetes (`gtk4`, `libadwaita`,
  `libgudev`, `graphene`). `rpmlint` lo marca (`explicit-lib-dependency`): es a propósito.
- **openSUSE**: las macros `%pyproject_*` construyen para cada «sabor» de Python (en Tumbleweed hay dos), así que el
  spec llama a `pip` con el Python del sistema; el bytecode se compila con `unchecked-hash` porque RPM cambia la
  fecha de los `.py` al final. Pide `glycin-loaders` (GTK 4.20 dibuja los SVG, el fondo y el logo con él) y usa las
  macros `%service_*`. Su `find-lang.sh` **elimina las traducciones de los idiomas que su paquete `filesystem` no
  conoce** (montenegrino, luxemburgués y maltés): en esos tres idiomas la ventana sale en inglés.
- **Arch**: sin scripts de instalación para las unidades; el paquete trae los enlaces de activación
  (`graphical-session.target.wants/confusb.service` y `multi-user.target.wants/confusb-web.service`), que es lo que
  hacen allí los demás paquetes. Con ellos el servicio de usuario y el web arrancan solos, aunque `systemctl
  is-enabled` diga «disabled» (solo mira `/etc`). El servicio web no arranca en la instalación, sino en el siguiente
  inicio (`systemctl start confusb-web.service` para antes); en Debian, Fedora y openSUSE sí arranca al instalarlo.
  El instalador de Python escribe en el *shebang* el intérprete con que se ejecuta: por eso se llama por su ruta
  (`/usr/bin/python`, no el `python` que resuelva el `PATH`).
- Desinstalar no borra `/etc/confusb` ni `/var/lib/confusb` (en Debian lo hace `purge`; no hay equivalente).
- Ni el spec ni el PKGBUILD llevan correo en el nombre del mantenedor ni en el `%changelog`: solo «Marcos Sebastiá».

## Flatpak

Es un **sandbox sin salidas al sistema**: el único tipo de Flatpak que Flathub aceptaría. confusb lee el hardware y
enseña lo que encuentra, pero no puede instalar paquetes de la distribución, ni lanzar programas del sistema, ni
reabrirse como administrador, ni ofrecer el acceso web para servidores (esos tres paquetes y las unidades de systemd no
tienen sentido dentro de un sandbox, y el Flatpak solo lleva la aplicación de escritorio y su servicio de avisos).

**Construir** (con `org.flatpak.Builder` y `org.gnome.Sdk//51` instalados; la carpeta de trabajo de `flatpak-builder`
tiene que estar en el mismo sistema de archivos que la de destino, así que no sirve `/tmp`):

    mkdir -p ~/.cache/confusb-flatpak && cd ~/.cache/confusb-flatpak
    flatpak run org.flatpak.Builder --user --install --force-clean build /ruta/a/confusb/packaging/flatpak/es.masebastia.confusb.yml

El manifiesto compila `usbutils` 020 (para `lsusb`) y construye confusb desde la carpeta de trabajo; para publicar hay
que cambiar esa fuente (`type: dir`) por el tarball de la etiqueta con su `sha256`. Tiene **el mismo identificador que
el `.deb`** (`es.masebastia.confusb`): instalar los dos a la vez hace que se pisen el `.desktop` y el icono.

**Permisos y para qué:**

| Permiso | Para qué |
| --- | --- |
| `--socket=wayland`, `--socket=fallback-x11`, `--share=ipc` | la ventana |
| `--device=all` | `/dev/video*` (la comprobación de la cámara) y `/dev/bus/usb` (la salida completa de `lsusb -v`) |
| `--filesystem=/run/udev:ro` | lo que udev ha averiguado de cada dispositivo (fabricante, modelo, serie…) |
| `--filesystem=host-os:ro` | `/usr` del sistema: los alias de módulos del núcleo y los `.desktop` de las aplicaciones instaladas |
| `--filesystem=/var/lib/flatpak/exports/share:ro` y `xdg-data/flatpak/exports/share:ro` | los Flatpak ya instalados |

Sin red, sin acceso al directorio personal y sin acceso al bus del sistema.

**Qué funciona igual**: la lista de dispositivos y su detalle completo (descriptores, sysfs, udev, controlador y
módulos candidatos, almacenamiento, actividad, puertos y su ubicación), la comprobación de la cámara hasta donde el
sandbox deja verla, las traducciones y los ajustes. **Qué cambia**:

- Como no hay `udevadm` ni `modprobe`, confusb lee la base de datos de udev (`/run/udev/data`) y los alias de módulos
  (`modules.alias`) directamente; el resultado es el mismo que el de esas órdenes (hay pruebas que lo comparan).
- Sin acceso a la red del anfitrión, no llegan los eventos de udev: el servicio **consulta `/sys/bus/usb/devices` cada
  2 segundos** para detectar conexiones y desconexiones (`confusb/vigilante.py`).
- El servicio se mantiene y se arranca con la sesión pidiéndolo al portal *Background*
  (`org.freedesktop.portal.Background`); la primera vez, el escritorio pregunta si se permite.
- Los botones que lanzan o instalan algo del sistema (abrir una aplicación, instalar un paquete, «Reabrir como
  administrador») salen desactivados con una explicación; los enlaces web sí funcionan (por el portal). De las
  aplicaciones de Flatpak se ofrece la ficha en Flathub, no instalarlas.
- `lsusb -v` funciona, pero **sin los nombres de fabricante, producto ni clase** (`[unknown]`): `usbutils` los saca de
  la base de datos `hwdb` de udev y el runtime no la trae. La interfaz de confusb sí los tiene (los lee de `usb.ids`).
- Falta la sección «Atributos de udev» (`udevadm info -a`), la lectura por `adb` de los datos de un teléfono Android y
  el almacenamiento MTP de los teléfonos (GVfs no se ve desde el sandbox).
- **Almacenamiento**: el sandbox no ve los montajes del sistema, así que de cada unidad se enseña la capacidad, el modelo,
  la tabla de particiones, el sistema de ficheros y la etiqueta (de la base de datos de udev), pero **no si está
  montada, dónde ni cuánto espacio queda**: callarlo es más honesto que decir «sin montar» de algo que sí lo está. Por
  lo mismo, la opción «Abrir las unidades de almacenamiento con la aplicación predeterminada» no se ofrece, y al
  conectar una unidad el servicio avisa como con cualquier otro dispositivo.
- Sin `systemctl`, `pw-dump` ni el portal de la cámara, los pasos de la comprobación de la cámara que dependen de
  ellos dicen «No se pudo comprobar» en lugar de fallar.

**Probado**: compila y se instala (Flatpak 1.16, runtime GNOME 51); `--version`, `--list` y `--dump` dentro del sandbox
real dan lo mismo que fuera (salvo lo anterior), las ventanas principal y de detalle se dibujan (con Broadway), y el
servicio arranca y registra su nombre en el bus. **No probado**: una conexión y desconexión real con el servicio del
Flatpak (el sondeo solo está probado con una lista simulada), el diálogo del portal *Background* ni pulsar un aviso,
abrir un enlace por el portal, ni otros escritorios que GNOME, ni el envío a Flathub (que seguramente discutirá
`--device=all` y `host-os`).

## Probar en contenedores

Un sistema limpio de cada distribución, sin instalar nada en el anfitrión: se baja la imagen base del registro
público y se extrae en una carpeta (necesita `sudo`; ocupa unos 200 MB). Las imágenes de contenedor **no son
sistemas completos** y esconden problemas o los inventan, conviene saberlo antes de fiarse de una prueba:

- Excluyen la documentación y los idiomas distintos del inglés (`tsflags=nodocs` y `%_install_langs` en Fedora,
  `excludedocs` en openSUSE, `NoExtract` en Arch): sin quitarlos no hay página de manual ni traducciones.
- No traen tipografías (la ventana sale sin texto: `dejavu-fonts`, `ttf-dejavu`…) ni de emojis.
- Comparten el núcleo y la red del anfitrión: no se pueden ejecutar dos pantallas virtuales (Broadway) a la vez,
  usan el mismo puerto.

    sudo systemd-nspawn -q --pipe --register=no -D CARPETA -- COMANDO          # ejecutar algo dentro
    sudo systemd-nspawn -b -q -D CARPETA --register=no --console=passive &     # arrancarlo con systemd
    sudo nsenter -t PID_DEL_INIT -m -u -i -n -p -- systemctl poweroff          # y apagarlo

Con `-b` hay que localizar el PID del `init` del contenedor (hijo de `systemd-nspawn`) para entrar con `nsenter`.
`makepkg` se niega a correr como root: en el contenedor de Arch hay que crear un usuario normal.
