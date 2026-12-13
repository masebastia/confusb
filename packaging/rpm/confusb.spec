# SPDX-License-Identifier: GPL-3.0-or-later
#
# confusb for Fedora, openSUSE and other RPM distributions. Three packages, as
# in Debian: confusb-common (no GTK: the command line, the knowledge about USB
# devices, the translations and the manual page), confusb (the desktop
# application) and confusb-web (the web access, for servers). Which module goes
# in which package is what debian/*.install says, and tests/test_empaquetado.py
# keeps this file list from drifting away from it.
#
# Build (with rpm-build, and rpmdevtools on Fedora):
#   git archive --prefix=confusb-VERSION/ -o ~/rpmbuild/SOURCES/confusb-VERSION.tar.gz vVERSION
#   rpmbuild -ba packaging/rpm/confusb.spec
%global app_id es.masebastia.confusb

Name:           confusb
Version:        0.2.17
Release:        1%{?dist}
Summary:        USB device information and driver finder for the desktop
License:        GPL-3.0-or-later
URL:            https://github.com/masebastia/confusb
Source0:        %{url}/archive/refs/tags/v%{version}.tar.gz#/%{name}-%{version}.tar.gz
BuildArch:      noarch

BuildRequires:  python3-devel
BuildRequires:  gettext
BuildRequires:  systemd-rpm-macros
BuildRequires:  desktop-file-utils
%if 0%{?suse_version}
BuildRequires:  AppStream
%else
BuildRequires:  appstream
%endif
%if 0%{?suse_version}
BuildRequires:  python3-pip
BuildRequires:  python3-setuptools
BuildRequires:  python3-wheel
%else
BuildRequires:  pyproject-rpm-macros
%endif
# Para las pruebas (%%check): lo mismo que necesita el programa, y udev
BuildRequires:  python3-gobject
BuildRequires:  usbutils
BuildRequires:  kmod
%if 0%{?suse_version}
BuildRequires:  udev
BuildRequires:  typelib(Gtk) = 4.0
BuildRequires:  typelib(Adw) = 1
BuildRequires:  typelib(GUdev) = 1.0
BuildRequires:  typelib(Graphene) = 1.0
%else
BuildRequires:  systemd-udev
BuildRequires:  gtk4
BuildRequires:  libadwaita
BuildRequires:  libgudev
BuildRequires:  graphene
%endif

Requires:       confusb-common = %{version}-%{release}
%if 0%{?suse_version}
Requires:       typelib(Gtk) = 4.0
Requires:       typelib(Adw) = 1
Requires:       typelib(GUdev) = 1.0
Requires:       typelib(Graphene) = 1.0
# GTK 4.20 and later draw the SVG background and the logo through glycin
Requires:       glycin-loaders
Suggests:       pipewire-tools
%else
Requires:       gtk4
Requires:       libadwaita
Requires:       libgudev
Requires:       graphene
Suggests:       pipewire-utils
%endif
Recommends:     polkit

%description
confusb watches the USB connections. The first time a device is plugged in it
offers everything the system knows about it: descriptors, interfaces, kernel
driver and modules, device nodes, power state, udev properties, the full lsusb
output and, for storage drives, capacity and partitions. It also looks for the
driver and the applications needed to use the device (a built-in table by USB
class and manufacturer, the applications installed on the computer, fwupd
firmware support) and shows what is already installed.

This is the desktop application: the windows, the user service that watches
the USB connections and notifies, the icon and the metadata. The watching
service is small and does not load the toolkit; the windows are a separate
process that leaves the memory when closed.

%package common
Summary:        USB device information and driver finder (common files)
Requires:       python3-gobject
Requires:       usbutils
Requires:       kmod
%if 0%{?suse_version}
Requires:       udev
%else
Requires:       systemd-udev
%endif
Suggests:       android-tools
Suggests:       flatpak
Suggests:       fwupd

%description common
The part of confusb that does not need a graphical toolkit: the command line
(confusb --list, --dump, --version), the knowledge about USB devices, the
search for drivers and applications, the translations and the manual page.

Install confusb for the desktop application, or confusb-web to see the devices
from a web browser on a server.

%package web
Summary:        USB devices in the web browser, for servers
Requires:       confusb-common = %{version}-%{release}

%description web
A system service that shows what confusb knows about the USB devices of a
computer without a screen: the devices and their full detail, the USB ports,
the live activity, the processor and the RAM, the log of connections and the
suggested drivers and applications.

The service starts with the package but opens no port until the web access is
enabled with "confusb --web enable". By default it listens only on this
computer, and it always asks for a password (a token only root can read). It
does not need a graphical toolkit.

%prep
%autosetup -n %{name}-%{version}

%if ! 0%{?suse_version}
%generate_buildrequires
%pyproject_buildrequires
%endif

%build
%if 0%{?suse_version}
# The pyproject macros of openSUSE build for every "flavor" of Python; here there is one, the system's
python3 -m pip wheel --no-deps --no-build-isolation --wheel-dir build .
%else
%pyproject_wheel
%endif

%install
%if 0%{?suse_version}
python3 -m pip install --no-deps --no-build-isolation --no-index --no-compile --root %{buildroot} --prefix %{_prefix} build/confusb-*.whl
# RPM resets the date of the .py files at the end, so the byte-code must not depend on it
python3 -m compileall -q --invalidation-mode unchecked-hash -d %{python3_sitelib}/confusb %{buildroot}%{python3_sitelib}/confusb
%else
%pyproject_install
%endif

# Translations: the .po catalogues, compiled
for po in po/*.po; do
    lang=$(basename "$po" .po)
    install -d "%{buildroot}%{_datadir}/locale/$lang/LC_MESSAGES"
    msgfmt --check-format -o "%{buildroot}%{_datadir}/locale/$lang/LC_MESSAGES/%{name}.mo" "$po"
done
%find_lang %{name}

install -Dpm 0644 data/confusb.1 %{buildroot}%{_mandir}/man1/confusb.1
# The units live in data/ (debian/ links to them): one source of truth for every package format
install -Dpm 0644 data/confusb.user.service %{buildroot}%{_userunitdir}/confusb.service
install -Dpm 0644 data/confusb-web.service %{buildroot}%{_unitdir}/confusb-web.service
install -Dpm 0644 data/%{app_id}.desktop %{buildroot}%{_datadir}/applications/%{app_id}.desktop
install -Dpm 0644 data/%{app_id}.servicio.desktop %{buildroot}%{_datadir}/applications/%{app_id}.servicio.desktop
install -Dpm 0644 data/%{app_id}.metainfo.xml %{buildroot}%{_datadir}/metainfo/%{app_id}.metainfo.xml
install -Dpm 0644 confusb/recursos/icono.svg %{buildroot}%{_datadir}/icons/hicolor/scalable/apps/%{app_id}.svg

%check
desktop-file-validate %{buildroot}%{_datadir}/applications/%{app_id}.desktop
desktop-file-validate %{buildroot}%{_datadir}/applications/%{app_id}.servicio.desktop
appstreamcli validate --no-net %{buildroot}%{_datadir}/metainfo/%{app_id}.metainfo.xml
# The tests look for the package names of Debian (apt) so that they do not depend on the
# distribution of the build, and use their own configuration folder
export CONFUSB_GESTOR=apt XDG_CONFIG_HOME=$PWD/.pruebas-config PYTHONPATH=$PWD
%{__python3} -m unittest discover -s tests

%post
# As the Debian package does: the user service is enabled for every user (it starts with the graphical session)
if [ "$1" -eq 1 ]; then
    systemctl --global enable confusb.service >/dev/null 2>&1 || :
fi

%preun
if [ "$1" -eq 0 ]; then
    systemctl --global disable confusb.service >/dev/null 2>&1 || :
fi

%if 0%{?suse_version}
%pre web
%service_add_pre confusb-web.service
%endif

%post web
%if 0%{?suse_version}
%service_add_post confusb-web.service
%endif
# As the Debian package does: the service starts with the package (it opens no port until web access is enabled)
if [ "$1" -eq 1 ] && [ -d /run/systemd/system ]; then
    systemctl enable --now confusb-web.service >/dev/null 2>&1 || :
fi

%preun web
%if 0%{?suse_version}
%service_del_preun confusb-web.service
%else
%systemd_preun confusb-web.service
%endif

%postun web
%if 0%{?suse_version}
%service_del_postun confusb-web.service
%else
%systemd_postun_with_restart confusb-web.service
%endif

%files common -f %{name}.lang
%license LICENSE
%doc README.md README.es.md
%{_bindir}/confusb
%{_mandir}/man1/confusb.1*
%{python3_sitelib}/confusb-%{version}.dist-info/
%dir %{python3_sitelib}/confusb
%dir %{python3_sitelib}/confusb/__pycache__
%dir %{python3_sitelib}/confusb/recursos
%{python3_sitelib}/confusb/recursos/icono.svg
%{python3_sitelib}/confusb/recursos/logo.svg
%{python3_sitelib}/confusb/__init__.py
%{python3_sitelib}/confusb/__pycache__/__init__.cpython-*.pyc
%{python3_sitelib}/confusb/__main__.py
%{python3_sitelib}/confusb/__pycache__/__main__.cpython-*.pyc
%{python3_sitelib}/confusb/actividad.py
%{python3_sitelib}/confusb/__pycache__/actividad.cpython-*.pyc
%{python3_sitelib}/confusb/almacenamiento.py
%{python3_sitelib}/confusb/__pycache__/almacenamiento.cpython-*.pyc
%{python3_sitelib}/confusb/aplicaciones.py
%{python3_sitelib}/confusb/__pycache__/aplicaciones.cpython-*.pyc
%{python3_sitelib}/confusb/cli.py
%{python3_sitelib}/confusb/__pycache__/cli.cpython-*.pyc
%{python3_sitelib}/confusb/color.py
%{python3_sitelib}/confusb/__pycache__/color.cpython-*.pyc
%{python3_sitelib}/confusb/conexion.py
%{python3_sitelib}/confusb/__pycache__/conexion.cpython-*.pyc
%{python3_sitelib}/confusb/configuracion.py
%{python3_sitelib}/confusb/__pycache__/configuracion.cpython-*.pyc
%{python3_sitelib}/confusb/fondosvg.py
%{python3_sitelib}/confusb/__pycache__/fondosvg.cpython-*.pyc
%{python3_sitelib}/confusb/funciones.py
%{python3_sitelib}/confusb/__pycache__/funciones.cpython-*.pyc
%{python3_sitelib}/confusb/i18n.py
%{python3_sitelib}/confusb/__pycache__/i18n.cpython-*.pyc
%{python3_sitelib}/confusb/iconos.py
%{python3_sitelib}/confusb/__pycache__/iconos.cpython-*.pyc
%{python3_sitelib}/confusb/jerarquia.py
%{python3_sitelib}/confusb/__pycache__/jerarquia.cpython-*.pyc
%{python3_sitelib}/confusb/kb.py
%{python3_sitelib}/confusb/__pycache__/kb.cpython-*.pyc
%{python3_sitelib}/confusb/modulos.py
%{python3_sitelib}/confusb/__pycache__/modulos.cpython-*.pyc
%{python3_sitelib}/confusb/paleta.py
%{python3_sitelib}/confusb/__pycache__/paleta.cpython-*.pyc
%{python3_sitelib}/confusb/paquetes.py
%{python3_sitelib}/confusb/__pycache__/paquetes.cpython-*.pyc
%{python3_sitelib}/confusb/preferencias.py
%{python3_sitelib}/confusb/__pycache__/preferencias.cpython-*.pyc
%{python3_sitelib}/confusb/puertos.py
%{python3_sitelib}/confusb/__pycache__/puertos.cpython-*.pyc
%{python3_sitelib}/confusb/resolver.py
%{python3_sitelib}/confusb/__pycache__/resolver.cpython-*.pyc
%{python3_sitelib}/confusb/sandbox.py
%{python3_sitelib}/confusb/__pycache__/sandbox.cpython-*.pyc
%{python3_sitelib}/confusb/sistema.py
%{python3_sitelib}/confusb/__pycache__/sistema.cpython-*.pyc
%{python3_sitelib}/confusb/sondas.py
%{python3_sitelib}/confusb/__pycache__/sondas.cpython-*.pyc
%{python3_sitelib}/confusb/soporte.py
%{python3_sitelib}/confusb/__pycache__/soporte.cpython-*.pyc
%{python3_sitelib}/confusb/udevdb.py
%{python3_sitelib}/confusb/__pycache__/udevdb.cpython-*.pyc
%{python3_sitelib}/confusb/usbinfo.py
%{python3_sitelib}/confusb/__pycache__/usbinfo.cpython-*.pyc
%{python3_sitelib}/confusb/vigilante.py
%{python3_sitelib}/confusb/__pycache__/vigilante.cpython-*.pyc
%{python3_sitelib}/confusb/webconf.py
%{python3_sitelib}/confusb/__pycache__/webconf.cpython-*.pyc

%files
%{python3_sitelib}/confusb/recursos/estilo.css
%{python3_sitelib}/confusb/ajustes.py
%{python3_sitelib}/confusb/__pycache__/ajustes.cpython-*.pyc
%{python3_sitelib}/confusb/app.py
%{python3_sitelib}/confusb/__pycache__/app.cpython-*.pyc
%{python3_sitelib}/confusb/avisos.py
%{python3_sitelib}/confusb/__pycache__/avisos.cpython-*.pyc
%{python3_sitelib}/confusb/camara.py
%{python3_sitelib}/confusb/__pycache__/camara.cpython-*.pyc
%{python3_sitelib}/confusb/componentes.py
%{python3_sitelib}/confusb/__pycache__/componentes.cpython-*.pyc
%{python3_sitelib}/confusb/cristal.py
%{python3_sitelib}/confusb/__pycache__/cristal.cpython-*.pyc
%{python3_sitelib}/confusb/elevar.py
%{python3_sitelib}/confusb/__pycache__/elevar.cpython-*.pyc
%{python3_sitelib}/confusb/fondo.py
%{python3_sitelib}/confusb/__pycache__/fondo.cpython-*.pyc
%{python3_sitelib}/confusb/grafica.py
%{python3_sitelib}/confusb/__pycache__/grafica.cpython-*.pyc
%{python3_sitelib}/confusb/panelinferior.py
%{python3_sitelib}/confusb/__pycache__/panelinferior.cpython-*.pyc
%{python3_sitelib}/confusb/segundoplano.py
%{python3_sitelib}/confusb/__pycache__/segundoplano.cpython-*.pyc
%{python3_sitelib}/confusb/servicio.py
%{python3_sitelib}/confusb/__pycache__/servicio.cpython-*.pyc
%{python3_sitelib}/confusb/ui.py
%{python3_sitelib}/confusb/__pycache__/ui.cpython-*.pyc
%{python3_sitelib}/confusb/vistaarbol.py
%{python3_sitelib}/confusb/__pycache__/vistaarbol.cpython-*.pyc
%{python3_sitelib}/confusb/vistapuertos.py
%{python3_sitelib}/confusb/__pycache__/vistapuertos.cpython-*.pyc
%{_userunitdir}/confusb.service
%{_datadir}/applications/%{app_id}.desktop
%{_datadir}/applications/%{app_id}.servicio.desktop
%{_datadir}/metainfo/%{app_id}.metainfo.xml
%{_datadir}/icons/hicolor/scalable/apps/%{app_id}.svg

%files web
%dir %{python3_sitelib}/confusb/recursos/web
%{python3_sitelib}/confusb/recursos/web/*
%{python3_sitelib}/confusb/web.py
%{python3_sitelib}/confusb/__pycache__/web.cpython-*.pyc
%{python3_sitelib}/confusb/webservicio.py
%{python3_sitelib}/confusb/__pycache__/webservicio.cpython-*.pyc
%{_unitdir}/confusb-web.service

%changelog
* Sun Dec 13 2026 Marcos Sebastiá - 0.2.17-1
- New upstream version (see the Debian changelog for the details).
* Sun Dec 13 2026 Marcos Sebastiá - 0.2.16-1
- New upstream version (see the Debian changelog for the details).
* Sun Dec 13 2026 Marcos Sebastiá - 0.2.15-1
- First RPM package: confusb-common, confusb and confusb-web.
