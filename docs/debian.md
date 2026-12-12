# confusb en Debian

> Mientras tanto, el paquete ya se distribuye por el [repositorio APT de masebastia](https://github.com/masebastia/apt)
> (GitHub Pages, firmado) y como `.deb` en cada publicación. Para publicar una versión nueva allí:
> `./publicar.sh ruta/al/confusb_X-1_all.deb ruta/al/confusb-common_X-1_all.deb ruta/al/confusb-web_X-1_all.deb`
> desde la carpeta de ese repositorio (desde la 0.2.12 el paquete fuente genera esos tres paquetes binarios).

> **Estado (11-dic-2026): en pausa.** El ITP #1157135 lo cerró un desarrollador de Debian («Garbage. Closing.») y, al
> preguntarle, dijo que no había mirado más allá del README y que le sobraban dos cosas: que no estuviera en inglés y
> que el programa no tuviera usuarios; y pidió no presentar otro ITP («Please don't»). No se vuelve a presentar sin
> haber cambiado esas dos cosas (README principal en inglés y usuarios reales), ni se salta con un RFS directo.
> El paquete ya está en mentors (0.2.5-1) y en el repositorio APT.

Estado del empaquetado y pasos para llevarlo al archivo oficial de Debian.

Desde la 0.2.12 el paquete fuente genera tres paquetes binarios (todos `Architecture: all`): **`confusb-common`** (la
línea de órdenes, el conocimiento de los dispositivos, las traducciones y la página de manual; sin GTK), **`confusb`**
(la aplicación de escritorio: ventanas, servicio de usuario, iconos y metadatos) y **`confusb-web`** (el acceso web,
con la unidad de sistema `confusb-web.service`, para servidores). `confusb` y `confusb-web` dependen de
`confusb-common (= ${binary:Version})`. Qué módulo va a cada uno lo dicen `debian/*.install` y lo vigila
`tests/test_empaquetado.py`.

## Construir el paquete

Herramientas (una vez): `sudo apt install debhelper dh-python pybuild-plugin-pyproject devscripts lintian python3-all python3-setuptools gettext`

    git archive --prefix=confusb-0.2.13/ -o ../confusb_0.2.13.orig.tar.gz v0.2.13   # el tarball «orig» sin debian/
    dpkg-buildpackage -us -uc -b                                                  # genera ../confusb_0.2.13-1_all.deb
    lintian -I --pedantic ../confusb*_0.2.13-1_all.deb

`debian/` está en el mismo repositorio; `.gitattributes` lo excluye del tarball (`export-ignore`).

## Antes de subirlo

- [x] `Maintainer:` en `debian/control` y titular del copyright en `debian/copyright`: Marcos Sebastiá.
- [x] El nombre «confusb» está libre en Debian (`rmadison -u debian confusb` no devuelve nada).
- [x] `lintian -I --pedantic` sin errores sobre el `.deb` y sobre el paquete fuente.
- [ ] Abrir el ITP (abajo) y poner su número en el changelog: `* Initial release. (Closes: #NNNNNN)`.
- [ ] Versión para Debian: **0.2.13-1** (la 0.2.5-1 ya está en mentors, y de la 0.2.5-1 a la 0.2.12-1 en el repositorio APT; no se reutilizan).
      La entrada nueva del changelog va firmada por el mantenedor (si no, lintian avisa de «NMU»).
- [ ] Cambiar `UNRELEASED` por `unstable` en la primera línea del changelog.
- [ ] Compilar en un entorno limpio: `sudo apt install sbuild mmdebstrap` y
      `sbuild --chroot-mode=unshare -d unstable ../confusb_0.2.13-1.dsc` (o `--no-run-lintian` si molesta).
- [ ] Clave GPG personal con contraseña (no la del repositorio APT, que no la tiene) y cuenta en mentors.

## 1. ITP (Intent To Package)

Es un informe de error contra el pseudopaquete `wnpp`: avisa a Debian de que alguien va a empaquetar el programa. Se
envía **por correo desde tu cuenta** a `submit@bugs.debian.org` (o con `reportbug --email TU_CORREO wnpp`, que necesita
un correo configurado). El correo queda público en el sistema de seguimiento de errores.

La respuesta del sistema trae el número del informe (`#NNNNNN`), que va en el changelog.

**El cuerpo del correo es solo lo que hay dentro del bloque siguiente, en texto sin formato. No copies nada de lo
que viene después en este documento** (el primer ITP, #1157135, se envió con notas internas pegadas detrás y un
desarrollador lo cerró):

```
Subject: ITP: confusb -- USB device information and driver finder for the desktop

Package: wnpp
Severity: wishlist
Owner: Marcos Sebastiá <msebastia@protonmail.com>
X-Debbugs-CC: debian-devel@lists.debian.org

* Package name    : confusb
  Version         : 0.2.13
  Upstream Contact: Marcos Sebastiá <msebastia@protonmail.com>
* URL             : https://github.com/masebastia/confusb
* License         : GPL-3+
  Programming Lang: Python
  Description     : USB device information and driver finder for the desktop

confusb watches the USB connections. When a device is plugged in it offers
everything the system knows about it (descriptors, interfaces, kernel driver
and modules, device nodes, udev properties) and looks for its driver and the
applications needed to use it, showing what is already installed. It also
shows the live activity of each device, tells whether a device can be
configured and, for a camera that is detected but does not work in the
applications, finds where the chain (PipeWire, WirePlumber, camera portal)
breaks and offers to fix it. It is a GTK 4 / libadwaita application written
in Python. The translations other than Spanish were generated with an AI
assistant and are pending review by native speakers.

I plan to maintain it myself and I am looking for a sponsor.
```

## 2. Subir a mentors.debian.net

1. Clave GPG propia, con contraseña, con tu nombre y tu correo: `gpg --full-generate-key` (Ed25519 o RSA 4096).
   Publícala (`gpg --keyserver keys.openpgp.org --send-keys ID` y confirma el correo que te llega).
2. Crear la cuenta en <https://mentors.debian.net/accounts/register/> y poner la clave en el panel de control.
3. Configurar `dput` con **HTTPS** (el `/etc/dput.cf` de Debian aún trae el FTP antiguo). En `~/.dput.cf`:

        [mentors]
        fqdn = mentors.debian.net
        incoming = /upload
        method = https
        allow_unsigned_uploads = 0
        progress_indicator = 2
        allowed_distributions = .*

4. Construir el paquete fuente y firmarlo con esa clave: `dpkg-buildpackage -S` (o `debsign` sobre el `.changes`).
5. Subirlo: `dput mentors ../confusb_0.2.13-1_source.changes`.
6. Abrir un *RFS* (Request For Sponsorship) contra el pseudopaquete `sponsorship-requests` con la plantilla que
   da mentors (`reportbug sponsorship-requests` o por correo), con el enlace del paquete y el del ITP.

## 3. Revisión y migración

Un desarrollador de Debian revisa y sube el paquete → cola NEW de ftp-masters (días o semanas) → `unstable`
→ `testing` a los 5-10 días sin errores críticos. Debian 13 («trixie») ya es estable, así que el paquete
llegaría a Debian 14; para trixie quedaría `trixie-backports` cuando esté en `testing`.

## Notas de empaquetado

- Dependencias en tiempo de ejecución: `python3-gi`, `gir1.2-gtk-4.0`, `gir1.2-adw-1`, `gir1.2-gudev-1.0`,
  `gir1.2-graphene-1.0`, `usbutils`, `udev` y `kmod`. Recomienda `pkexec` (instalar paquetes desde la ventana).
- Hay dos procesos: el servicio (`confusb` sin argumentos, sin GTK) y la ventana (`confusb --devices`/`--show`), que
  termina al cerrarse. El servicio usa el identificador `es.masebastia.confusb.servicio` (con su entrada de escritorio
  oculta, para las notificaciones) y la ventana `es.masebastia.confusb`. Tras una actualización hay que reiniciar el
  servicio: si no, el proceso antiguo (que tiene el nombre de la ventana) la abriría con el código viejo.
  La unidad lleva `KillMode=process` para que reiniciar el servicio no cierre las ventanas que ha lanzado.
- El servicio es una unidad de usuario de systemd (`/usr/lib/systemd/user/confusb.service`), activada por defecto
  con la sesión gráfica (`dh_installsystemduser`). Solo reacciona la sesión activa y, para los dispositivos
  nuevos, ofrece una notificación (o abre una ventana, o nada, según «Al conectar un dispositivo»); las unidades
  de almacenamiento se abren con la aplicación predeterminada. Los dispositivos conocidos se apuntan en
  `~/.local/share/confusb/dispositivos.json`.
- Las traducciones (`po/*.po`) se compilan a `.mo` en `/usr/share/locale`. Las que no son españolas están
  generadas con IA y pendientes de revisión: conviene decirlo al presentar el paquete.
- Los textos de la ayuda de línea de comandos solo están traducidos al español.
