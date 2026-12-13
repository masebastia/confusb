# confusb

**English** · [Español](README.es.md)

A desktop service for Linux (GNOME) that **watches USB connections**. When a device is plugged in it shows
everything the system knows about it and looks for its **driver** and the **applications** to use it with.

It started when a Spanish national ID card reader (DNIe) showed up on USB but did nothing: `pcscd` was missing.
confusb detects that and offers to install it.

## Screenshots

![Main window: the connected devices and their live activity](docs/img/main-window.png)

*The traffic drawn in this first screenshot is sample data, to show how the card looks.*

| | |
|---|---|
| ![USB ports: which are free and their type](docs/img/usb-ports.png) | ![Optional glass effect on the cards (light theme)](docs/img/glass-effect.png) |
| ![Device information](docs/img/device-information.png) | ![Drivers and applications, with the camera check](docs/img/drivers-and-camera-check.png) |
| ![Configuration](docs/img/configuration.png) | |

## What it does

- **Main window** (opens maximized): the connected USB devices, updated automatically when something is plugged
  in or removed. They are laid out in **a single row** that scrolls sideways, with an arrow on each side (each one
  turns grey when there is nothing more to see in that direction), so that the rest of the window is left for the
  panel below; all the cards of the row are the same height. Click one to see its details. Each card also says **what
  it is plugged into**: the type of the port (USB 2.0, USB 3.0…), the speed it is running at, where the port is and
  its **Location** (see below). Next to the logo, at the top, it shows the computer's **processor**
  and the **RAM** in use out of the total (updated live) and, when confusb is not running as administrator, a
  notice saying that it is advisable to do so: without those rights some data cannot be read, such as the full
  output of `lsusb -v` (all the USB descriptors of each device). The notice has a **Reopen as administrator**
  button: it opens confusb again with those rights (with `sudo` if it does not need a password, otherwise with
  `pkexec`, which asks for it) and closes the first window; if you cancel, nothing changes. The administrator copy
  starts from a copy of your settings and keeps its own, so it never leaves files owned by root in your home folder.
  The cards show **Has driver** for a device with a kernel driver and also for a smart card reader (CCID), which uses
  no kernel module, as long as `pcscd` and `libccid` are installed.
- **Device activity** (a card in the main window): the computer on the left, each device on the right and, between
  them, a thread along which particles travel in the real direction of the data: blue from the computer to the
  device, green from the device to the computer. The more particles, the higher the flow (on a logarithmic scale, so
  that both 1 KB/s and 100 MB/s are visible). The card sits in a **bottom panel**. Under it, fixed to the bottom edge of the window, are the **tabs**, side by side
  like the sheets of a spreadsheet: they never move, and pressing one slides its card up (pressing the open one folds
  it away). The choice is remembered, and only one card is open at a time. Without special permissions it measures what the kernel lets
  user space read: the **real bytes**, with their direction, for disks, network adapters and Bluetooth; the
  throughput of an **audio** stream while it plays or records; and, for everything else (mice, keyboards,
  cameras…), the device's **activity** (requests per second), without bytes or real direction: each request travels
  towards the device (blue) and its response comes back (green). It can be hidden in *Settings*.
- **Free USB ports** (a card in the same bottom panel, with its own tab next to the activity one): the ports of the
  computer and of the hubs plugged into it that have **nothing plugged in**, and of **what type** each
  one is: USB 2.0 (480 Mb/s), USB 3.0 (5 Gb/s), USB 3.1 (10 Gb/s)… The ports in use are not repeated here: each one is
  described in the card of the device plugged into it (type of port, speed it is running at, place), and when a free
  port gets occupied it moves from this card to that device's own card. The header still counts how many are free out
  of the total. The USB 2 and USB 3 halves of one connector are
  shown as a single port. Where the firmware says where a port is (rear, front, left…) that is shown too. It reads
  `/sys/bus/usb/devices`, with no special permissions. The shape of the connector (A or C) is not reported by the
  computer, so the type is the speed the port supports. Ports wired inside the computer (a built-in camera or
  Bluetooth) are left out, since they cannot be used. The computer cannot say which of its ports have a real
  connector on the board (the chipset declares all its USB lines and the firmware marks them all as pluggable, and
  some are only used inside the computer), so a port is shown, and counted, only once something has been seen plugged
  into it (the service notes it even with the window closed); from then on it stays, free or not. A port that has never
  been used is not shown, and the card says how many there are. There is nothing to tick: a port that has been used is
  a port. Each port, in its free tile or in the card of its device, has a **Location** (front or rear): the one the firmware declares, when it does (many boards only
  do it for some ports), or the one you choose.
- **Could be better connected** (a card that only appears when there is something to say): devices that work below
  what they could. Without administrator rights it is not possible to read whether a device really is USB 3, so it
  goes by clues (the USB 2.1 version in its descriptor, its name, being a drive) and says "may be": a drive that
  looks like USB 3 working at USB 2.0 speed in a port that only supports USB 2.0 (and which USB 3 ports are free), or
  in a USB 3 port (then the cable is the usual culprit), and drives or cameras working at USB 1.1 speed. Mice and
  keyboards never get advice: they do not need the speed.
- **Hubs and docking stations**: the card of a hub shows, as a **tree**, everything plugged into it (and into the hubs
  plugged into it), with how many of its ports are in use; a USB 3 hub, which the system sees as two hubs, is shown
  as one. In its details, *What this hub offers* lists what it carries inside (those devices are marked by the hub
  itself as built in): **Ethernet** (link, speed, MAC address, driver), **video outputs** (HDMI, DisplayPort, VGA, DVI…
  with the monitor connected and its resolution, read from its EDID), **audio** and **storage**, and the *Drivers and
  applications* tab covers them too: a dock with DisplayLink video, which the kernel cannot drive by itself, says
  that it needs evdi and DisplayLink's software and offers both. Names come from the device's own descriptor when
  usb.ids only knows the generic name of its chip («USB2.0 Hub»). What USB cannot tell is said instead of guessed:
  the outputs of a USB-C dock that use DisplayPort over the cable belong to the graphics card, and the ones DisplayLink
  creates belong to its own driver, so they may not show up in the hub's details. `confusb --list` prints the tree.
- **Device details** (a subwindow without the logo, always on top of the main window, which cannot be used while it is
  open; there is only one at a time and *Back* closes it):
  - *Information*: descriptors, VID/PID, speed, power draw, interfaces and endpoints, kernel driver and modules,
    `/dev` nodes, power state, udev properties and `lsusb -v`. Everything can be copied.
  - *Drivers and applications*: the state of the driver in the kernel, the **related applications**, packages
    recommended by USB class and manufacturer (with an install button through `pkexec` and the distribution's package manager), fwupd support and
    links to the manufacturer's website. The related applications are chosen by what the device **is** (a webcam, a
    card reader, a drive, a Bluetooth adapter…), never by the words of its name: first the ones **installed** on the
    computer that are meant for it (Snapshot or Cheese for a webcam, the Bluetooth settings for a Bluetooth adapter…,
    each with an *Open* button) and, if there is none, the most suitable ones that **Software** offers (checked
    against the catalog of the computer, so nothing the distribution does not have is suggested) with a button to
    open their page in Software and another to search there. A device with no associated application (a phone, a hub)
    shows none: no application is listed just to list one. Installed applications can also be launched or tried from
    the window itself (e.g. list the readers and certificates of a DNIe reader).
- **More data from the device itself** ("probes"): what is not in sysfs or udev is asked of the device. On an
  **Android phone** with USB debugging enabled and authorized for this computer, `adb` is used to read the commercial
  name, model, Android version and security patch, processor, RAM, screen, battery (level, status, health,
  temperature, voltage) and internal storage; this needs `adb` (`sudo apt install adb`). If the phone is already
  mounted over MTP, its storage is shown as well. For **any** device the full udev attribute tree is added. When
  something cannot be read, a hint says what to do ("Install adb…", "Accept USB debugging on the phone…"). confusb
  mounts nothing, and if it has to start the `adb` server to query it, it stops it again. `confusb --dump DEV`
  prints everything in the terminal.
- **Camera check** (at the top of *Drivers and applications*, for cameras only): the kernel recognising a camera is
  not enough for it to work in applications. GNOME Camera, Cheese and web browsers do not open `/dev/video0`: they
  ask the system for the camera through the camera portal, which only shows them what PipeWire offers and what
  WirePlumber lets them see. If any link of that chain fails the symptom is the same ("No camera found"), so confusb
  checks them one by one: the kernel creates `/dev/videoN`, your user can open it, PipeWire and WirePlumber are
  running, PipeWire offers the camera and, finally, **what an application actually sees** (it asks the portal for the
  PipeWire connection, as GNOME Camera does, and looks at which cameras it shows). Each failure comes with a fix
  behind a button: *Start PipeWire and WirePlumber*, *Restart WirePlumber* (almost always enough; it interrupts the
  sound for about a second and it resumes by itself) or *Restart PipeWire too* (it interrupts the sound and some
  applications may need to be restarted). It then checks again and tells you the result. The case that motivated it:
  the camera worked in the system and PipeWire had it, but WirePlumber gave the applications no access and none
  of them could see it until it was restarted. If the driver or the permissions are missing, it explains what to
  do. Everything is done without administrator rights, only with the services of your session.
  Optionally (*Settings › Check cameras and fix them when they do not work*, off by default) the service does it
  by itself when the session starts and when a camera is plugged in: if all is well it says nothing; if it has to
  start the services or restart WirePlumber it does so and tells you in a notification; if it cannot fix the
  problem, or sound is playing (restarting WirePlumber would cut it for a second), it only warns you and leaves it
  to you. PipeWire is never restarted automatically.
- **Configuration** (tab): can the device be configured? It gives a verdict (*Configurable*, *Maybe configurable*,
  *System settings* or *Not configurable*) with its reasons, which come from objective tests that do not touch the
  device: the HID descriptor (a manufacturer-specific report channel is where gaming-mouse software stores DPI,
  buttons and lighting), the camera (V4L2) and audio (ALSA) controls with their current values, whether libratbag
  (Piper), Solaar or OpenRazer support it (their lists are bundled: you do not need to install them to find out) and
  the system settings (mouse, keyboard, printer, Bluetooth, network…). It adds the tools that help and whether
  they are installed, and the HID analysis in case you want to see the evidence. Each card in the list shows the
  verdict.
- **Settings** (the "🎨 Settings" button of the main window; it applies to all windows): card opacity and
  corners, a **glass effect** (the cards show the blurred background image behind them, with an adjustable blur),
  title colour, frame (highlighted, subtle or none), shadow, the "View information →" footer, showing the
  activity card and the free USB ports card, **main window background** (the circuit-board image or a solid colour of your choice; the other
  windows have a plain background; with a solid colour the theme switches to light or dark, whichever reads
  better on it) and what to do when a device is connected (notification, open a window or nothing; only new
  devices; open storage drives; check and fix cameras). Changes show immediately and are saved in
  `~/.config/confusb/ajustes.json`.

## When confusb appears on connection

confusb does not pop up on every connection. When a device is plugged in it checks, in this order:

1. **That your session is the one in front.** With several users logged in at once ("switch user"), all sessions
   receive the same system notice; only the active one reacts.
2. **Whether the device was already known and working**: then it does not appear. Known devices are recorded in
   `~/.local/share/confusb/dispositivos.json` (on the first start, those already connected are recorded). If a
   known device loses its driver, it does warn you.
3. **If it is the first time**: it offers to open the information with a notification (a *View information*
   button), or opens the window directly if that was chosen in "Settings".
4. **If it is a storage drive**: it waits for the system to mount it and opens it with the default application for
   drives (the file manager, or the one for its content type if configured in GNOME). If GNOME already opens it by
   itself (*Settings › Removable Media*), confusb does not open it again.

What has been offered and is still pending also appears inside the application, in the **Notices** card of the
main window (with *View information* and *Dismiss*). Opening the window withdraws the system notifications, and
with them the icon counter; a notice expires by itself if the device is disconnected.

The last two rules can be changed in "Settings", which also has a button to forget the known devices. For storage
drives it shows the **capacity**, the model, the partition table and, per partition, the file system, the label,
the free space and where it is mounted.

The look is that of Contabilizando (another application by the same author): midnight blue with a gradient and
the brand logo (a hexagon with the USB symbol and a pulse) as a watermark over hardware motifs (printed-circuit
tracks, chips and connectors), a header with an emblem, pill-shaped navigation, cards, a bottom bar with a label
and frosted-glass sub-windows. It follows the system light or dark theme, and the buttons use the system accent
colour.

## Languages

confusb speaks the official languages of the countries of Europe: Albanian, Belarusian, Bosnian, Bulgarian, Croatian,
Czech, Danish, Dutch, English, Estonian, Finnish, French, German, Greek, Hungarian, Icelandic, Irish, Italian,
Latvian, Lithuanian, Luxembourgish, Macedonian, Maltese, Montenegrin, Norwegian (Bokmål), Polish, Portuguese,
Romanian, Russian, Serbian, Slovak, Slovenian, Spanish, Swedish, Turkish and Ukrainian. It is changed with the
drop-down in the top right corner of the main window (flag and abbreviation, "🇪🇸 ES"); the window reopens in the
chosen language and the choice is remembered. By default it uses the system language, or English if there is none.

The texts in the code are in English and the translations are the `po/<code>.po` files (gettext). Spanish is the
author's original; **all the other translations were generated by an AI and are pending review by native
speakers**: corrections are welcome (just edit the `.po` file and open a pull request). The command-line help is
only translated into Spanish.

    tools/i18n.py extract   # regenerate po/confusb.pot from the code
    tools/i18n.py merge     # update the .po files with the new texts
    tools/i18n.py check     # validate the .po files (syntax and {placeholders})
    tools/i18n.py compile   # compile to locale/<language>/LC_MESSAGES/confusb.mo (needs gettext)

When run from the source tree the `.po` files are read directly, without compiling.

## Compatibility

- **Tried on:** Debian 13 «trixie» with GNOME on Wayland (Python 3.13, GTK 4.18, libadwaita 1.7). It is the only
  system it has been tested on.
- **What it needs:** Linux with systemd and udev, Python 3.11 or later, GTK 4.14 or later (the activity graph uses
  `Gsk.PathBuilder`), libadwaita 1.x, PyGObject, the GUdev typelib and `usbutils`.
- **Debian and derivatives** that meet that (Ubuntu 24.04 or later, Linux Mint 22 or later…) should work with the
  `.deb`, but have not been tried. Debian 12 and Ubuntu 22.04 ship a GTK older than 4.14 and are not supported.
- **Other distributions** (Fedora, Arch, openSUSE…): there is no published package yet. The recipes to build one are
  in `packaging/`: a `.rpm` spec for Fedora and openSUSE and a `PKGBUILD` for Arch (the same three packages as in
  Debian), described in [docs/otras-distribuciones.md](docs/otras-distribuciones.md) (in Spanish). It can also be run
  from the source tree (see below) with the equivalent dependencies. Everything that reads the system (devices, descriptors, ports,
  activity, camera check, configuration) does not depend on the distribution. Looking for and installing packages uses
  the distribution's own manager: `apt`, `dnf`, `pacman` or `zypper`, chosen from `/etc/os-release`
  (`CONFUSB_GESTOR=apt|dnf|pacman|zypper|none` forces one). The knowledge of what each device needs is written with
  Debian package names and translated to the ones of the other distributions; a package a distribution does not have
  (those only in AUR, for example) is shown as «Not in the repositories». On immutable systems (Silverblue, Bazzite…) it
  says what is missing but does not offer to install it.
- **Run in containers** of Fedora 45 (Python 3.15), Arch Linux (3.14) and openSUSE Tumbleweed (3.13), all with GTK 4.24
  and libadwaita 1.10: the whole test suite passes there (the windows on a virtual screen, except one animation test
  that needs the frame clock of a real one), `dnf`, `pacman` and `zypper` were queried and used to install a package,
  and the main window was drawn. The three packages were also built there and installed on a clean system (they
  start, the service units work, `rpmlint` and `namcap` are clean). It has not been tried on a real desktop of those
  distributions, with real USB devices, or with the service running on a user session.
- **Flatpak:** `packaging/flatpak/` has a manifest. It is a sandbox with no way out to the system, so it shows
  the same devices, descriptors, drivers, ports, storage and activity, but it cannot install packages, open the
  system's applications, reopen as administrator or offer the web access for servers, and `lsusb` shows no vendor or
  class names. Without access to the udev events, the service looks for plugged and unplugged devices every 2 seconds.
  It builds and runs, and its windows were drawn; a real plug and unplug with its service has not been tried. Details
  and permissions in [docs/otras-distribuciones.md](docs/otras-distribuciones.md#flatpak). Not published (no Flathub).
- **Desktop:** designed for GNOME; other desktops have not been tried.

## Installation

**With apt (Debian 13 and derivatives; recommended)**, from the author's signed
[APT repository](https://github.com/masebastia/apt), which is updated with `apt upgrade`:

    sudo install -d -m 0755 /usr/share/keyrings
    sudo curl -fsSL -o /usr/share/keyrings/masebastia-archive-keyring.gpg \
        https://masebastia.github.io/apt/masebastia-archive-keyring.gpg
    echo "deb [signed-by=/usr/share/keyrings/masebastia-archive-keyring.gpg] https://masebastia.github.io/apt stable main" \
        | sudo tee /etc/apt/sources.list.d/masebastia.list
    sudo apt update && sudo apt install confusb          # a desktop: the application with its windows
    sudo apt update && sudo apt install confusb-web      # a server without a screen: the web access (see below)

**On a server, installing the package is not enough**: the web access does not listen on any port until the
administrator enables it, and there is a manual step in the firewall and another one for HTTPS. All of them are
listed, one by one, in [Web access for servers](#web-access-for-servers).

**It is the same repository for the desktop and for the server**: it is added the same way (over ssh on a server
without a screen) and only the package you install changes.

`confusb-web` does not install the graphical toolkit: it only needs `confusb-common`, which has the command line and
the knowledge about the devices (the desktop application depends on it too).

You can also download the stand-alone `.deb` files from the [latest release](https://github.com/masebastia/confusb/releases/latest)
and install them with `sudo apt install ./confusb*_all.deb`.

**From the source code:**

    ./install.sh              # service (systemd --user) + a "confusb" entry in the applications menu
    ./install.sh --uninstall

Dependencies (already present on Debian with GNOME): `python3-gi`, `gir1.2-gtk-4.0`, `gir1.2-adw-1`,
`gir1.2-gudev-1.0`, `usbutils`, `pkexec`. The equivalent ones elsewhere: on Fedora `python3-gobject`, `gtk4`,
`libadwaita`, `libgudev`, `usbutils`, `polkit`; on Arch `python-gobject`, `gtk4`, `libadwaita`, `libgudev`, `usbutils`,
`polkit`; on openSUSE `python3-gobject`, `typelib-1_0-Gtk-4_0`, `typelib-1_0-Adw-1`, `typelib-1_0-GUdev-1_0`, `usbutils`,
`polkit` and `glycin-loaders` (without it GTK cannot draw the SVG background and logo). All of them install on a clean
container of each distribution. The device icons are emojis: a desktop has an emoji font, a minimal system may not.

## Two processes: service and window

- The **service** (`confusb` without arguments, started by systemd with the graphical session) watches the USB
  devices and decides what to do. It does not load GTK, so it is small (about 30 MB) and keeps running all the time.
- The **window** (`confusb --devices` or `--show`, or the menu entry) is a separate process: when the last window
  is closed it exits and leaves the memory. When the service has to open it (when a notification is clicked or with
  the "open a window" setting) it launches it as a separate process. Pending notices are passed from one to the
  other in `~/.local/share/confusb/avisos.json`, and the window asks the service to withdraw the notifications.

Right after installing the package the service is enabled but does not start until the next login: that is why,
when the window is opened, if the service is enabled and stopped the window starts it itself (if you disabled it
with `systemctl --user disable`, it does not touch it).

After upgrading the package, restart the service so that it uses the new version:
`systemctl --user restart confusb.service` (or log out and in again).

## Web access for servers

On a server without a screen, confusb can be used from a web browser. It is a separate package, `confusb-web`, so a
desktop does not get it. The package installs and activates a **system** service, `confusb-web.service` (different
from the desktop one, `confusb.service`, which is a user service), but it **does not open any port until the
administrator enables the web access**. While it is off it only watches `/etc/confusb/web.json` and uses about 20 MB.

### Setting it up, step by step

This is what the administrator of the server has to do. You need a Debian 13 server (or a derivative) of amd64 or
arm64 architecture and a user with `sudo`. **Every step is necessary**: if one is skipped, the page does not open. Steps
5 and 6 are about security; step 6 can be replaced by an SSH tunnel (see below).

**1. Log into the server over ssh.**

**2. Add the APT repository**, the same one as on a desktop. If `curl` is not installed (a minimal server may not have
it), first `sudo apt install curl ca-certificates`:

    sudo install -d -m 0755 /usr/share/keyrings
    sudo curl -fsSL -o /usr/share/keyrings/masebastia-archive-keyring.gpg \
        https://masebastia.github.io/apt/masebastia-archive-keyring.gpg
    echo "deb [signed-by=/usr/share/keyrings/masebastia-archive-keyring.gpg] https://masebastia.github.io/apt stable main" \
        | sudo tee /etc/apt/sources.list.d/masebastia.list
    sudo apt update

Use only one way of adding the repository (this one, or the `.sources` file from the README of the APT repository),
not both: apt warns about a duplicated source. The repository has packages for amd64 and arm64; on other
architectures (a 32-bit Raspberry Pi, for example) apt will not find them.

**3. Install `confusb-web`**, and not `confusb`, which is the application with windows and pulls in GTK and libadwaita:

    sudo apt install confusb-web

The service is active, but it **does not listen on any port yet**.

**4. Enable the web access on the network:**

    sudo confusb --web enable --listen 0.0.0.0 --port 8420

Without `--listen` it only listens on the server itself (`127.0.0.1`) and from another computer the connection is
refused. Nothing has to be restarted: the service reads its configuration again every few seconds. `--listen ::` is for
IPv6. To leave it local again: `sudo confusb --web enable --listen 127.0.0.1` (`enable` only changes what you tell it).

**5. Open the port in the firewall, by hand.** If the server has a firewall, the port (8420/tcp, or the one in
`--port`) has to be allowed **only from the local network**, and **the administrator of the server or of the network
has to do it**. confusb **does not open or change firewalls, and will not**: it is a delicate part of the system and the
responsibility of touching it belongs to whoever administers it, not to a program. What it does is warn: `--web
enable`, `--web status` and the Settings dialog say that this step is missing, which port it is, and give the command
with the network of the server. Change the network and the interface for yours:

    sudo ufw allow from 192.168.1.0/24 to any port 8420 proto tcp
    sudo firewall-cmd --permanent --add-rich-rule='rule family="ipv4" source address="192.168.1.0/24" port port="8420" protocol="tcp" accept' && sudo firewall-cmd --reload
    # nftables: a rule like this in the input chain (the names of the table and the chain depend on your setup)
    #   iifname "eth0" ip saddr 192.168.1.0/24 tcp dport 8420 accept

If the server has no active firewall, there is nothing to do. **Do not open it to the Internet.** A server that is also a
router has several interfaces: the rule must be on the one facing your local network.

**6. Turn on HTTPS (recommended).** Without a certificate, the password travels in clear text over the network. With
`openssl` you can create a certificate of your own valid for the IP and the name of the server (change them for
yours; it has no passphrase because the service cannot ask for it):

    sudo openssl req -x509 -newkey rsa:3072 -sha256 -days 825 -nodes \
      -keyout /etc/confusb/web.key -out /etc/confusb/web.crt \
      -subj "/CN=confusb-web server" \
      -addext "subjectAltName=IP:192.168.1.10,DNS:server"
    sudo chmod 600 /etc/confusb/web.key
    sudo chmod 644 /etc/confusb/web.crt

And tell confusb in `/etc/confusb/web.json` (this adds the two paths and keeps the rest). The certificate and the key
must be outside `/home`, because the service cannot read home folders:

    sudo python3 - <<'PY'
    import json
    p = "/etc/confusb/web.json"
    d = json.load(open(p))
    d["certificado"] = "/etc/confusb/web.crt"
    d["clave"] = "/etc/confusb/web.key"
    json.dump(d, open(p, "w"), indent=2)
    PY
    sudo confusb --web status        # must say "encrypted (HTTPS)"

With a certificate, the service speaks **only** HTTPS on that port: an `http://` address fails. If you do not set it, it
is HTTP and you enter with `http://`. Renew the certificate before it expires (825 days); if it is missing or cannot be
read, the service says so in the log (`journalctl -u confusb-web`) and tries again.

**7. Open the page.** On the server, `sudo confusb --web url` gives the address with the password. Type it in the
browser of the administrator's computer **with the right protocol** (`https://` if you did step 6, `http://` if not):

    https://192.168.1.10:8420/#token=…

The address uses the IP of the server. (Version 0.2.16 writes the name of the server instead, which another computer
almost never resolves: replace it with its IP, which `ip -4 -br addr` shows.) The password goes after the `#` and the
browser does not send it to the server; it can also be seen with `sudo confusb --web token`.

With a certificate of your own, the browser warns about a "potential security risk" because no authority knows it: the
encryption works all the same. To be sure that it is yours, compare the fingerprint that the browser shows
("Advanced", "View certificate") with the one of the server, `openssl x509 -in /etc/confusb/web.crt -noout
-fingerprint -sha256`, and if they match, accept the exception. The browser remembers it until you renew the certificate.

**8. If it does not open**, look at how it fails:

| What you see | Probable cause |
|---|---|
| "Unable to connect" / connection refused | The web access is not enabled (`sudo confusb --web status` says "disabled"), or it listens only locally (`sudo ss -ltnp \| grep 8420` shows `127.0.0.1` instead of `0.0.0.0`): repeat step 4. Or the IP is not the server's (a router's, for example). |
| The page never finishes loading (timeout) | The firewall drops the port, or the rule does not include your network or is on another interface: step 5. |
| "SSL received a record that exceeded the maximum permissible length" (Firefox), "wrong version number" | You typed `https://` and the service runs without a certificate: use `http://` or do step 6. |
| The page does not load with `http://` and there is a certificate | With a certificate only `https://` works. |
| Certificate warning | Normal with a certificate of your own: see step 7. |

`sudo confusb --web status`, `systemctl status confusb-web` and `sudo journalctl -u confusb-web -n 30` help too.

**Without opening any port**, with an SSH tunnel: `sudo confusb --web enable` (local only) and, from your computer,
`ssh -L 8420:127.0.0.1:8420 server`; then open `http://localhost:8420/`. Steps 5 and 6 are not needed.

It can also be enabled from the **Settings** dialog of the desktop window (section *Web access*), which asks for
administrator rights. The page shows the connected devices and all their detail (with the full output of `lsusb -v`,
because the service runs as root), the USB ports and their tips, the live activity of each device, the processor and
the RAM, a log of connections and disconnections (which is kept even if nobody has the page open) and the same
suggestions of drivers and applications as the window.

### What you need to know

- **Only a privileged user can use it.** Everything asks for a password (a random token in
  `/etc/confusb/web.token`, mode `0600`, readable only by root), also when used locally. `sudo confusb --web token`
  shows it; `sudo confusb --web new-token` changes it and closes every open session. After five wrong passwords, that
  address has to wait a minute.
- **Reading and actions.** The page can also install what confusb suggests (apt packages, Flatpak applications) and
  run its read-only diagnostics, **as root**. That is remote administration: treat the password as root's. The browser
  never sends a command: only the identifier of an action that the server offered it (packages that came out of the
  search); they run one at a time and are recorded in the log (`journalctl -u confusb-web`). To make the page read-only:
  `sudo confusb --web actions-off` (allowed again with `actions-on`). The same switch covers the one thing the page
  writes about the server itself: where each USB port is (front or rear), chosen in the "Location" selector, and the
  language of the page.
- **Language and appearance.** The language selector of the page's header is the one of the window, but it changes the
  language **of the service** (the same as `confusb --web enable --lang`): it is saved in `/etc/confusb/web.json` and
  everything the server translates (the suggestions, what each device offers) changes with it, for everyone who has
  the page open. The **Settings** button opens the same options as the window's dialog that make sense in a page: the
  cards (opacity, corners, glass effect and blur, title color, frame, shadow, the "View information →" footer, whether
  to show the activity and free-ports panels) and the background (the circuit board or a solid color; with a solid color
  the dark or light theme is chosen to read on it, with the same calculation as the window). These are saved by **each
  browser** (`localStorage`) and sent nowhere. What is about the desktop session is not in the page: what to do when a
  device is connected, the cameras and the web access itself.
- **USB ports.** As in the window, the "Free USB ports" panel lists the ports that something has been plugged into at
  least once: the computer declares USB lines that have no connector, and they only show by being used. The service
  learns them by itself and remembers them in `/var/lib/confusb/puertos.json`, so on a server that has just been
  installed the list fills up as devices are plugged in and out (the panel says how many ports have not been used yet).
  The card of each device says which port it is plugged into, at what speed it works and where the port is.
- **The detail of a device** opens like the secondary window of the desktop: «Information» (what the device offers,
  identification, descriptors, system, topology, interfaces and raw data), «Drivers and applications» and
  «Configuration», with a «Copy» button that puts all the information on the clipboard. A **hub** is one card with what
  hangs from it as a tree (the two halves of a USB 3 hub, which the system sees as two hubs, are one card), and each
  row opens the detail of that device. On opening a detail, the service asks the device itself what the system does
  not know (the phone through ADB, the MTP storage, the udev attributes); it does it **as root**, like the window
  does as a user, and it can take a few seconds, shown as «Searching…». The note about video outputs of docks, which
  points to the Displays settings of the desktop, is not shown on the page.
- `sudo confusb --web disable` closes the port again (without restarting anything). `confusb --web status` says how it
  is. The state is in `/etc/confusb/` and `/var/lib/confusb/`; both are removed when the package is purged.
- When the package is upgraded, the service restarts by itself and keeps its configuration.

Tested on Debian 13: installed from this repository on a real server, opened from another computer of the local network
with Firefox, over HTTP and over HTTPS with a certificate of its own, with an nftables rule written by hand. **Not
tested**: the ufw and firewalld commands above on a real firewall, IPv6, or other distributions (the package is only for
Debian and derivatives). The sections of the page that depend on system tools (apt, Flatpak, fwupd) only appear if they
exist.

## Command-line use

    python3 -m confusb --devices         # window with the connected devices
    python3 -m confusb --show 058f:9540  # details of one (1-5, VID:PID or sysfs path)
    python3 -m confusb --list            # list devices
    python3 -m confusb --dump 1-5        # full dump as text
    python3 -m confusb --web status      # web access for servers (see above)

The knowledge base (which packages and applications correspond to each USB class or manufacturer) is in
`confusb/kb.py`; adding a device is adding an entry. The lists of devices supported by libratbag, Solaar and
OpenRazer (`confusb/soporte.py`) are generated from the Debian packages with `tools/generar_soporte.py`.

## Licence

GPL-3.0-or-later. See [LICENSE](LICENSE).
