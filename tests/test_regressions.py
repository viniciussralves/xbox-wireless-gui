"""Regressões encontradas na auditoria de 2026-12-27."""
from __future__ import annotations
import gettext
import os
import shutil
import subprocess
import tempfile
import time
import unittest
import urllib.error
from unittest import mock

from tests import _env  # noqa: F401
from tests import test_main_window as fixtures

from backend import api, audio, background, bluetooth, diagnostics, detector
from backend import models
from backend import updates, xone

main = fixtures.main


def done(out="", err="", code=0):
    return subprocess.CompletedProcess([], code, out, err)


class TestBackendRegressions(unittest.TestCase):
    def test_bluetooth_success_messages(self):
        with mock.patch("shutil.which", return_value="/b"):
            for text in ("Changing AA:BB:CC:DD:EE:FF trust succeeded",
                         "Connection successful", "Successful disconnected"):
                with mock.patch("backend.bluetooth.subprocess.run",
                                return_value=done(text)):
                    self.assertTrue(bluetooth._bluetoothctl("x")[0], text)

    def test_pactl_error_is_reported(self):
        with mock.patch("shutil.which", return_value="/p"), \
             mock.patch("backend.audio.subprocess.run",
                        return_value=done(err="Failure: No such entity",
                                          code=1)):
            self.assertEqual(audio.set_default("sink", "x"),
                             (False, "Failure: No such entity"))

    def test_audio_status_reads_volume_and_mute(self):
        def run(args, **_kw):
            if args[1] == "list":
                return done("1\talsa.xbox\tdriver\tfmt\tIDLE" if
                            args[3] == "sinks" else "")
            if args[1] == "get-sink-volume":
                return done("Volume: front-left: 42000 /  64% / -11 dB")
            return done("Mute: yes")

        with mock.patch("shutil.which", return_value="/p"), \
             mock.patch("backend.audio.subprocess.run", side_effect=run):
            sink = audio.status()["sinks"][0]
        self.assertEqual((sink["volume"], sink["muted"]), (64, True))

    def test_background_follows_preferences(self):
        p = mock.Mock()
        p.get_bool.return_value = False
        p.get_int.return_value = 40
        battery = [{"serial": "S", "device": "Pad", "percentage": 30,
                    "power_supply": True}]
        with mock.patch.object(background.prefs, "get_prefs",
                               return_value=p), \
             mock.patch.object(background.detector, "detect"), \
             mock.patch.object(background.rumble, "find_gamepads",
                               return_value=[]), \
             mock.patch.object(background.battery, "list_batteries",
                               return_value=battery), \
             mock.patch.object(background, "notify") as notify:
            state = background.check_once()
            notify.assert_not_called()
            self.assertIn("S", state["low"])  # o limite de 40% valeu

    def test_background_reapplies_profile_without_prompt(self):
        applied = {"S"}
        with mock.patch.object(background.xone, "list_controllers",
                               return_value=[{"id": "gip0.0:white:status"}]), \
             mock.patch.object(background.rumble, "find_gamepads",
                               return_value=[]):
            background._apply_profiles(applied)
        self.assertEqual(applied, set())
        with mock.patch.object(background.xone, "list_controllers",
                               return_value=[{"id": "gip0.0:white:status"}]), \
             mock.patch.object(background.rumble, "find_gamepads",
                               return_value=[{"uniq": "S",
                                              "phys": "gip0.0/input0"}]), \
             mock.patch.object(background.profiles, "led_of",
                               return_value={"mode": "1", "brightness": 5}), \
             mock.patch.object(background.xone, "set_led",
                               return_value=(False, "sem permissão")) as led:
            background._apply_profiles(applied)
        led.assert_called_once_with("gip0.0:white:status", "1", "5",
                                    interactive=False)
        self.assertEqual(applied, set())

    def test_non_interactive_led_never_elevates(self):
        with mock.patch("backend.xone.os.path.isdir", return_value=True), \
             mock.patch("builtins.open", side_effect=PermissionError), \
             mock.patch.object(xone.privclient, "set_led") as helper, \
             mock.patch.object(xone, "_run_helper") as pkexec:
            ok, _msg = xone.set_led("gip0.0", "1", "5", interactive=False)
        self.assertFalse(ok)
        helper.assert_not_called()
        pkexec.assert_not_called()

    def test_diagnostics_hides_identifiers(self):
        data = {"batteries": [{"device": "Pad", "serial": "3039373130"}]}
        text = diagnostics.redact(
            "serial=3039373130 phys=aa:bb:cc:dd:ee:ff "
            "/org/bluez/dev_AA_BB_CC_DD_EE_FF 12:06:35", data)
        for secret in ("3039373130", "aa:bb", "AA_BB"):
            self.assertNotIn(secret, text)
        self.assertIn("12:06:35", text)

    def test_repository_without_release_is_not_an_error(self):
        error = urllib.error.HTTPError("u", 404, "Not Found", {}, None)
        with mock.patch.object(updates, "latest_release", side_effect=error):
            self.assertNotIn("error", updates.check("0.3.0"))
        error = urllib.error.HTTPError("u", 500, "x", {}, None)
        with mock.patch.object(updates, "latest_release", side_effect=error):
            self.assertIn("error", updates.check("0.3.0"))

    def test_kernel_modules_present(self):
        with mock.patch("backend.detector.os.path.isdir", return_value=False):
            self.assertFalse(detector.kernel_modules_present())

    def test_slow_api_methods_reply_from_a_thread(self):
        service = api.Api({"poweroff": lambda _i: (True, "ok")})
        invocation = mock.Mock()
        with mock.patch.object(api.threading, "Thread") as thread:
            service.handle_method_call(
                None, "", "", "", "Poweroff",
                api.GLib.Variant("(i)", (0,)), invocation)
        invocation.return_value.assert_not_called()
        thread.call_args.kwargs["target"]()
        invocation.return_value.assert_called_once()

    def test_cli(self):
        with mock.patch.object(main.xone, "poweroff") as poweroff, \
             mock.patch.object(main.log, "setup"), \
             mock.patch("builtins.print"):
            self.assertEqual(main._cli(["--poweroff", "abc"]), 2)
        poweroff.assert_not_called()
        with mock.patch.object(main, "App") as app, \
             mock.patch.object(main.log, "setup"), \
             mock.patch.object(main.sys, "argv", ["x", "--verbose"]):
            main.main()
        app.return_value.run.assert_called_once_with(["x"])


class TestControllerModel(unittest.TestCase):
    def test_family_from_usb_ids(self):
        self.assertEqual(models.identify(0x045E, 0x02EA), ("Xbox One S", "one"))
        self.assertEqual(models.identify(0x045E, 0x0B12),
                         ("Xbox Series X|S", "series"))

    def test_unknown_product_follows_the_share_button(self):
        self.assertEqual(models.identify(0x1234, 1, [models.KEY_RECORD])[1],
                         "series")
        self.assertEqual(models.identify(None, "x")[1], "one")

    def test_both_families_draw_with_everything_pressed(self):
        import cairo
        from backend import inputs
        from ui import controller_art

        state = inputs.new_state()
        state.update({name: True for name in inputs.BUTTONS})
        state.update(lt=0.5, rt=1.0, lx=1.0, ry=-1.0, hat=(1, -1))
        images = {}
        for family in ("one", "series"):
            surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, 520, 360)
            controller_art.draw(cairo.Context(surface), 520, 360, state,
                                family, (0.2, 0.2, 0.2), (0.2, 0.8, 0.3))
            surface.flush()
            images[family] = bytes(surface.get_data())
        self.assertNotEqual(images["one"], images["series"])


class TestTranslations(unittest.TestCase):
    @unittest.skipUnless(shutil.which("msgfmt"), "sem msgfmt")
    def test_committed_mo_matches_po(self):
        root = os.path.join(os.path.dirname(__file__), "..")

        def catalog(path):
            with open(path, "rb") as f:
                entries = dict(gettext.GNUTranslations(f)._catalog)
            entries.pop("", None)  # cabeçalho: muda com a data
            return entries

        with tempfile.TemporaryDirectory() as tmp:
            fresh = os.path.join(tmp, "en.mo")
            subprocess.run(["msgfmt", "--check", "-o", fresh,
                            os.path.join(root, "po", "en.po")], check=True)
            committed = os.path.join(root, "locale", "en", "LC_MESSAGES",
                                     "xbox-wireless-gui.mo")
            self.assertEqual(catalog(committed), catalog(fresh),
                             "recompile o .mo a partir de po/en.po")


@fixtures.NEEDS_DISPLAY
class TestWindowRegressions(unittest.TestCase):
    # só a montagem: herdar a classe repetiria os testes dela
    setUp = fixtures.MainWindowCase.setUp
    _stop_patches = fixtures.MainWindowCase._stop_patches
    _std_xone = fixtures.MainWindowCase._std_xone
    _win = fixtures.MainWindowCase._win
    PAD = {"path": "/dev/p0", "name": "Xbox", "phys": "gip0.0/input0",
           "uniq": "S1", "has_rumble": True}

    def test_pairing_result_stays_visible(self):
        w = self._win()
        w._pair_done(True, "pairing=ativado")
        w.on_refresh()
        self.assertTrue(w.banner.get_revealed())

    def test_state_banner_does_not_return_after_dismiss(self):
        self._std_xone(name="nenhum", n=0)
        self.det.detect.return_value.state = "dongle-no-driver"
        w = self._win()
        w.on_refresh()
        self.assertTrue(w.banner.get_revealed())
        w.banner.dismiss()
        w.on_refresh()
        self.assertFalse(w.banner.get_revealed())

    def test_rename_updates_card(self):
        self.rumble.find_gamepads.return_value = [self.PAD]
        names = {}
        with mock.patch.object(main.profiles, "name_of",
                               side_effect=lambda s: names.get(s, "")), \
             mock.patch.object(main.profiles, "led_of", return_value={}):
            w = self._win()
            w.on_refresh()
            names["S1"] = "Sala"
            w.on_refresh()
        self.assertEqual(w.cards[0].get_title(), "Sala")

    def test_profile_reapplied_after_reconnect(self):
        self.rumble.find_gamepads.return_value = [self.PAD]
        with mock.patch.object(main.profiles, "led_of",
                               return_value={"mode": "1", "brightness": 5}):
            w = self._win()
            w.on_refresh()
            controllers = self.xone.list_controllers.return_value
            self.xone.list_controllers.return_value = []
            self.rumble.find_gamepads.return_value = []
            w.on_refresh()
            time.sleep(0.1)
            self.xone.set_led.reset_mock()
            self.xone.list_controllers.return_value = controllers
            self.rumble.find_gamepads.return_value = [self.PAD]
            w.on_refresh()
            time.sleep(0.1)
        self.xone.set_led.assert_called_once()

    def test_headset_battery_is_not_given_to_controller(self):
        self.battery.list_batteries.return_value = [
            {**fixtures.bat("headset_0", 15), "device": "Headset",
             "serial": "H"}]
        w = self._win()
        w.on_refresh()
        self.assertEqual(w.cards[0].bat_chip.get_text(), "—")

    def test_client_without_driver_is_explained(self):
        self._std_xone(n=0)
        self.rumble.find_gamepads.return_value = []
        self.xone.active_clients.return_value = {"count": 1, "slots": {0}}
        w = self._win()
        with mock.patch.object(main.detector, "kernel_modules_present",
                               return_value=False):
            w.on_refresh()
        self.assertIn("reinicie", w.empty_status.get_description())
        self.assertFalse(w.empty_btn.get_visible())
        # o resumo da aba Início não pode dizer o contrário
        self.assertIn("sem driver", w.hero_title.get_text())
        self.assertIn("reinicie", w.hero_subtitle.get_text())

    def test_empty_state_is_actually_drawn(self):
        # o texto certo não basta: o Adw.StatusPage encolhia até sumir
        self._std_xone(n=0)
        self.rumble.find_gamepads.return_value = []
        w = self._win()
        w.on_refresh()
        w.tab_stack.set_visible_child_name("controls")
        w.present()
        fixtures.pump(0.5)
        natural = w.empty_status.measure(main.Gtk.Orientation.VERTICAL, -1)[1]
        self.assertGreater(natural, 80)
        self.assertGreaterEqual(w.empty_status.get_height(), natural - 1)

    def test_window_fits_360_pixels(self):
        with mock.patch.object(main, "audio") as fake:
            fake.status.return_value = {
                "available": True, "cards": [],
                "sinks": [{"name": "s", "volume": 50, "muted": False}],
                "sources": []}
            w = self._win()
            w.on_refresh()
            w._refresh_audio()
        w.cards[0].set_expanded(True)
        for name in ("home", "controls", "audio", "settings"):
            page = w.tab_stack.get_child_by_name(name)
            minimum = page.measure(main.Gtk.Orientation.HORIZONTAL, -1)[0]
            self.assertLessEqual(minimum, 360, name)

    def test_explanations_live_in_tooltips(self):
        w = self._win()
        w.on_refresh()
        self.assertEqual(w.pair_switch.get_subtitle() or "", "")
        self.assertIn("visível", w.pair_switch.get_tooltip_text())
        self.assertFalse(w.hero_subtitle.get_visible())
        self.assertIn("conectado", w.hero_mark.get_tooltip_text())
        w.empty_status.set_description("como fazer")
        self.assertFalse(w.empty_status._description.get_visible())
        self.assertEqual(w.empty_status._mark.get_tooltip_text(), "como fazer")

    def test_problems_stay_written_on_screen(self):
        self._std_xone(n=0)
        self.rumble.find_gamepads.return_value = []
        self.xone.active_clients.return_value = {"count": 1}
        w = self._win()
        w.on_refresh()
        self.assertTrue(w.hero_subtitle.get_visible())
        self.assertFalse(w.hero_mark.get_visible())
        self.assertTrue(w.empty_status._description.get_visible())

    def test_side_menu_and_pages_stay_in_sync(self):
        w = self._win()
        w.nav_rail.buttons["audio"].set_active(True)
        self.assertEqual(w.tab_stack.get_visible_child_name(), "audio")
        w.tab_stack.set_visible_child_name("settings")
        self.assertTrue(w.nav_rail.buttons["settings"].get_active())
        self.assertFalse(w.nav_rail.buttons["audio"].get_active())

    def test_hero_button_follows_the_situation(self):
        w = self._win()
        w.on_refresh()
        self.assertTrue(w.hero_art.lit)
        with mock.patch.object(w, "open_tester") as tester:
            w.hero_btn.emit("clicked")
        tester.assert_called_once_with(w.cards[0].pad_path)

        self._std_xone(n=0)
        self.rumble.find_gamepads.return_value = []
        w.on_refresh()
        self.assertFalse(w.hero_art.lit)
        self.assertTrue(w.hero_btn.get_visible())
        with mock.patch.object(w, "on_pair") as pair:
            w.hero_btn.emit("clicked")
        pair.assert_called_once_with()

        self.xone.get_pairing.return_value = True
        w.on_refresh()
        self.assertTrue(w.hero.has_css_class("pairing"))
        self.assertFalse(w.hero_btn.get_visible())

        self._std_xone(n=0, name="none")
        self.rumble.find_gamepads.return_value = []
        w.on_refresh()
        self.assertFalse(w.hero.has_css_class("pairing"))
        self.assertTrue(w.hero.has_css_class("offline"))
        self.assertFalse(w.hero_btn.get_visible())

    def test_estimated_battery_is_not_shown_as_percentage(self):
        self.battery.list_batteries.return_value = [
            {**fixtures.bat(), "is_reliable": False}]
        w = self._win()
        w.on_refresh()
        self.assertEqual(w.hero_bat_value.get_text(), "Alto")

    def test_async_refresh_applies_and_drops_stale_data(self):
        w = self._win()
        with mock.patch.object(w, "_apply") as apply:
            w.refresh_async()
            w.refresh_async()  # enfileira em vez de acumular threads
            fixtures.pump(0.5)
        self.assertGreaterEqual(apply.call_count, 2)
        with mock.patch.object(w, "_apply") as apply:
            w._refresh_done({}, w._generation - 1)
        apply.assert_not_called()


if __name__ == "__main__":
    unittest.main()
