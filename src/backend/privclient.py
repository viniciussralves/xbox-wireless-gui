"""Cliente do helper D-Bus privilegiado (polkit dedicado).

Se o serviço instalado estiver disponível, usa a ação polkit
``com.github.xbox-wireless-gui.helper``; caso contrário devolve ``None``
e o chamador cai no fluxo antigo via pkexec/helper.
"""
from __future__ import annotations
import os

import gi

from backend.i18n import _

gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib  # noqa: E402

BUS_NAME = "com.github.xbox-wireless-gui.Helper"
OBJECT_PATH = "/com/github/xboxwirelessgui/Helper"
INTERFACE = "com.github.xboxwirelessgui.Helper1"
UNIT = "/usr/lib/systemd/system/com.github.xbox-wireless-gui.helper.service"
# O Gio usa milissegundos. A chamada inclui o tempo de a pessoa digitar a
# senha no diálogo do polkit e a execução do helper.
TIMEOUT_MS = 300_000


def installed() -> bool:
    return os.path.isfile(UNIT) or os.environ.get("XWG_DBUS_HELPER") == "1"


def _call(method: str, params: GLib.Variant,
          timeout_ms: int = TIMEOUT_MS) -> tuple[bool, str] | None:
    if not installed():
        return None
    try:
        conn = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
        reply = conn.call_sync(
            BUS_NAME, OBJECT_PATH, INTERFACE, method, params,
            GLib.VariantType.new("(bs)"), Gio.DBusCallFlags.NONE,
            timeout_ms, None)
        ok, msg = reply.unpack()
        return bool(ok), str(msg)
    except GLib.Error as e:
        msg = str(e.message or e)
        if e.matches(Gio.io_error_quark(), Gio.IOErrorEnum.TIMED_OUT):
            # o helper pode ainda estar trabalhando: cair no pkexec pediria
            # a senha de novo e repetiria a operação
            return False, _("tempo esgotado esperando o helper")
        low = msg.lower()
        if "accessdenied" in low or "access denied" in low \
                or "not authorized" in low or "não autorizado" in low:
            return False, msg
        return None
    except Exception:  # noqa: BLE001
        return None


def set_pairing(enable: bool, path: str):
    return _call("Pairing", GLib.Variant("(ss)",
                                        ("on" if enable else "off", path)))


def set_led(cid: str, mode: str, brightness: str):
    return _call("Led", GLib.Variant("(sss)", (cid, mode, str(brightness))))


def poweroff(path: str, index: int):
    return _call("Poweroff", GLib.Variant("(si)", (path, int(index))))


def set_wakeup(path: str, enable: bool):
    return _call("Wakeup", GLib.Variant("(ss)",
                                        (path, "on" if enable else "off")))


def fix_permissions(user: str):
    return _call("FixPermissions", GLib.Variant("(s)", (user,)))


def xow_action(action: str):
    return _call("Xow", GLib.Variant("(s)", (action,)))
