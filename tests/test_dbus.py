"""Helper D-Bus de ponta a ponta, num barramento privado de verdade.

Os prazos e o formato da consulta ao polkit só aparecem com o D-Bus real:
mocks de ``call_sync`` aceitam qualquer coisa.
"""
from __future__ import annotations
import os
import pwd
import shutil
import subprocess
import sys
import threading
import time
import unittest
from unittest import mock

from tests import _env  # noqa: F401

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from gi.repository import Gio, GLib  # noqa: E402

from backend import privclient, privhelper  # noqa: E402

DELAY = 0.3  # bem acima dos antigos prazos de 5/10/60 ms

POLKIT_XML = """<node>
  <interface name="org.freedesktop.PolicyKit1.Authority">
    <method name="CheckAuthorization">
      <arg type="(sa{sv})" direction="in"/><arg type="s" direction="in"/>
      <arg type="a{ss}" direction="in"/><arg type="u" direction="in"/>
      <arg type="s" direction="in"/><arg type="(bba{ss})" direction="out"/>
    </method>
  </interface>
</node>"""


def _connect(address):
    return Gio.DBusConnection.new_for_address_sync(
        address, Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT
        | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION, None, None)


@unittest.skipUnless(shutil.which("dbus-daemon"), "sem dbus-daemon")
class TestHelperOverRealBus(unittest.TestCase):
    def setUp(self):
        daemon = subprocess.Popen(
            ["dbus-daemon", "--session", "--nofork", "--print-address=1"],
            stdout=subprocess.PIPE, text=True)
        self.addCleanup(daemon.stdout.close)
        self.addCleanup(daemon.wait)
        self.addCleanup(daemon.terminate)
        self.address = daemon.stdout.readline().strip()
        self.allow = True
        self.subjects = []
        self.client = _connect(self.address)
        self._serve("org.freedesktop.PolicyKit1", self._register_polkit)
        self._serve(privhelper.BUS_NAME, privhelper.register)

    def _register_polkit(self, conn):
        def handle(_c, _s, _p, _i, _m, params, invocation):
            self.subjects.append(params.unpack()[0])
            time.sleep(DELAY)
            invocation.return_value(GLib.Variant(
                "((bba{ss}))", ((self.allow, False, {}),)))

        node = Gio.DBusNodeInfo.new_for_xml(POLKIT_XML)
        conn.register_object("/org/freedesktop/PolicyKit1/Authority",
                             node.interfaces[0], handle, None, None)

    def _serve(self, name, register):
        ready = threading.Event()
        context = GLib.MainContext()
        loop = GLib.MainLoop(context)

        def run():
            context.push_thread_default()
            conn = _connect(self.address)
            register(conn)
            conn.call_sync(
                "org.freedesktop.DBus", "/org/freedesktop/DBus",
                "org.freedesktop.DBus", "RequestName",
                GLib.Variant("(su)", (name, 0)), None,
                Gio.DBusCallFlags.NONE, 5000, None)
            ready.set()
            loop.run()

        thread = threading.Thread(target=run, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 5)
        self.addCleanup(loop.quit)
        self.assertTrue(ready.wait(5))

    def _call(self, function, *args):
        with mock.patch.object(privclient, "installed", return_value=True), \
             mock.patch.object(privclient.Gio, "bus_get_sync",
                               return_value=self.client):
            return function(*args)

    def test_authorized_call_reaches_helper(self):
        with mock.patch.object(privhelper, "_helper",
                               return_value=(True, "feito")) as helper:
            self.assertEqual(
                self._call(privclient.set_pairing, True, "/x/pairing"),
                (True, "feito"))
        helper.assert_called_once_with("pairing", "on", "/x/pairing")
        kind, details = self.subjects[0]
        self.assertEqual(kind, "system-bus-name")
        self.assertEqual(details["name"], self.client.get_unique_name())

    def test_denied_call_does_not_run_helper(self):
        self.allow = False
        with mock.patch.object(privhelper, "_helper") as helper:
            ok, message = self._call(privclient.set_pairing, True, "/x/pairing")
        self.assertFalse(ok)
        self.assertIn("polkit", message)
        helper.assert_not_called()

    def test_fix_permissions_only_for_caller(self):
        me = pwd.getpwuid(os.getuid()).pw_name
        with mock.patch.object(privhelper, "_helper",
                               return_value=(True, "ok")):
            self.assertTrue(self._call(privclient.fix_permissions, me)[0])
            if os.getuid() != 0:
                self.assertFalse(
                    self._call(privclient.fix_permissions, "root")[0])

    def test_timeout_does_not_fall_back(self):
        with mock.patch.object(privhelper, "_helper", return_value=(True, "ok")):
            result = self._call(privclient._call, "Ping",
                                GLib.Variant("()", ()), 5000)
            self.assertEqual(result, (True, "pong"))
            ok, _msg = self._call(
                privclient._call, "Xow", GLib.Variant("(s)", ("start",)), 50)
            self.assertFalse(ok)
            time.sleep(DELAY * 2)  # deixa a thread do helper terminar
