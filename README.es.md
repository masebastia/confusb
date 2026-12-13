# confusb

**[English](README.md)** · Español

Servicio de escritorio para Linux (GNOME) que **vigila las conexiones USB**. Al conectar un dispositivo
muestra toda su información y busca su **controlador** y las **aplicaciones** con las que usarlo.

Nació al comprobar que un lector de DNIe se veía en USB pero no hacía nada: faltaba `pcscd`. confusb lo
detecta y ofrece instalarlo.

## Capturas

![Ventana principal: los dispositivos conectados y su actividad en vivo](docs/img/main-window.png)

*El tráfico de esta primera captura es de ejemplo, para que se vea cómo queda la tarjeta. Las capturas están con la
interfaz en inglés.*

| | |
|---|---|
| ![Puertos USB: cuáles están libres y de qué tipo son](docs/img/usb-ports.png) | ![Efecto cristal opcional en las tarjetas (tema claro)](docs/img/glass-effect.png) |
| ![Información del dispositivo](docs/img/device-information.png) | ![Controladores y aplicaciones, con la comprobación de la cámara](docs/img/drivers-and-camera-check.png) |
| ![Configuración](docs/img/configuration.png) | |

## Qué hace

- **Ventana principal** (se abre maximizada): los dispositivos USB conectados, que se actualiza sola al
  conectar o desconectar. Van en **una sola fila** que se desplaza hacia los lados, con una flecha a cada lado (cada una
  se apaga cuando ya no hay más que ver en ese sentido), para que el resto de la ventana quede para el panel de abajo;
  todas las tarjetas de la fila miden lo mismo de alto. Pulsa uno para ver su detalle. Cada tarjeta dice además **en qué
  está enchufado**: el tipo del puerto (USB 2.0, USB 3.0…), la velocidad a la que funciona, dónde está el puerto y su
  **Ubicación** (más abajo). Junto al logo, arriba, se ve el **procesador** del equipo y la
  **RAM** usada sobre el total (se actualiza en vivo) y, si confusb no se ejecuta como administrador, un aviso de que
  es aconsejable hacerlo: sin esos permisos no se pueden leer algunos datos, como la salida completa de `lsusb -v`
  (todos los descriptores USB de cada dispositivo). El aviso lleva un botón **Reabrir como administrador**: abre
  confusb de nuevo con esos permisos (con `sudo` si no pide contraseña y, si no, con `pkexec`, que la pide) y cierra la
  primera ventana; si cancelas, no cambia nada. La copia de administrador parte de una copia de tus ajustes y guarda
  los suyos, así que nunca deja en tu carpeta personal archivos de root. Las tarjetas muestran **Con controlador**
  en un dispositivo con controlador del kernel y también en un lector de tarjetas inteligentes (CCID), que no usa
  ningún módulo del kernel, si están instalados `pcscd` y `libccid`.
- **Actividad de los dispositivos** (tarjeta de la ventana principal): el equipo a la izquierda, cada dispositivo a la
  derecha y, entre ellos, un hilo por el que viajan partículas en el sentido real del dato: azul, del equipo al
  dispositivo; verde, del dispositivo al equipo. Cuantas más partículas, más caudal (en escala logarítmica, para que se vea
  tanto 1 KB/s como 100 MB/s). La tarjeta está en un **panel de la parte baja** de la ventana. Debajo de ella, fijas en el borde inferior, están las
  **lengüetas**, una junto a otra como las hojas de una hoja de cálculo: no se mueven, y al pulsar una sube su tarjeta
  (pulsar la abierta la recoge). Se recuerda lo elegido y solo hay una tarjeta abierta a la vez. Sin permisos especiales se mide lo que el kernel deja leer: los **bytes reales** con su
  dirección en discos, adaptadores de red y Bluetooth; el caudal de un flujo de **audio** mientras suena o graba; y, en
  el resto (ratones, teclados, cámaras…), la **actividad** del dispositivo (peticiones por segundo), sin bytes ni
  dirección real: cada petición viaja hacia el dispositivo (azul) y su respuesta vuelve (verde). Se puede ocultar en
  *Configuración*.
- **Puertos USB libres** (tarjeta del mismo panel de abajo, con su propia lengüeta junto a la de actividad): los puertos
  del equipo y de los hubs enchufados a él que **no tienen nada enchufado**, y de **qué tipo** es cada uno: USB 2.0
  (480 Mb/s), USB 3.0 (5 Gb/s), USB 3.1 (10 Gb/s)… Los puertos en uso no se repiten aquí: cada uno está descrito en la
  tarjeta del dispositivo que tiene enchufado (tipo de puerto, velocidad a la que funciona, lugar), y cuando un puerto
  libre se ocupa pasa de esta tarjeta a la propia de ese dispositivo. La cabecera sigue contando cuántos hay libres del
  total. Las mitades USB 2 y USB 3 de un mismo conector se enseñan como un
  solo puerto. Si el firmware dice dónde está un puerto (trasero, frontal, izquierda…) también se muestra. Lee
  `/sys/bus/usb/devices`, sin permisos especiales. La forma del conector (A o C) no la da el equipo, así que el tipo es
  la velocidad que admite el puerto. Los puertos cableados por dentro (una cámara o un Bluetooth integrados) no se
  muestran, porque no se pueden usar. Tampoco puede decir el equipo cuáles de sus puertos tienen un conector de verdad
  en la placa (el chipset declara todas sus líneas USB y el firmware las marca todas como enchufables, y algunas son solo
  de uso interno), así que un puerto se muestra, y cuenta, solo cuando se ha visto algo enchufado en él (el servicio lo
  apunta aunque la ventana esté cerrada); desde entonces se queda, libre o no. Un puerto que nunca se ha usado no se
  muestra, y la tarjeta dice cuántos hay. No hay nada que marcar: un puerto que se ha usado es un puerto. Cada puerto,
  en su casilla libre o en la tarjeta de su dispositivo, lleva una **Ubicación** (frontal o trasera): la que declara el firmware, si lo hace (muchas placas solo lo hacen en
  algunos puertos), o la que elijas.
- **Podrían ir mejor conectados** (tarjeta que solo aparece si hay algo que decir): dispositivos que funcionan por
  debajo de lo que podrían. Sin permisos de administrador no se puede leer si un dispositivo es de verdad USB 3, así que
  se guía por indicios (la versión USB 2.1 de su descriptor, su nombre, ser una unidad de almacenamiento) y lo dice con
  cautela («puede ser»): una unidad que parece USB 3 funcionando a velocidad USB 2.0 en un puerto que solo admite USB 2.0
  (y qué puertos USB 3 están libres), o en un puerto USB 3 (entonces suele ser el cable), y unidades o cámaras que
  funcionan a velocidad USB 1.1. Los ratones y teclados nunca reciben consejos: no necesitan la velocidad.
- **Hubs y bases de conexión**: la tarjeta de un hub enseña, en **árbol**, todo lo que hay enchufado en él (y en los hubs
  enchufados en él), con cuántos de sus puertos están en uso; un hub USB 3, que el sistema ve como dos hubs, se enseña
  como uno. En su detalle, *Qué ofrece este hub* lista lo que lleva dentro (esos dispositivos los marca como integrados
  el propio hub): **Ethernet** (enlace, velocidad, dirección MAC, controlador), **salidas de vídeo** (HDMI, DisplayPort,
  VGA, DVI… con el monitor conectado y su resolución, leídos de su EDID), **audio** y **almacenamiento**; y la pestaña
  *Controladores y aplicaciones* también los cubre: una base con vídeo DisplayLink, que el kernel no puede manejar por sí
  solo, avisa de que necesita evdi y el software de DisplayLink, y ofrece las dos cosas. Los nombres salen del
  descriptor del propio aparato cuando usb.ids solo conoce el nombre genérico de su chip («USB2.0 Hub»). Lo que USB no
  puede decir se dice, no se adivina: las salidas de una base USB-C que usan DisplayPort por el propio cable son de la
  tarjeta gráfica, y las que crea DisplayLink son de su propio controlador, así que pueden no aparecer en el detalle del
  hub. `confusb --list` imprime el árbol.
- **Detalle del dispositivo** (una subventana sin logo, siempre encima de la principal, que no se puede tocar mientras
  está abierta; solo hay una a la vez y se cierra con *Volver*):
  - *Información*: descriptores, VID/PID, velocidad, consumo, interfaces y endpoints, controlador y módulos
    del kernel, nodos `/dev`, energía, propiedades udev y `lsusb -v`. Se puede copiar todo.
  - *Controladores y aplicaciones*: estado del controlador en el kernel, las **aplicaciones relacionadas**, paquetes
    recomendados por clase USB y fabricante (con botón de instalar vía `pkexec` y el gestor de paquetes de la distribución), soporte de fwupd y enlaces a la
    web del fabricante. Las aplicaciones relacionadas se eligen por lo que el dispositivo **es** (una cámara web, un
    lector de tarjetas, una unidad, un adaptador Bluetooth…), nunca por las palabras de su nombre: primero las
    **instaladas** en el equipo que sirven para él (Cámara o Cheese para una cámara web, la configuración de Bluetooth
    para un adaptador Bluetooth…, cada una con su botón *Abrir*) y, si no hay ninguna, las más adecuadas que ofrece
    **Software** (comprobadas contra el catálogo del equipo, así que no se sugiere nada que la distribución no tenga), con
    un botón para abrir su ficha en Software y otro para buscar allí. Un dispositivo sin aplicación asociada (un teléfono,
    un hub) no enseña ninguna: no se lista una aplicación por listar alguna. Las aplicaciones instaladas también se pueden
    lanzar o probar desde la propia ventana (p. ej. listar lectores y certificados de un lector de DNIe).
- **Más datos del propio aparato** («sondas»): lo que no está en sysfs ni en udev se le pregunta al dispositivo.
  En un **teléfono Android** con la depuración USB activada y autorizada para este equipo se leen por `adb` el
  nombre comercial, el modelo, la versión de Android y el parche de seguridad, el procesador, la RAM, la pantalla,
  la batería (nivel, estado, salud, temperatura, tensión) y el almacenamiento interno; hace falta `adb`
  (`sudo apt install adb`). Si el teléfono ya está montado por MTP, también su almacenamiento. Para **cualquier**
  dispositivo se añade el árbol completo de atributos de udev. Cuando no se puede, un consejo dice qué hacer
  («Instala adb…», «Acepta la depuración USB en el teléfono…»). confusb no monta nada, y si arranca el servidor
  de `adb` para consultar lo vuelve a parar. `confusb --dump DEV` lo imprime todo por la terminal.
- **Comprobación de la cámara** (arriba de *Controladores y aplicaciones*, solo en cámaras): que el kernel reconozca
  la cámara no basta para que funcione en las aplicaciones. La Cámara de GNOME, Cheese o los navegadores no abren
  `/dev/video0`: se la piden al sistema a través del portal de cámaras, y ese solo les enseña lo que PipeWire ofrece
  y WirePlumber les deja ver. Si falla cualquier eslabón, el síntoma es el mismo («No se ha encontrado una cámara»), así
  que confusb los comprueba uno a uno: que el kernel cree `/dev/videoN`, que tu usuario pueda abrirlo, que PipeWire y
  WirePlumber estén en marcha, que PipeWire ofrezca la cámara y, por último, **lo que ve una aplicación** (se pide al portal
  la conexión a PipeWire, igual que hace la Cámara de GNOME, y se mira qué cámaras enseña). Cada fallo trae su arreglo en
  un botón: *Iniciar PipeWire y WirePlumber*, *Reiniciar WirePlumber* (basta casi siempre; corta el sonido un segundo
  y vuelve solo) o *Reiniciar también PipeWire* (corta el sonido y alguna aplicación puede necesitar reiniciarse).
  Después vuelve a comprobar y lo dice. El caso que lo motivó: la cámara funcionaba en el sistema y PipeWire la tenía,
  pero WirePlumber no daba acceso a las aplicaciones y ninguna la veía hasta reiniciarlo. Si falta el controlador o los
  permisos, explica qué hacer. Todo se hace sin permisos de administrador, solo con los servicios de tu sesión.
  Opcionalmente (*Configuración › Comprobar las cámaras y arreglarlas cuando no funcionan*, desactivado por defecto) el
  servicio lo hace solo al iniciar la sesión y al conectar una cámara: si todo va bien no avisa; si hay que arrancar
  los servicios o reiniciar WirePlumber lo hace y te lo cuenta en una notificación; si no puede arreglarlo, o hay
  sonido sonando (reiniciar WirePlumber lo cortaría un segundo), te avisa y lo dejas para cuando quieras. PipeWire
  nunca se reinicia solo.
- **Configuración** (pestaña): ¿se puede configurar el dispositivo? Da un veredicto (*Configurable*, *Quizá
  configurable*, *Ajustes del sistema* o *No configurable*) con sus razones, que salen de pruebas objetivas y sin tocar el
  aparato: el descriptor HID (un canal de informes del fabricante es por donde el software de un ratón gaming guarda
  DPI, botones e iluminación), los controles de las cámaras (V4L2) y de audio (ALSA) con sus valores actuales, si
  libratbag (Piper), Solaar u OpenRazer lo soportan (con sus listas incluidas: no hace falta instalarlos para saberlo) y
  los ajustes del sistema (ratón, teclado, impresora, Bluetooth, red…). Añade las herramientas que sirven y si están
  instaladas, y el análisis HID por si se quiere ver la evidencia. Cada tarjeta de la lista muestra el veredicto.
- **Configuración** (botón «🎨 Configuración» de la ventana principal; vale para todas las ventanas): opacidad y esquinas de las tarjetas, **efecto cristal** (las tarjetas muestran el fondo desenfocado que tienen detrás, con
  desenfoque ajustable), color de los títulos, marco
  (resaltado, atenuado o sin marco), sombra, pie «Ver información →», mostrar la tarjeta de actividad y la de puertos USB libres, **fondo de la ventana
  principal** (la imagen de circuitos o un color liso a tu gusto; las demás ventanas llevan un fondo liso; con un
  color liso el tema pasa a claro u oscuro, el que mejor se lea sobre él) y qué hacer al conectar un dispositivo
  (notificación, abrir ventana o nada; solo los nuevos; abrir las unidades de almacenamiento; comprobar y arreglar las cámaras). Los cambios se ven al momento y se guardan en
  `~/.config/confusb/ajustes.json`.

## Cuándo aparece confusb al conectar un dispositivo

confusb no salta con cada conexión. Al enchufar un dispositivo comprueba, por este orden:

1. **Que tu sesión sea la que está delante.** Con varios usuarios conectados a la vez («cambiar de usuario»)
   todas las sesiones reciben el mismo aviso del sistema; solo reacciona la activa.
2. **Si el dispositivo ya se conocía y funcionaba**: entonces no aparece. Los dispositivos conocidos se apuntan
   en `~/.local/share/confusb/dispositivos.json` (al arrancar por primera vez se apuntan los que ya están
   conectados). Si uno conocido deja de tener controlador, sí avisa.
3. **Si es la primera vez**: ofrece abrir la información con una notificación (botón *Ver información*), o abre
   la ventana directamente si así se ha elegido en «Configuración».
4. **Si es una unidad de almacenamiento**: espera a que el sistema la monte y la abre con la aplicación
   predeterminada para unidades (el gestor de archivos, o la de su tipo de contenido si se ha configurado en
   GNOME). Si GNOME ya la abre por sí mismo (*Configuración › Medios extraíbles*), confusb no la abre otra vez.

Lo que se ha ofrecido y sigue pendiente también aparece dentro de la aplicación, en la tarjeta **Avisos** de la
ventana principal (con *Ver información* y *Descartar*). Al abrir la ventana se retiran las notificaciones del
sistema y con ellas el contador del icono; el aviso caduca solo si el dispositivo se desconecta.

Las dos últimas reglas se pueden cambiar en «Configuración», que además tiene un botón para olvidar los
dispositivos conocidos. De las unidades de almacenamiento se muestra la **capacidad**, el modelo, la tabla de
particiones y, por partición, el sistema de ficheros, la etiqueta, el espacio libre y dónde está montada.

La estética es la de Contabilizando (otra aplicación del mismo autor): azul azabache con
degradado y el logotipo de la marca (un hexágono con el símbolo USB y un pulso) como marca de agua sobre
motivos de hardware (pistas de circuito impreso, chips y conectores), cabecera con emblema, navegación en
píldoras, tarjetas, barra inferior con etiqueta y subventanas de cristal difuminado. Sigue el tema claro u
oscuro del sistema, y los botones usan el color de acento del sistema.

## Idiomas

confusb habla los idiomas oficiales de los países de Europa: alemán, albanés, bielorruso, bosnio, búlgaro,
checo, croata, danés, eslovaco, esloveno, español, estonio, finés, francés, griego, húngaro, inglés, irlandés,
islandés, italiano, letón, lituano, luxemburgués, macedonio, maltés, montenegrino, neerlandés, noruego (bokmål),
polaco, portugués, rumano, ruso, serbio, sueco, turco y ucraniano. Se cambia con el desplegable de la esquina
superior derecha de la ventana principal (bandera y abreviatura, «🇪🇸 ES»); la ventana se reabre en el idioma elegido y se recuerda.
Por defecto usa el idioma del sistema, o inglés si no lo tiene.

Los textos del código están en inglés y las traducciones son los `po/<código>.po` (gettext). El español es el
original del autor; **las demás traducciones las ha generado una IA y están pendientes de revisión por
hablantes nativos**: las correcciones son bienvenidas (basta editar el `.po` y abrir un *pull request*).
La ayuda de la línea de comandos solo está traducida al español.

    tools/i18n.py extract   # regenera po/confusb.pot a partir del código
    tools/i18n.py merge     # actualiza los .po con los textos nuevos
    tools/i18n.py check     # valida los .po (sintaxis y {marcadores})
    tools/i18n.py compile   # compila a locale/<idioma>/LC_MESSAGES/confusb.mo (necesita gettext)

Al ejecutar desde el código fuente se leen los `.po` directamente, sin compilar.

## Compatibilidad

- **Probado en:** Debian 13 «trixie» con GNOME sobre Wayland (Python 3.13, GTK 4.18, libadwaita 1.7). Es el único
  sistema en el que se ha probado.
- **Qué necesita:** Linux con systemd y udev, Python 3.11 o posterior, GTK 4.14 o posterior (la gráfica de actividad
  usa `Gsk.PathBuilder`), libadwaita 1.x, PyGObject, el typelib de GUdev y `usbutils`.
- **Debian y derivadas** que lo cumplan (Ubuntu 24.04 o posterior, Linux Mint 22 o posterior…) deberían funcionar con
  el `.deb`, pero no se han probado. Debian 12 y Ubuntu 22.04 llevan un GTK anterior al 4.14 y no son compatibles.
- **Otras distribuciones** (Fedora, Arch, openSUSE…): todavía no hay paquete publicado. Las recetas para construirlo
  están en `packaging/`: un `.rpm` (spec) para Fedora y openSUSE y un `PKGBUILD` para Arch (los mismos tres paquetes
  que en Debian), descritas en [docs/otras-distribuciones.md](docs/otras-distribuciones.md). También se puede
  ejecutar desde el código fuente (más abajo) con las dependencias equivalentes. Todo lo que lee el sistema (dispositivos, descriptores, puertos,
  actividad, comprobación de la cámara, configuración) no depende de la distribución. Buscar e instalar paquetes usa el
  gestor de la propia distribución: `apt`, `dnf`, `pacman` o `zypper`, elegido por `/etc/os-release`
  (`CONFUSB_GESTOR=apt|dnf|pacman|zypper|ninguno` fuerza uno). El conocimiento de lo que necesita cada dispositivo está
  escrito con nombres de paquete de Debian y se traduce a los de las otras distribuciones; un paquete que una
  distribución no tenga (los que solo están en AUR, por ejemplo) sale como «No está en los repositorios». En los
  sistemas inmutables (Silverblue, Bazzite…) dice lo que falta pero no ofrece instalarlo.
- **Ejecutado en contenedores** de Fedora 45 (Python 3.15), Arch Linux (3.14) y openSUSE Tumbleweed (3.13), todos con
  GTK 4.24 y libadwaita 1.10: pasa toda la batería de pruebas (las ventanas, en una pantalla virtual, salvo una prueba
  de animación que necesita el reloj de cuadros de una pantalla real), se consultó `dnf`, `pacman` y `zypper` y se
  instaló un paquete con cada uno, y se dibujó la ventana principal. Allí mismo se construyeron además los tres
  paquetes y se instalaron en un sistema limpio (arrancan, las unidades de systemd funcionan, `rpmlint` y `namcap`
  salen limpios). No se ha probado en un escritorio real de esas distribuciones, con dispositivos USB de verdad ni con
  el servicio en marcha en una sesión de usuario.
- **Flatpak:** `packaging/flatpak/` trae un manifiesto. Es un sandbox sin salidas al sistema: enseña los mismos
  dispositivos, descriptores, controladores, puertos, almacenamiento y actividad, pero no puede instalar paquetes, abrir
  las aplicaciones del sistema, reabrirse como administrador ni ofrecer el acceso web para servidores, y `lsusb` no
  muestra nombres de fabricante ni de clase. Sin acceso a los eventos de udev, el servicio busca cada 2 segundos los
  dispositivos conectados y desconectados. Compila y arranca, y se dibujaron sus ventanas; no se ha probado una conexión
  y desconexión real con su servicio. Detalles y permisos en
  [docs/otras-distribuciones.md](docs/otras-distribuciones.md#flatpak). No está publicado (no hay Flathub).
- **Escritorio:** pensado para GNOME; otros escritorios no se han probado.

## Instalación

**Con apt (Debian 13 y derivadas; recomendado)**, desde el [repositorio APT](https://github.com/masebastia/apt) de
masebastia, que se actualiza con `apt upgrade`:

    sudo install -d -m 0755 /usr/share/keyrings
    sudo curl -fsSL -o /usr/share/keyrings/masebastia-archive-keyring.gpg \
        https://masebastia.github.io/apt/masebastia-archive-keyring.gpg
    echo "deb [signed-by=/usr/share/keyrings/masebastia-archive-keyring.gpg] https://masebastia.github.io/apt stable main" \
        | sudo tee /etc/apt/sources.list.d/masebastia.list
    sudo apt update && sudo apt install confusb          # un escritorio: la aplicación con sus ventanas
    sudo apt update && sudo apt install confusb-web      # un servidor sin pantalla: el acceso web (ver más abajo)

**En un servidor, instalar el paquete no basta**: el acceso web no escucha en ningún puerto hasta que el administrador lo
habilita, y hay un paso manual en el cortafuegos y otro para el HTTPS. Están todos, uno a uno, en
[Acceso web para servidores](#acceso-web-para-servidores).

**Es el mismo repositorio para el escritorio y para el servidor**: se añade igual (por ssh en un servidor sin pantalla) y
solo cambia el paquete que se instala.

`confusb-web` no instala el entorno gráfico: solo necesita `confusb-common`, que trae la línea de órdenes y el
conocimiento de los dispositivos (la aplicación de escritorio también depende de él).

También se pueden descargar los `.deb` sueltos de la [última publicación](https://github.com/masebastia/confusb/releases/latest)
e instalarlos con `sudo apt install ./confusb*_all.deb`.

**Desde el código fuente:**

    ./install.sh              # servicio (systemd --user) + entrada «confusb» en el menú de aplicaciones
    ./install.sh --uninstall

Dependencias (ya presentes en Debian con GNOME): `python3-gi`, `gir1.2-gtk-4.0`, `gir1.2-adw-1`,
`gir1.2-gudev-1.0`, `usbutils`, `pkexec`. Los equivalentes en otras: en Fedora `python3-gobject`,
`gtk4`, `libadwaita`, `libgudev`, `usbutils`, `polkit`; en Arch `python-gobject`, `gtk4`, `libadwaita`, `libgudev`,
`usbutils`, `polkit`; en openSUSE `python3-gobject`, `typelib-1_0-Gtk-4_0`, `typelib-1_0-Adw-1`, `typelib-1_0-GUdev-1_0`,
`usbutils`, `polkit` y `glycin-loaders` (sin él GTK no puede dibujar el fondo ni el logotipo SVG). Todos se
instalan en un contenedor limpio de cada distribución. Los iconos de los dispositivos son emojis: un escritorio trae una
fuente de emojis; un sistema mínimo puede no traerla.

## Dos procesos: servicio y ventana

- El **servicio** (`confusb` sin argumentos, lo arranca systemd con la sesión gráfica) vigila los USB y decide
  qué hacer. No carga GTK, así que ocupa poco (unos 30 MB) y sigue en marcha todo el rato.
- La **ventana** (`confusb --devices` o `--show`, o la entrada del menú) es otro proceso: al cerrar la última
  ventana termina y se va de la memoria. Cuando el servicio tiene que abrirla (al pulsar una notificación o con
  el ajuste «abrir ventana») la lanza como proceso aparte. Los avisos pendientes se pasan de uno a otro en
  `~/.local/share/confusb/avisos.json`, y la ventana le pide al servicio que retire las notificaciones.

Justo después de instalar el paquete el servicio está activado pero no arranca hasta el siguiente inicio de
sesión: por eso, al abrir la ventana, si el servicio está activado y parado la propia ventana lo arranca (si lo
has desactivado con `systemctl --user disable`, no lo toca).

Tras actualizar el paquete, reinicia el servicio para que use la versión nueva:
`systemctl --user restart confusb.service` (o cierra la sesión y vuelve a abrirla).

## Acceso web para servidores

En un servidor sin pantalla, confusb se puede usar desde un navegador. Es un paquete aparte, `confusb-web`, así que un
escritorio no lo recibe. El paquete instala y activa un servicio **de sistema**, `confusb-web.service` (distinto del del
escritorio, `confusb.service`, que es de usuario), pero **no abre ningún puerto hasta que el administrador habilita el
acceso web**. Mientras está apagado solo vigila `/etc/confusb/web.json` y ocupa unos 20 MB.

### Puesta en marcha, paso a paso

Es lo que tiene que hacer el administrador del servidor. Hace falta un servidor Debian 13 (o derivada) de arquitectura
amd64 o arm64 y un usuario con `sudo`. **Todos los pasos son necesarios**: si se salta uno, la página no abre. Los
pasos 5 y 6 son de seguridad; el 6 se puede cambiar por un túnel SSH (ver más abajo).

**1. Entrar por ssh en el servidor.**

**2. Añadir el repositorio APT**, el mismo que en un escritorio. Si `curl` no está instalado (un servidor mínimo
puede no traerlo), primero `sudo apt install curl ca-certificates`:

    sudo install -d -m 0755 /usr/share/keyrings
    sudo curl -fsSL -o /usr/share/keyrings/masebastia-archive-keyring.gpg \
        https://masebastia.github.io/apt/masebastia-archive-keyring.gpg
    echo "deb [signed-by=/usr/share/keyrings/masebastia-archive-keyring.gpg] https://masebastia.github.io/apt stable main" \
        | sudo tee /etc/apt/sources.list.d/masebastia.list
    sudo apt update

Usa una sola forma de añadir el repositorio (esta, o el archivo `.sources` del README del repositorio APT), no las dos:
apt avisa de fuente duplicada. El repositorio tiene paquetes para amd64 y arm64; en otras arquitecturas (un Raspberry Pi
de 32 bits, por ejemplo) apt no los encontrará.

**3. Instalar `confusb-web`**, y no `confusb`, que es la aplicación con ventanas y arrastra GTK y libadwaita:

    sudo apt install confusb-web

El servicio queda activo, pero todavía **no escucha en ningún puerto**.

**4. Habilitar el acceso web en la red:**

    sudo confusb --web enable --listen 0.0.0.0 --port 8420

Sin `--listen`, solo escucha en el propio servidor (`127.0.0.1`) y desde otro equipo la conexión se rechaza. No hace
falta reiniciar nada: el servicio relee la configuración cada pocos segundos. `--listen ::` es para IPv6. Para volver a
dejarlo solo en local: `sudo confusb --web enable --listen 127.0.0.1` (`enable` solo cambia lo que se le indica).

**5. Abrir el puerto en el cortafuegos, a mano.** Si el servidor tiene cortafuegos, hay que dejar pasar el puerto
(8420/tcp, o el de `--port`) **solo desde la red local** y **lo tiene que hacer el administrador del servidor o de la
red**. confusb **no abre ni cambia cortafuegos, y no lo hará**: es una parte delicada del sistema y la responsabilidad
de tocarla es de quien la administra, no de un programa. Lo que sí hace es avisar: `--web enable`, `--web status` y el
diálogo de Configuración dicen que ese paso falta, qué puerto es y dan la orden con la red del servidor. Cambia la red
y la interfaz por las tuyas:

    sudo ufw allow from 192.168.1.0/24 to any port 8420 proto tcp
    sudo firewall-cmd --permanent --add-rich-rule='rule family="ipv4" source address="192.168.1.0/24" port port="8420" protocol="tcp" accept' && sudo firewall-cmd --reload
    # nftables: una regla como esta en la cadena de entrada (el nombre de la tabla y de la cadena depende de tu configuración)
    #   iifname "eth0" ip saddr 192.168.1.0/24 tcp dport 8420 accept

Si el servidor no tiene cortafuegos activo, no hay que hacer nada. **No lo abras a Internet.** Un servidor que también
hace de router tiene varias interfaces: la regla debe ser la de la que mira a tu red local.

**6. Activar HTTPS (recomendado).** Sin certificado, la contraseña viaja en claro por la red. Con `openssl` se crea un
certificado propio válido para la IP y el nombre del servidor (cámbialos por los tuyos; no lleva contraseña porque el
servicio no puede pedirla):

    sudo openssl req -x509 -newkey rsa:3072 -sha256 -days 825 -nodes \
      -keyout /etc/confusb/web.key -out /etc/confusb/web.crt \
      -subj "/CN=confusb-web servidor" \
      -addext "subjectAltName=IP:192.168.1.10,DNS:servidor"
    sudo chmod 600 /etc/confusb/web.key
    sudo chmod 644 /etc/confusb/web.crt

Y se le indica a confusb en `/etc/confusb/web.json` (esto añade las dos rutas y conserva lo demás). El certificado y la
clave deben estar fuera de `/home`, porque el servicio no puede leer las carpetas personales:

    sudo python3 - <<'PY'
    import json
    p = "/etc/confusb/web.json"
    d = json.load(open(p))
    d["certificado"] = "/etc/confusb/web.crt"
    d["clave"] = "/etc/confusb/web.key"
    json.dump(d, open(p, "w"), indent=2)
    PY
    sudo confusb --web status        # debe decir «cifrado (HTTPS)»

Con certificado, el servicio **solo** habla HTTPS en ese puerto: una dirección `http://` falla. Si no lo pones, es HTTP y
se entra con `http://`. Hay que renovar el certificado antes de que caduque (825 días); si falta o no se puede leer, el
servicio lo dice en el registro (`journalctl -u confusb-web`) y lo reintenta.

**7. Abrir la página.** En el servidor, `sudo confusb --web url` da la dirección con la contraseña. Escríbela en el
navegador del equipo del administrador **con el protocolo que toca** (`https://` si hiciste el paso 6, `http://` si no):

    https://192.168.1.10:8420/#token=…

La dirección usa la IP del servidor. (La versión 0.2.16 escribe el nombre del servidor en su lugar, que desde otro equipo
casi nunca se resuelve: cámbialo por su IP, que sale de `ip -4 -br addr`.) La contraseña va tras el `#` y el navegador
no la envía al servidor; también se ve con `sudo confusb --web token`.

Con un certificado propio, el navegador avisa de «riesgo potencial de seguridad» porque ninguna autoridad lo conoce: el
cifrado funciona igual. Para fiarte de que es el tuyo, compara la huella que enseña el navegador («Avanzado», «Ver
certificado») con la del servidor, `openssl x509 -in /etc/confusb/web.crt -noout -fingerprint -sha256`, y si coinciden
acepta la excepción. El navegador lo recuerda hasta que renueves el certificado.

**8. Si no abre**, mira cómo falla:

| Qué ves | Causa probable |
|---|---|
| «No se puede conectar» / conexión rechazada | El acceso web no está habilitado (`sudo confusb --web status` dice «desactivado»), o escucha solo en local (`sudo ss -ltnp \| grep 8420` muestra `127.0.0.1` en vez de `0.0.0.0`): repite el paso 4. O la IP no es la del servidor (la de un router, por ejemplo). |
| La carga no termina (tiempo agotado) | El cortafuegos descarta el puerto, o la regla no incluye tu red o es de otra interfaz: paso 5. |
| «SSL ha recibido un registro que excedía la longitud máxima» (Firefox), «wrong version number» | Escribiste `https://` y el servicio va sin certificado: usa `http://` o haz el paso 6. |
| La página no carga con `http://` y hay certificado | Con certificado solo funciona `https://`. |
| Aviso de certificado | Es normal con un certificado propio: ver el paso 7. |

También ayudan `sudo confusb --web status`, `systemctl status confusb-web` y `sudo journalctl -u confusb-web -n 30`.

**Sin abrir ningún puerto**, con un túnel SSH: `sudo confusb --web enable` (solo local) y, desde tu equipo,
`ssh -L 8420:127.0.0.1:8420 servidor`; después abre `http://localhost:8420/`. No hacen falta los pasos 5 y 6.

También se habilita desde el diálogo **Configuración** de la ventana de escritorio (sección *Acceso web*), que pide
permisos de administrador. La página enseña los dispositivos conectados y todo su detalle (con la salida completa de
`lsusb -v`, porque el servicio corre como root), los puertos USB y sus consejos, la actividad de cada dispositivo en
directo, el procesador y la RAM, un registro de conexiones y desconexiones (que se apunta aunque nadie tenga la página
abierta) y las mismas sugerencias de controladores y aplicaciones que la ventana.

### Lo que hay que saber

- **Solo el usuario con privilegios puede usarlo.** Todo pide una contraseña (un token aleatorio en
  `/etc/confusb/web.token`, modo `0600`, que solo lee root), también cuando se usa en local. `sudo confusb --web
  token` la enseña; `sudo confusb --web new-token` la cambia y cierra todas las sesiones abiertas. Tras cinco
  contraseñas erróneas, esa dirección tiene que esperar un minuto.
- **Lectura y acciones.** La página también puede instalar lo que confusb sugiere (paquetes de apt, aplicaciones
  Flatpak) y lanzar sus diagnósticos de solo lectura, **como root**. Eso es administración remota: trata la
  contraseña como la de root. El navegador nunca manda una orden: solo el identificador de una acción que el
  servidor le ofreció (paquetes que salieron de la búsqueda), se ejecutan de una en una y quedan en el registro
  (`journalctl -u confusb-web`). Para que la página sea de solo lectura: `sudo confusb --web actions-off` (se
  vuelve a permitir con `actions-on`). El mismo interruptor cubre lo único que la página apunta sobre el propio
  servidor: dónde está cada puerto USB (delante o detrás), que se elige en el desplegable «Ubicación», y el idioma de la
  página.
- **Idioma y aspecto.** El selector de idioma de la cabecera de la página es el de la ventana, pero cambia el idioma
  **del servicio** (lo mismo que `confusb --web enable --lang`): se guarda en `/etc/confusb/web.json` y cambia todo lo
  que traduce el servidor (las sugerencias, lo que ofrece cada dispositivo), para todo el que tenga la página abierta.
  El botón **Configuración** abre las opciones del diálogo de la ventana que tienen sentido en una página: las tarjetas
  (opacidad, esquinas, efecto cristal y desenfoque, color del título, marco, sombra, el pie «Ver información →», si se
  enseñan los paneles de actividad y de puertos libres) y el fondo (la placa de circuito o un color liso; con un color
  liso se elige el tema oscuro o claro que haga falta para leer sobre él, con la misma cuenta que la ventana). Los
  guarda **cada navegador** (`localStorage`) y no se mandan a ningún sitio. Lo que es de la sesión de escritorio no
  está en la página: qué hacer al conectar un dispositivo, las cámaras y el propio acceso web.
- **Puertos USB.** Como en la ventana, el panel «Puertos USB libres» enseña los puertos que han tenido algo enchufado
  alguna vez: el equipo declara líneas USB que no llevan conector y solo se ve cuáles son usándolas. El servicio los
  aprende solo y los recuerda en `/var/lib/confusb/puertos.json`, así que en un servidor recién instalado la lista se
  va llenando según se enchufan y desenchufan dispositivos (el panel dice cuántos puertos aún no se han usado). La
  tarjeta de cada dispositivo dice a qué puerto está enchufado, a qué velocidad funciona y dónde está el puerto.
- **El detalle de un dispositivo** se abre como la ventana secundaria del escritorio: «Información» (lo que ofrece el
  dispositivo, identificación, descriptores, sistema, topología, interfaces y datos sin procesar), «Controladores y
  aplicaciones» y «Configuración», con un botón «Copiar» que pone toda la información en el portapapeles. Un **hub**
  es una sola tarjeta con lo que cuelga de él en árbol (las dos mitades de un hub USB 3, que el sistema ve como dos
  hubs, son una tarjeta), y cada fila abre el detalle de ese dispositivo. Al abrir un detalle, el servicio pregunta al
  propio aparato lo que el sistema no sabe (el teléfono por ADB, el almacenamiento MTP, los atributos de udev); lo hace
  **como root**, como la ventana lo hace como usuario, y puede tardar unos segundos, que se ven como «Buscando…». La
  nota sobre las salidas de vídeo de las bases de conexión, que remite a la configuración de pantallas del escritorio,
  no sale en la página.
- `sudo confusb --web disable` vuelve a cerrar el puerto (sin reiniciar nada). `confusb --web status` dice cómo está.
  El estado está en `/etc/confusb/` y `/var/lib/confusb/`; ambos se borran al purgar el paquete.
- Al actualizar el paquete, el servicio se reinicia solo y conserva la configuración.

Probado en Debian 13: instalado desde este repositorio en un servidor real, abierto desde otro equipo de la red local
con Firefox, por HTTP y por HTTPS con un certificado propio, con una regla de nftables escrita a mano. **No probado**:
las órdenes de ufw y firewalld de arriba en un cortafuegos real, IPv6, ni otras distribuciones (el paquete es solo para
Debian y derivadas). Las secciones de la página que dependen de herramientas del sistema (apt, Flatpak, fwupd) solo
aparecen si existen.

## Uso desde la terminal

    python3 -m confusb --devices         # ventana con los dispositivos conectados
    python3 -m confusb --show 058f:9540  # detalle de uno (1-5, VID:PID o ruta sysfs)
    python3 -m confusb --list            # listar dispositivos
    python3 -m confusb --dump 1-5        # volcado completo en texto
    python3 -m confusb --web status      # acceso web para servidores (ver arriba)

La base de conocimiento (qué paquetes y aplicaciones corresponden a cada clase USB o fabricante) está en
`confusb/kb.py`; añadir un dispositivo es añadir una entrada. Las listas de dispositivos soportados por libratbag,
Solaar y OpenRazer (`confusb/soporte.py`) se generan de los paquetes de Debian con `tools/generar_soporte.py`.

## Licencia

GPL-3.0-or-later. Ver [LICENSE](LICENSE).
