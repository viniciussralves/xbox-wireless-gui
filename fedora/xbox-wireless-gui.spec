Name:           xbox-wireless-gui
Version:        0.4.2
Release:        1%{?dist}
Summary:        Interface GTK para Xbox Wireless Adapter (xone/xow)
License:        GPL-3.0-or-later
URL:            https://github.com/viniciussralves/xbox-wireless-gui
Source0:        %{name}-%{version}.tar.gz

BuildArch:      noarch
BuildRequires:  gettext
BuildRequires:  python3-evdev
BuildRequires:  python3-cairo
BuildRequires:  python3-gobject
BuildRequires:  gtk4
BuildRequires:  libadwaita
BuildRequires:  gobject-introspection
BuildRequires:  desktop-file-utils
BuildRequires:  appstream
BuildRequires:  systemd-rpm-macros
BuildRequires:  systemd-udev
Requires:       python3-gobject gtk4 libadwaita upower polkit python3-evdev
Requires:       shadow-utils systemd-udev
# avisos do modo segundo plano (notify-send)
Requires:       libnotify
Recommends:     evtest joystick
Recommends:     bluez pulseaudio-utils
Recommends:     pipewire-utils
# driver via akmods/dkms/lpf ou COPR, não obrigatório: xone ou xow

%description
GUI em Python + GTK4/Libadwaita para gerenciar o Xbox Wireless Adapter
e controles no Fedora, com backend xone + xow.

%prep
%autosetup -n %{name}-%{version}

%build
for po in po/*.po; do
  lang=$(basename $po .po)
  mkdir -p locale/$lang/LC_MESSAGES
  msgfmt --check $po -o locale/$lang/LC_MESSAGES/%{name}.mo
done

%install
mkdir -p %{buildroot}%{_bindir} %{buildroot}%{_datadir}/applications
mkdir -p %{buildroot}%{_datadir}/xbox-wireless-gui/backend
mkdir -p %{buildroot}%{_datadir}/xbox-wireless-gui/ui
mkdir -p %{buildroot}%{_datadir}/xbox-wireless-gui/screenshots
mkdir -p %{buildroot}%{_libexecdir}
mkdir -p %{buildroot}%{_datadir}/polkit-1/actions
mkdir -p %{buildroot}%{_datadir}/glib-2.0/schemas
mkdir -p %{buildroot}%{_udevrulesdir}
mkdir -p %{buildroot}%{_sysusersdir}
mkdir -p %{buildroot}%{_datadir}/metainfo
mkdir -p %{buildroot}%{_datadir}/icons/hicolor/scalable/apps
mkdir -p %{buildroot}%{_mandir}/man1
mkdir -p %{buildroot}%{_datadir}/locale
mkdir -p %{buildroot}%{_unitdir} %{buildroot}%{_userunitdir}
mkdir -p %{buildroot}%{_datadir}/dbus-1/system.d
mkdir -p %{buildroot}%{_datadir}/dbus-1/services
# wrapper que encontra o backend em /usr/share + checkout dev
cat > %{buildroot}%{_bindir}/xbox-wireless-gui <<'EOF'
#!/bin/sh
for d in %{_datadir}/xbox-wireless-gui "$(dirname "$0")/../src"; do
  if [ -f "$d/main.py" ]; then exec python3 "$d/main.py" "$@"; fi
done
exec python3 %{_datadir}/xbox-wireless-gui/main.py "$@"
EOF
chmod 755 %{buildroot}%{_bindir}/xbox-wireless-gui
install -m644 src/main.py %{buildroot}%{_datadir}/xbox-wireless-gui/main.py
install -m644 src/backend/*.py %{buildroot}%{_datadir}/xbox-wireless-gui/backend/
install -m644 src/ui/*.py %{buildroot}%{_datadir}/xbox-wireless-gui/ui/
install -m644 data/screenshots/*.png %{buildroot}%{_datadir}/xbox-wireless-gui/screenshots/
install -m755 data/xbox-wireless-gui-helper %{buildroot}%{_libexecdir}/xbox-wireless-gui-helper
install -m644 src/backend/privhelper.py %{buildroot}%{_datadir}/xbox-wireless-gui/privhelper.py
install -m644 data/71-xbox-wireless-gui.rules %{buildroot}%{_datadir}/xbox-wireless-gui/
install -m644 data/com.github.xbox-wireless-gui.helper.service %{buildroot}%{_unitdir}/
install -m644 data/xbox-wireless-gui-background.service %{buildroot}%{_userunitdir}/
install -m644 data/com.github.xbox-wireless-gui.Helper.conf %{buildroot}%{_datadir}/dbus-1/system.d/
install -m644 data/com.github.xbox-wireless-gui.service %{buildroot}%{_datadir}/dbus-1/services/
install -m644 data/com.github.xbox-wireless-gui.desktop %{buildroot}%{_datadir}/applications/
install -m644 data/com.github.xbox-wireless-gui.policy %{buildroot}%{_datadir}/polkit-1/actions/
install -m644 data/com.github.xbox-wireless-gui.gschema.xml %{buildroot}%{_datadir}/glib-2.0/schemas/
install -m644 data/71-xbox-wireless-gui.rules %{buildroot}%{_udevrulesdir}/
install -m644 data/xbox-wireless-gui.conf %{buildroot}%{_sysusersdir}/xbox-wireless-gui.conf
install -m644 data/com.github.xbox-wireless-gui.metainfo.xml %{buildroot}%{_datadir}/metainfo/
install -m644 data/icons/hicolor/scalable/apps/com.github.xbox-wireless-gui.svg %{buildroot}%{_datadir}/icons/hicolor/scalable/apps/
install -m644 data/xbox-wireless-gui.1 %{buildroot}%{_mandir}/man1/
cp -a locale/* %{buildroot}%{_datadir}/locale/

%check
python3 -m py_compile src/main.py src/backend/*.py src/ui/*.py tests/*.py
python3 -m unittest discover -s tests
desktop-file-validate %{buildroot}%{_datadir}/applications/com.github.xbox-wireless-gui.desktop
appstreamcli validate --no-net %{buildroot}%{_datadir}/metainfo/com.github.xbox-wireless-gui.metainfo.xml
glib-compile-schemas --strict --dry-run %{buildroot}%{_datadir}/glib-2.0/schemas
udevadm verify %{buildroot}%{_udevrulesdir}/71-xbox-wireless-gui.rules
python3 -c "import xml.dom.minidom; xml.dom.minidom.parse('%{buildroot}%{_datadir}/polkit-1/actions/com.github.xbox-wireless-gui.policy')"

%post
%sysusers_create_compat %{_sysusersdir}/xbox-wireless-gui.conf
glib-compile-schemas %{_datadir}/glib-2.0/schemas &>/dev/null || :
udevadm control --reload-rules &>/dev/null || :
udevadm trigger --action=add --subsystem-match=leds &>/dev/null || :
udevadm trigger --action=add --subsystem-match=input &>/dev/null || :
systemctl daemon-reload &>/dev/null || :
chgrp xboxwireless /sys/class/leds/gip*/brightness /sys/class/leds/gip*/mode /sys/bus/usb/drivers/xone-dongle/*/pairing /sys/bus/usb/drivers/xone-dongle/*/poweroff 2>/dev/null || :
chmod g+w /sys/class/leds/gip*/brightness /sys/class/leds/gip*/mode /sys/bus/usb/drivers/xone-dongle/*/pairing /sys/bus/usb/drivers/xone-dongle/*/poweroff 2>/dev/null || :

%postun
glib-compile-schemas %{_datadir}/glib-2.0/schemas &>/dev/null || :
udevadm control --reload-rules &>/dev/null || :
systemctl daemon-reload &>/dev/null || :

%files
%license LICENSE
%doc README.md CHANGELOG.md CONTRIBUTING.md SECURITY.md packaging/README.md
%{_bindir}/xbox-wireless-gui
%{_libexecdir}/xbox-wireless-gui-helper
%{_datadir}/xbox-wireless-gui/main.py
%{_datadir}/xbox-wireless-gui/privhelper.py
%{_datadir}/xbox-wireless-gui/backend/*.py
%{_datadir}/xbox-wireless-gui/ui/*.py
%{_datadir}/xbox-wireless-gui/screenshots/*.png
%{_datadir}/xbox-wireless-gui/71-xbox-wireless-gui.rules
%{_unitdir}/com.github.xbox-wireless-gui.helper.service
%{_userunitdir}/xbox-wireless-gui-background.service
%{_datadir}/dbus-1/system.d/com.github.xbox-wireless-gui.Helper.conf
%{_datadir}/dbus-1/services/com.github.xbox-wireless-gui.service
%{_datadir}/applications/com.github.xbox-wireless-gui.desktop
%{_datadir}/polkit-1/actions/com.github.xbox-wireless-gui.policy
%{_datadir}/metainfo/com.github.xbox-wireless-gui.metainfo.xml
%{_datadir}/glib-2.0/schemas/com.github.xbox-wireless-gui.gschema.xml
%{_udevrulesdir}/71-xbox-wireless-gui.rules
%{_sysusersdir}/xbox-wireless-gui.conf
%{_datadir}/icons/hicolor/scalable/apps/com.github.xbox-wireless-gui.svg
%{_mandir}/man1/xbox-wireless-gui.1*
%{_datadir}/locale/*/LC_MESSAGES/xbox-wireless-gui.mo

%changelog
* Sun Dec 27 2026 theone <viniciussralves92@gmail.com> - 0.4.2-1
- Interface com visual gamer, menu lateral e explicações em balões
* Sun Dec 27 2026 theone <viniciussralves92@gmail.com> - 0.4.1-1
- Corrige o teste de vibração, que enviava força zero
* Sun Dec 27 2026 theone <viniciussralves92@gmail.com> - 0.4.0-1
- Interface redesenhada, correções no helper D-Bus, na regra udev, no modo
  segundo plano e no empacotamento
* Sat Nov 07 2026 theone <viniciussralves92@gmail.com> - 0.3.0-1
- Atualização por eventos, helper D-Bus/polkit dedicado, API D-Bus,
  histórico de bateria, logging/journald, acessibilidade, background
  service, input-remapper e empacotamento Debian/AUR
* Sat Nov 07 2026 theone <viniciussralves92@gmail.com> - 0.2.0-1
- Poweroff de controles, bateria por nível/serial, diagnóstico copiável,
  notificações, pairing auto-off, áudio/headset xone, perfis de LED,
  Bluetooth, CLI, novas preferências e testes
* Sun Oct 18 2026 theone <viniciussralves92@gmail.com> - 0.1.0-1
- Firmware com status/instalação, permissões udev, multi-dongle, countdown xow,
  rumble configurável, GSettings, i18n (pt/en), testes, AppData/ícone/man, COPR
* Sun Oct 18 2026 theone <viniciussralves92@gmail.com> - 0.1.0-0
- Initial package
