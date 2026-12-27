#!/usr/bin/env python3
"""Xbox Wireless GUI — GTK4 + Libadwaita, backend xone + xow (Fedora)."""
from __future__ import annotations
import argparse
import json
import sys
import threading
import time
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Gtk, Adw, Gio, GLib, Gdk  # noqa: E402

from backend import bluetooth, detector, firmware, permissions, prefs, updates
from backend import xone, xow, battery, rumble, audio, diagnostics, profiles
from backend import api, log, models, monitor, remap
from backend.battery import display_pct as battery_pct
from backend.battery import is_low as battery_is_low
from backend.battery import is_reliable as battery_is_reliable
from backend.rumble import is_virtual_pad
from backend.xone import VALID_LED_MODES
from backend import __version__ as APP_VERSION
from backend.i18n import _
from ui.history import BatteryHistoryWindow
from ui.tester import TesterWindow
from ui.widgets import (CSS, ControllerArt, EmptyState, NavRail,
                        NotificationBar, a11y_label, content_clamp, explain,
                        info_mark, set_mark_text, use_gamer_style,
                        window_header)

APP_ID = "com.github.xbox-wireless-gui"
LOG = log.get_logger("main")


def fmt_duration(sec: int) -> str:
    if sec is None or sec <= 0:
        return ""
    h, rem = divmod(int(sec), 3600)
    m = rem // 60
    if h:
        return f"{h}h{m:02d}"
    if m:
        return f"{m}min"
    return f"{int(sec)}s"


def bat_time_text(b: dict) -> str:
    st_en = (b.get("state_en") or b.get("state") or "").lower()
    st_pt = b.get("state") or ""
    # "discharging" contém "charg" — checar descarga primeiro
    if "discharg" in st_en and b.get("time_empty"):
        return _("{t} restantes").format(t=fmt_duration(b['time_empty']))
    if "full" in st_en:
        return _("carregado")
    if "charg" in st_en and b.get("time_full"):
        return _("cheio em {t}").format(t=fmt_duration(b['time_full']))
    # sem tempo estimado: mostra só o estado já traduzido
    return st_pt or ""


_LEVEL_TEXT = {
    "full": _("cheio"),
    "high": _("alto"),
    "normal": _("normal"),
    "low": _("baixo"),
    "critical": _("crítico"),
}


def battery_level_text(b: dict) -> str:
    lvl = (b.get("level_en") or "").strip().lower()
    return b.get("level") or _LEVEL_TEXT.get(lvl, "")


def connection_kind(pad_path: str | None, led_id: str | None) -> str:
    if led_id:
        return _("Adaptador sem fio")
    if pad_path:
        try:
            if bluetooth.is_bluetooth(pad_path):
                return _("Bluetooth")
        except Exception:  # noqa: BLE001
            pass
        return _("USB")
    return _("desconhecido")


def model_name(pad: dict | None) -> str:
    """"Xbox One S", "Xbox Series X|S"... ou a conexão, sem dispositivo."""
    if not pad:
        return _("Adaptador sem fio")
    return models.identify(pad.get("vendor"), pad.get("product"))[0]


def model_family(pad: dict | None) -> str:
    """Qual desenho usar: "one" ou "series"."""
    if not pad:
        return "one"
    return models.identify(pad.get("vendor"), pad.get("product"),
                           pad.get("keys"))[1]


def power_index(led_id: str | None) -> int | None:
    """Extrai o índice do cliente xone de 'gip0.1:white:status' -> 1."""
    base = (led_id or "").split(":")[0]
    if not base.startswith("gip"):
        return None
    nums = base[3:].split(".")
    try:
        return int(nums[1]) if len(nums) >= 2 else int(nums[0])
    except (ValueError, IndexError):
        return None


def led_mode_label(mode: str) -> str:
    return {
        "0": _("Desligado"),
        "1": _("Ligado"),
        "2": _("Piscar rápido"),
        "3": _("Piscar normal"),
        "4": _("Piscar lento"),
        "8": _("Fade lento"),
        "9": _("Fade rápido"),
    }.get(mode, mode)


def style_bat_bar(bar: Gtk.LevelBar, pct: int):
    bar.set_value(pct)
    bar.remove_css_class("warn")
    bar.remove_css_class("crit")
    if pct <= 20:
        bar.add_css_class("crit")
    elif pct <= 50:
        bar.add_css_class("warn")


class ControllerCard(Adw.ExpanderRow):
    """Cartão expansível por controle: bateria + LED + vibração."""

    def __init__(self, title: str, subtitle: str, led_id: str | None,
                 window: "MainWindow", pad_path: str | None = None,
                 led_info: dict | None = None, serial: str | None = None,
                 connection: str | None = None,
                 custom_name: str | None = None, family: str = "one"):
        super().__init__(title=custom_name or title, subtitle=subtitle)
        self._win = window
        self.led_id = led_id
        self.pad_path = pad_path
        self.serial = (serial or "").strip()
        self.connection = connection or connection_kind(pad_path, led_id)
        self.power_index = power_index(led_id)
        self.family = family
        art = ControllerArt(64, 46)
        art.set_state(True, family)
        art.set_valign(Gtk.Align.CENTER)
        art.set_margin_top(10)
        art.set_margin_bottom(10)
        self.add_prefix(art)
        self.bat_chip = Gtk.Label(label="—")
        self.bat_chip.add_css_class("battery-chip")
        self.bat_chip.set_valign(Gtk.Align.CENTER)
        self.add_suffix(self.bat_chip)
        self.set_expanded(False)

        # os botões principais têm todos a mesma largura
        self._buttons = Gtk.SizeGroup(mode=Gtk.SizeGroupMode.HORIZONTAL)

        # --- informações / identificação ---
        # pelo adaptador, o subtítulo do cartão já diz como está ligado
        info_parts = [] if led_id and self.serial else [self.connection]
        if self.serial:
            info_parts.append(_("Nº de série {s}").format(s=self.serial))
        self.info_row = self._row(_("Informações"),
                                  "help-about-symbolic",
                                  " • ".join(info_parts))
        copy_btn = self._icon_button("edit-copy-symbolic",
                                     _("Copiar informações do controle"),
                                     self._on_copy_info)
        self.info_row.add_suffix(copy_btn)
        if self.serial:
            self.info_row.add_suffix(self._action_button(
                _("Renomear"), "document-edit-symbolic", self._on_rename))
        self.add_row(self.info_row)

        # --- bateria ---
        self.bat_icon = Gtk.Image.new_from_icon_name("battery-missing-symbolic")
        self.bat_bar = Gtk.LevelBar(min_value=0, max_value=100)
        self.bat_bar.set_size_request(56, -1)
        self.bat_bar.set_hexpand(True)
        self.bat_bar.set_valign(Gtk.Align.CENTER)
        # só aparece com porcentagem medida: o nível já está no texto
        self.bat_label = Gtk.Label()
        self.bat_label.add_css_class("bat-pct")
        self.bat_label.set_visible(False)
        self.battery_native = ""
        self.bat_row = Adw.ActionRow(title=_("Bateria"), subtitle=_("sem dados ainda"))
        self.bat_row.add_prefix(self.bat_icon)
        self.bat_row.add_suffix(self.bat_bar)
        self.bat_row.add_suffix(self.bat_label)
        self.bat_row.add_suffix(self._action_button(
            _("Histórico"), "document-open-recent-symbolic",
            self._on_battery_history))
        self.bat_row.set_activatable(False)
        self.add_row(self.bat_row)

        # --- LED (só xone com gip*) ---
        if led_id:
            info = led_info or next(
                (c for c in xone.list_controllers() if c["id"] == led_id), {})
            try:
                cur = int(info.get("brightness") or 0)
                mx = int(info.get("max_brightness") or 5)
            except ValueError:
                cur, mx = 0, 5
            cur_mode = str(info.get("mode") or "2")
            if cur_mode not in VALID_LED_MODES:
                cur_mode = "2"
            self.led_mode_list = Gtk.StringList.new(
                [led_mode_label(m) for m in VALID_LED_MODES])
            self.led_mode = Gtk.DropDown(model=self.led_mode_list)
            self.led_mode.set_selected(VALID_LED_MODES.index(cur_mode))
            self.led_mode.set_tooltip_text(
                _("Modo do LED (preserva o atual por padrão)"))
            self.led_mode.set_valign(Gtk.Align.CENTER)
            self.led_scale = Gtk.Scale.new_with_range(
                Gtk.Orientation.HORIZONTAL, 0, max(mx, 1), 1)
            self.led_scale.set_value(cur)
            self.led_scale.set_size_request(140, -1)
            self.led_scale.set_valign(Gtk.Align.CENTER)
            self.led_scale.set_draw_value(True)
            bright_row = self._row(_("Brilho do LED"),
                                   "display-brightness-symbolic")
            bright_row.add_suffix(self.led_scale)
            self.add_row(bright_row)
            led_row = self._row(_("Efeito"), "media-playlist-repeat-symbolic")
            led_row.add_suffix(self.led_mode)
            self.apply_btn = self._action_button(
                _("Aplicar"), "object-select-symbolic", self._on_led_apply,
                "suggested-action")
            led_row.add_suffix(self.apply_btn)
            self.add_row(led_row)

        # --- energia: desligar o controle pelo sysfs do xone ---
        if self.power_index is not None:
            off_row = self._row(_("Desligar controle"),
                                "system-shutdown-symbolic")
            explain(off_row, _("para religar, aperte o botão Xbox"))
            off_row.add_suffix(self._action_button(
                _("Desligar"), "system-shutdown-symbolic", self._on_poweroff,
                "destructive-action"))
            self.add_row(off_row)

        # --- vibração (teste dos dois motores separadamente) ---
        vib_btn = Gtk.Button(label=_("Ambos"))
        vib_btn.connect("clicked", self._on_vibrate)
        # botões ligados: os três cabem numa janela estreita
        vib_box = Gtk.Box()
        vib_box.add_css_class("linked")
        vib_box.set_valign(Gtk.Align.CENTER)
        vib_box.append(vib_btn)
        for motor, label in (("strong", _("Forte")), ("weak", _("Fraco"))):
            b = Gtk.Button(label=label)
            b.connect("clicked", lambda _b, m=motor: self._on_vibrate_motor(m))
            vib_box.append(b)
        vib_row = self._row(_("Vibrar"), "phone-symbolic")
        vib_row.add_suffix(vib_box)
        self.add_row(vib_row)
        self._vib_btn = vib_btn

        # --- testador de botões (desenho do controle) ---
        test_row = self._row(_("Testar botões"), "input-gaming-symbolic")
        test_row.add_suffix(self._action_button(
            _("Abrir"), "window-new-symbolic", self._on_test_buttons))
        self.add_row(test_row)

        # --- Bluetooth: desconectar ("esquecer") via MAC do phys ---
        if pad_path and bluetooth.is_bluetooth(pad_path):
            disc_row = self._row(_("Bluetooth"), "bluetooth-active-symbolic")
            disc_row.add_suffix(self._action_button(
                _("Desconectar"), "window-close-symbolic",
                self._on_disconnect))
            self.add_row(disc_row)

    def _row(self, title: str, icon: str, subtitle: str = "") -> Adw.ActionRow:
        row = Adw.ActionRow(title=title, subtitle=subtitle)
        row.add_prefix(Gtk.Image.new_from_icon_name(icon))
        row.set_activatable(False)
        return row

    def _action_button(self, label: str, icon: str, callback,
                       style: str = "") -> Gtk.Button:
        button = Gtk.Button()
        button.set_child(Adw.ButtonContent(icon_name=icon, label=label))
        button.add_css_class("btn-std")
        if style:
            button.add_css_class(style)
        button.set_valign(Gtk.Align.CENTER)
        button.connect("clicked", callback)
        self._buttons.add_widget(button)
        return button

    def _icon_button(self, icon: str, label: str, callback) -> Gtk.Button:
        button = Gtk.Button.new_from_icon_name(icon)
        button.add_css_class("btn-icon")
        button.set_tooltip_text(label)
        a11y_label(button, label)
        button.set_valign(Gtk.Align.CENTER)
        button.connect("clicked", callback)
        return button

    def set_battery_info(self, b: dict):
        self.battery_native = (b.get("native_path") or b.get("serial") or "")
        pct = battery_pct(b)
        self.bat_label.set_visible(pct >= 0 and battery_is_reliable(b))
        if pct < 0:
            self.bat_label.set_markup('<b>—</b>')
            self.bat_chip.set_text("—")
            self.bat_row.set_subtitle(_("sem dados"))
            return
        reliable = battery_is_reliable(b)
        style_bat_bar(self.bat_bar, pct)
        level_txt = battery_level_text(b)
        self.bat_chip.remove_css_class("low")
        self.bat_chip.remove_css_class("crit")
        if pct <= 20 or (b.get("level_en") or "").lower() in ("low", "critical"):
            self.bat_chip.add_css_class("crit" if pct <= 10 else "low")
        if reliable:
            self.bat_label.set_markup(f'<b>{pct}%</b>')
            self.bat_chip.set_text(f"{pct}%")
        else:
            level = level_txt.capitalize() or f"≈{pct}%"
            self.bat_label.set_markup(f'<b>{level}</b>')
            self.bat_chip.set_text(
                _("Nível {lvl}").format(lvl=level_txt) if level_txt else level)
        icon = b.get("icon") or "battery-good-symbolic"
        self.bat_icon.set_from_icon_name(icon)
        detail = bat_time_text(b)
        lvl = b.get("level") or ""
        state = b.get("state", "")
        # evita "Descarregando • nível normal • Descarregando"
        parts = [state, _("nível {lvl}").format(lvl=lvl)] if lvl and lvl != "—" else [state]
        if detail and detail != state:
            parts.append(detail)
        self.bat_row.set_tooltip_text(
            None if reliable else _("estimativa pelo nível"))
        sub = " • ".join(s for s in parts if s)
        self.bat_row.set_subtitle(sub or _("sem dados ainda"))

    def set_battery(self, pct: int, state: str):
        self.set_battery_info({"percentage": pct, "state": state,
                               "state_en": state, "is_reliable": True,
                               "level_en": "full" if pct >= 95 else "normal"})
        return

    def _on_led_apply(self, _b):
        if not self.led_id:
            return
        val = str(int(self.led_scale.get_value()))
        mode = None
        try:
            idx = int(self.led_mode.get_selected())
            if 0 <= idx < len(VALID_LED_MODES):
                mode = VALID_LED_MODES[idx]
        except Exception:  # noqa: BLE001
            mode = None
        if mode not in VALID_LED_MODES:
            # fallback: preserva o mode atual do sysfs em vez de forçar "2"
            try:
                cur = next((c for c in xone.list_controllers()
                            if c["id"] == self.led_id), {}).get("mode")
                mode = cur if cur in VALID_LED_MODES else "2"
            except Exception:  # noqa: BLE001
                mode = "2"
        led_id, led_mode, led_val = self.led_id, mode, val
        self.apply_btn.set_sensitive(False)

        def work():
            try:
                ok, msg = xone.set_led(led_id, led_mode, led_val)
            except Exception as e:  # noqa: BLE001
                ok, msg = False, str(e)
            GLib.idle_add(self._led_done, msg, led_mode, ok)
        threading.Thread(target=work, daemon=True).start()

    def _led_done(self, msg: str, mode: str | None = None, ok: bool = True):
        self.apply_btn.set_sensitive(True)
        if ok and self.serial and mode in VALID_LED_MODES:
            try:
                profiles.set_led(self.serial, mode,
                                 int(self.led_scale.get_value()))
            except Exception:  # noqa: BLE001
                pass
        self._win.toast(msg)
        return False

    def apply_saved_profile(self):
        """Reaplica o LED salvo quando o controle reconecta (xone reseta)."""
        if not (self.led_id and self.serial):
            return
        saved = profiles.led_of(self.serial)
        try:
            mode = str(saved.get("mode")) if saved.get("mode") is not None else ""
            brightness = int(saved.get("brightness")) if saved.get("brightness") is not None else -1
        except (TypeError, ValueError):
            return
        if mode not in VALID_LED_MODES or brightness < 0:
            return
        try:
            idx = VALID_LED_MODES.index(mode)
            self.led_mode.set_selected(idx)
            self.led_scale.set_value(brightness)
        except Exception:  # noqa: BLE001
            return
        threading.Thread(
            target=lambda: xone.set_led(self.led_id, mode, str(brightness),
                                        interactive=False),
            daemon=True).start()

    def _on_battery_history(self, _b):
        if self.battery_native:
            self._win.show_battery_history(self.battery_native,
                                           self.get_title())

    def _on_poweroff(self, _b):
        if self.power_index is not None:
            self._win.poweroff_controller(self.power_index, self.led_id,
                                          self.get_title())

    def _on_rename(self, _b):
        if self.serial:
            self._win.rename_controller(self.serial, self.get_title())

    def _on_copy_info(self, _b):
        text = "\n".join([
            _("Controle: {n}").format(n=self.get_title()),
            _("Conexão: {c}").format(c=self.connection),
            _("Número de série: {s}").format(s=self.serial or "—"),
            _("Caminho: {p}").format(p=self.pad_path or "—"),
            _("LED: {l}").format(l=self.led_id or "—"),
        ])
        self._win.copy_text(text)

    def _on_vibrate(self, _b):
        if self.pad_path:
            self._win.vibrate_path(self.pad_path)
        else:
            self._win.vibrate_first()

    def _on_vibrate_motor(self, motor: str):
        if self.pad_path:
            self._win.vibrate_path(self.pad_path, motor=motor)
        else:
            self._win.vibrate_first(motor=motor)

    def _on_test_buttons(self, _b):
        self._win.open_tester(self.pad_path)

    def _on_disconnect(self, _b):
        if self.pad_path:
            self._win.disconnect_bt(self.pad_path)


class MainWindow(Adw.ApplicationWindow):
    def __init__(self, app: Adw.Application):
        super().__init__(application=app, title="Xbox Wireless GUI")
        self.set_default_size(960, 720)
        use_gamer_style(self)
        self._prefs = prefs.get_prefs()
        self._dongles: list[str] = []
        self._pair_since: float | None = None
        self._xow_countdown_id: int | None = None
        self._xow_left: int = 0
        self._fw_busy = False
        self._pair_busy = False
        self._driver_name_cached = ""
        self._perm_checked_at = 0.0
        self._last_conn: set[str] | None = None
        self._low_notified: set[str] = set()
        self._applied_profiles: set[str] = set()
        self._pair_auto_id: int | None = None
        self._audio_rows: list[Adw.ActionRow] = []
        self._bt_rows: list[Adw.ActionRow] = []
        self._fs_monitor = None
        self._up_monitor = None
        self._event_refresh_id: int | None = None
        self._fw_state = ""
        self._refreshing = False
        self._refresh_again = False
        self._generation = 0

        css = Gtk.CssProvider()
        css.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(), css,
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

        # ---- header ----
        header = Adw.HeaderBar()
        self.window_title = Adw.WindowTitle(title="Xbox Wireless")
        menu = Gtk.MenuButton(icon_name="open-menu-symbolic")
        menu.add_css_class("btn-icon")
        a11y_label(menu, _("Menu"))
        pop = Gio.Menu()
        pop.append(_("Diagnóstico"), "app.diagnostics")
        pop.append(_("Sobre"), "app.about")
        menu.set_menu_model(pop)
        header.pack_end(menu)
        self.refresh_btn = Gtk.Button.new_from_icon_name("view-refresh-symbolic")
        self.refresh_btn.add_css_class("btn-icon")
        self.refresh_btn.set_tooltip_text(_("Atualizar"))
        a11y_label(self.refresh_btn, _("Atualizar"))
        self.refresh_btn.add_css_class("btn-icon")
        self.refresh_btn.set_valign(Gtk.Align.CENTER)
        self.refresh_btn.connect("clicked", lambda _b: self.refresh_async())
        header.pack_start(self.refresh_btn)
        about_act = Gio.SimpleAction.new("about", None)
        about_act.connect("activate", self._on_about)
        app.add_action(about_act)
        diag_act = Gio.SimpleAction.new("diagnostics", None)
        diag_act.connect("activate", self._on_diagnostics)
        app.add_action(diag_act)
        self._install_shortcuts()

        # ---- barra de notificação detalhada ----
        self.banner = NotificationBar()
        self.banner.set_action(self._on_banner_button)
        self.banner.set_revealed(False)
        self._banner_mode = ""

        # ---- páginas / abas ----
        home_page = Adw.PreferencesPage()
        controls_page = Adw.PreferencesPage()
        audio_page = Adw.PreferencesPage()
        settings_page = Adw.PreferencesPage()

        # Grupo adaptador
        g_hero = Adw.PreferencesGroup()
        g_hero.add(self._build_hero())
        home_page.add(g_hero)
        g_ad = Adw.PreferencesGroup(title=_("Conexão"))
        self.g_conn = g_ad
        self.driver_row = Adw.ActionRow(title=_("Detectando…"))
        self.driver_row.add_prefix(Gtk.Image.new_from_icon_name("network-wireless-symbolic"))
        g_ad.add(self.driver_row)

        # Seletor de dongle (só aparece com 2+ adaptadores)
        self.dongle_list = Gtk.StringList()
        self.dongle_drop = Gtk.DropDown(model=self.dongle_list)
        self.dongle_drop.set_tooltip_text(_("Qual adaptador usar para parear"))
        self.dongle_drop.set_valign(Gtk.Align.CENTER)
        self.dongle_drop.connect("notify::selected", self._on_dongle_selected)
        self.dongle_row = Adw.ActionRow(title=_("Adaptador"))
        self.dongle_row.add_suffix(self.dongle_drop)
        self.dongle_row.set_activatable(False)
        self.dongle_row.set_visible(False)
        g_ad.add(self.dongle_row)

        self.pair_switch = Adw.SwitchRow(title=_("Parear controle"))
        explain(self.pair_switch, _("deixe o adaptador visível para novos controles"))
        self.pair_switch.connect("notify::active", self._on_pair_switch)
        g_ad.add(self.pair_switch)

        self.pair_btn_box = Gtk.Box(spacing=8, homogeneous=True)
        self.pair_btn = Gtk.Button(label=_("Parear (xow)"))
        self.pair_btn.add_css_class("suggested-action")
        self.pair_btn.add_css_class("btn-std")
        self.pair_btn.set_valign(Gtk.Align.CENTER)
        self.pair_btn.connect("clicked", self.on_pair)
        self.pair_btn_box.append(self.pair_btn)
        pair_wrap = Adw.ActionRow(title=_("Parear (xow)"))
        pair_wrap.add_suffix(self.pair_btn_box)
        pair_wrap.set_activatable(False)
        self.pair_manual_row = pair_wrap
        g_ad.add(pair_wrap)

        self.clients_row = Adw.ActionRow(title=_("Conectados"),
                                         subtitle=_("—"))
        self.clients_row.set_activatable(False)
        g_ad.add(self.clients_row)

        off_all = Gtk.Button(label=_("Desligar todos"))
        off_all.add_css_class("destructive-action")
        off_all.add_css_class("btn-std")
        off_all.set_valign(Gtk.Align.CENTER)
        off_all.connect("clicked", self._on_poweroff_all)
        off_all.set_visible(False)
        self.poweroff_all_btn = off_all
        self.clients_row.add_suffix(off_all)

        self.wakeup_switch = Adw.SwitchRow(
            title=_("Acordar o PC"))
        explain(self.wakeup_switch, _("o adaptador pode tirar o computador da suspensão"))
        self.wakeup_switch.connect("notify::active", self._on_wakeup_switch)
        g_ad.add(self.wakeup_switch)
        home_page.add(g_ad)

        # Grupo controles
        self.g_ctrl = Adw.PreferencesGroup(
            title=_("Seus controles"))
        self.g_ctrl.set_header_suffix(info_mark(
            _("Conectados ao adaptador • expanda para ajustes")))
        self.empty_status = EmptyState("input-gaming-symbolic")
        self._refresh_empty_state(0)
        self.empty_btn = Gtk.Button(label=_("Conectar um controle"))
        self.empty_btn.add_css_class("suggested-action")
        self.empty_btn.add_css_class("btn-std")
        self.empty_btn.set_valign(Gtk.Align.CENTER)
        self.empty_btn.set_halign(Gtk.Align.CENTER)
        self.empty_btn.connect("clicked", self.on_pair)
        # StatusPage sem child direto: embrulha botão numa box
        empty_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        empty_box.set_margin_top(8)
        empty_box.set_margin_bottom(8)
        empty_box.append(self.empty_status)
        empty_box.append(self.empty_btn)
        self.empty_wrap = empty_box
        self.g_ctrl.add(empty_box)
        self.cards: list[ControllerCard] = []
        controls_page.add(self.g_ctrl)

        # Grupo bateria
        self.g_bat = Adw.PreferencesGroup(title=_("Bateria"))
        self.bat_rows: list[Adw.ActionRow] = []
        controls_page.add(self.g_bat)

        # Grupo áudio/headset (xone expõe ALSA; xow geralmente não)
        self.g_audio = Adw.PreferencesGroup(
            title=_("Áudio"))
        self.g_audio.set_header_suffix(info_mark(
            _("Headset e roteamento via PipeWire/PulseAudio")))
        self.audio_status_row = Adw.ActionRow(
            title=_("Áudio do Xbox"), subtitle=_("verificando…"))
        audio_refresh = Gtk.Button(label=_("Atualizar"))
        audio_refresh.add_css_class("btn-std")
        audio_refresh.set_valign(Gtk.Align.CENTER)
        audio_refresh.connect("clicked",
                              lambda _b: self._refresh_audio_async())
        self.audio_status_row.add_suffix(audio_refresh)
        self.audio_status_row.set_activatable(False)
        self.g_audio.add(self.audio_status_row)
        self._audio_rows.append(self.audio_status_row)
        audio_page.add(self.g_audio)

        # Grupo Bluetooth (xpadneo/BlueZ)
        self.g_bt = Adw.PreferencesGroup(
            title=_("Bluetooth"))
        self.g_bt.set_header_suffix(info_mark(
            _("Controles Xbox pareados via BlueZ (xpadneo)")))
        self.bt_row = Adw.ActionRow(
            title=_("Controles pareados"))
        explain(self.bt_row, _("lista os controles já pareados"))
        bt_btn = Gtk.Button(label=_("Buscar"))
        bt_btn.add_css_class("btn-std")
        bt_btn.set_valign(Gtk.Align.CENTER)
        bt_btn.connect("clicked", self._on_bt_scan)
        self.bt_row.add_suffix(bt_btn)
        self.bt_row.set_activatable(False)
        self.g_bt.add(self.bt_row)
        self._bt_rows.append(self.bt_row)
        audio_page.add(self.g_bt)

        # Grupo sistema
        g_vib = Adw.PreferencesGroup(title=_("Vibração"))
        g_notify = Adw.PreferencesGroup(title=_("Notificações"))
        g_auto = Adw.PreferencesGroup(title=_("Pareamento e atualizações"))
        g_sys = Adw.PreferencesGroup(title=_("Sistema"))
        self.fw_row = Adw.ActionRow(title=_("Firmware"))
        fw_box = Gtk.Box(spacing=8)
        fw_box.set_valign(Gtk.Align.CENTER)
        self.fw_spin = Gtk.Spinner()
        self.fw_spin.set_visible(False)
        self.fw_install_btn = Gtk.Button(label=_("Instalar"))
        self.fw_install_btn.add_css_class("btn-std")
        self.fw_install_btn.set_valign(Gtk.Align.CENTER)
        self.fw_install_btn.set_tooltip_text(_("Roda o script oficial (pede senha de administrador)"))
        self.fw_install_btn.connect("clicked", self._on_fw_install)
        fw_copy = Gtk.Button.new_from_icon_name("edit-copy-symbolic")
        fw_copy.set_tooltip_text(_("Copiar comando de firmware (xone/xow)"))
        fw_copy.add_css_class("btn-icon")
        fw_copy.set_valign(Gtk.Align.CENTER)
        fw_copy.connect("clicked", self._on_copy_fw)
        fw_box.append(self.fw_spin)
        fw_box.append(self.fw_install_btn)
        fw_box.append(fw_copy)
        self.fw_row.add_suffix(fw_box)
        self.fw_row.set_activatable(False)
        g_sys.add(self.fw_row)

        # Opções de vibração (persistidas)
        self.rumble_dur = Gtk.Scale.new_with_range(
            Gtk.Orientation.HORIZONTAL, 100, 2000, 50)
        self.rumble_dur.set_value(self._prefs.get_int("rumble-duration"))
        self.rumble_dur.set_draw_value(True)
        self.rumble_dur.set_format_value_func(lambda _s, v: f"{v:.0f} ms")
        self.rumble_dur.set_size_request(140, -1)
        self.rumble_dur.set_valign(Gtk.Align.CENTER)
        self.rumble_dur.connect("value-changed", self._on_rumble_dur)
        dur_row = Adw.ActionRow(title=_("Duração"))
        explain(dur_row, _("em milissegundos"))
        dur_row.add_suffix(self.rumble_dur)
        dur_row.set_activatable(False)
        g_vib.add(dur_row)

        self.rumble_int = Gtk.Scale.new_with_range(
            Gtk.Orientation.HORIZONTAL, 0, 100, 5)
        self.rumble_int.set_value(self._prefs.get_int("rumble-strong"))
        self.rumble_int.set_draw_value(True)
        self.rumble_int.set_format_value_func(lambda _s, v: f"{v:.0f}%")
        self.rumble_int.set_size_request(140, -1)
        self.rumble_int.set_valign(Gtk.Align.CENTER)
        self.rumble_int.connect("value-changed", self._on_rumble_int)
        int_row = Adw.ActionRow(title=_("Força"))
        explain(int_row, _("ajusta os dois motores"))
        int_row.add_suffix(self.rumble_int)
        int_row.set_activatable(False)
        g_vib.add(int_row)

        self.rumble_weak = Gtk.Scale.new_with_range(
            Gtk.Orientation.HORIZONTAL, 0, 100, 5)
        self.rumble_weak.set_value(self._prefs.get_int("rumble-weak"))
        self.rumble_weak.set_draw_value(True)
        self.rumble_weak.set_format_value_func(lambda _s, v: f"{v:.0f}%")
        self.rumble_weak.set_size_request(140, -1)
        self.rumble_weak.set_valign(Gtk.Align.CENTER)
        self.rumble_weak.connect("value-changed", self._on_rumble_weak)
        weak_row = Adw.ActionRow(title=_("Motor fraco"))
        explain(weak_row, _("ajuste separado"))
        weak_row.add_suffix(self.rumble_weak)
        weak_row.set_activatable(False)
        g_vib.add(weak_row)

        # Permissões (udev + grupo dedicado)
        self.perm_row = Adw.ActionRow(title=_("Permissões"))
        perm_box = Gtk.Box(spacing=8)
        perm_box.set_valign(Gtk.Align.CENTER)
        self.perm_spin = Gtk.Spinner()
        self.perm_spin.set_visible(False)
        self.perm_btn = Gtk.Button(label=_("Ajustar"))
        self.perm_btn.add_css_class("btn-std")
        self.perm_btn.set_valign(Gtk.Align.CENTER)
        self.perm_btn.set_tooltip_text(
            _("Permite usar o adaptador sem pedir senha a cada vez"))
        self.perm_btn.connect("clicked", self._on_perm_fix)
        perm_box.append(self.perm_spin)
        perm_box.append(self.perm_btn)
        self.perm_row.add_suffix(perm_box)
        self.perm_row.set_activatable(False)
        g_sys.add(self.perm_row)

        vib_all = Gtk.Button(label=_("Testar todos"))
        vib_all.add_css_class("btn-std")
        vib_all.set_valign(Gtk.Align.CENTER)
        vib_all.connect("clicked", self._on_vibrate_all)
        vib_row = Adw.ActionRow(title=_("Testar"))
        explain(vib_row, _("vibra todos os controles"))
        vib_row.add_suffix(vib_all)
        vib_row.set_activatable(False)
        g_vib.add(vib_row)

        # Atualizações
        self.upd_row = Adw.ActionRow(
            title=_("Atualizações"),
            subtitle=_("versão {v}").format(v=APP_VERSION))
        self.upd_notes_btn = Gtk.Button(label=_("Notas"))
        self.upd_notes_btn.add_css_class("btn-std")
        self.upd_notes_btn.set_valign(Gtk.Align.CENTER)
        self.upd_notes_btn.set_visible(False)
        self.upd_notes_btn.connect("clicked", self._on_update_notes)
        self.upd_btn = Gtk.Button(label=_("Verificar"))
        self.upd_btn.add_css_class("btn-std")
        self.upd_btn.set_valign(Gtk.Align.CENTER)
        self.upd_btn.connect("clicked", self._on_check_updates)
        self.upd_row.add_suffix(self.upd_notes_btn)
        self.upd_row.add_suffix(self.upd_btn)
        self.upd_row.set_activatable(False)
        g_auto.add(self.upd_row)

        # Remapeamento via input-remapper (não reimplementamos uinput)
        self.remap_row = Adw.ActionRow(
            title=_("Remapear botões"))
        explain(self.remap_row, remap.hint())
        remap_btn = Gtk.Button(label=_("Abrir"))
        remap_btn.add_css_class("btn-std")
        remap_btn.set_valign(Gtk.Align.CENTER)
        remap_btn.connect("clicked", self._on_remap)
        self.remap_row.add_suffix(remap_btn)
        self.remap_row.set_activatable(False)
        g_sys.add(self.remap_row)

        # Serviço xow (legado)
        self.xow_row = Adw.ActionRow(title=_("Serviço xow"))
        xow_box = Gtk.Box(spacing=6)
        xow_box.set_valign(Gtk.Align.CENTER)
        self.xow_start_btn = Gtk.Button(label=_("Iniciar"))
        self.xow_stop_btn = Gtk.Button(label=_("Parar"))
        self.xow_logs_btn = Gtk.Button(label=_("Logs"))
        for b in (self.xow_start_btn, self.xow_stop_btn, self.xow_logs_btn):
            b.add_css_class("btn-std")
            b.set_valign(Gtk.Align.CENTER)
            xow_box.append(b)
        self.xow_start_btn.connect("clicked", lambda _b: self._xow_action("start"))
        self.xow_stop_btn.connect("clicked", lambda _b: self._xow_action("stop"))
        self.xow_logs_btn.connect("clicked", self._on_xow_logs)
        self.xow_row.add_suffix(xow_box)
        self.xow_row.set_activatable(False)
        g_sys.add(self.xow_row)

        # Preferências de comportamento
        self.notify_switch = Adw.SwitchRow(
            title=_("Notificações"))
        explain(self.notify_switch, _("conexão, desconexão e bateria baixa"))
        self.notify_switch.set_active(self._prefs.get_bool("notifications"))
        self.notify_switch.connect("notify::active", self._on_notifications)
        g_notify.add(self.notify_switch)

        self.updates_switch = Adw.SwitchRow(
            title=_("Atualizações automáticas"))
        explain(self.updates_switch, _("consulta releases no GitHub ao abrir"))
        self.updates_switch.set_active(self._prefs.get_bool("check-updates"))
        self.updates_switch.connect("notify::active", self._on_check_updates_pref)
        g_auto.add(self.updates_switch)

        self.pair_auto_list = Gtk.StringList.new(
            [_("Nunca"), _("30 segundos"), _("60 segundos"), _("120 segundos")])
        self.pair_auto = Gtk.DropDown(model=self.pair_auto_list)
        self.pair_auto.set_valign(Gtk.Align.CENTER)
        self.pair_auto.set_selected(self._pair_auto_index())
        self.pair_auto.connect("notify::selected", self._on_pair_auto)
        self.pair_auto_row = Adw.ActionRow(
            title=_("Desligar pareamento"))
        explain(self.pair_auto_row, _("evita deixar o adaptador visível para sempre"))
        self.pair_auto_row.add_suffix(self.pair_auto)
        self.pair_auto_row.set_activatable(False)
        g_auto.add(self.pair_auto_row)

        self.refresh_spin = Gtk.SpinButton.new_with_range(5, 120, 5)
        self.refresh_spin.set_value(self._prefs.get_int("refresh-interval"))
        self.refresh_spin.set_valign(Gtk.Align.CENTER)
        self.refresh_spin.connect("value-changed", self._on_refresh_interval)
        self.refresh_row = Adw.ActionRow(
            title=_("Atualizar a cada"))
        explain(self.refresh_row, _("segundos entre atualizações automáticas"))
        self.refresh_row.add_suffix(self.refresh_spin)
        self.refresh_row.add_suffix(self._unit("s"))
        self.refresh_row.set_activatable(False)
        g_auto.add(self.refresh_row)

        self.low_bat_spin = Gtk.SpinButton.new_with_range(5, 50, 5)
        self.low_bat_spin.set_value(self._prefs.get_int("low-battery"))
        self.low_bat_spin.set_valign(Gtk.Align.CENTER)
        self.low_bat_spin.connect("value-changed", self._on_low_battery)
        self.low_bat_row = Adw.ActionRow(
            title=_("Aviso de bateria"))
        explain(self.low_bat_row, _("percentual para notificar (quando confiável)"))
        self.low_bat_row.add_suffix(self.low_bat_spin)
        self.low_bat_row.add_suffix(self._unit("%"))
        self.low_bat_row.set_activatable(False)
        g_notify.add(self.low_bat_row)

        reset_btn = Gtk.Button(label=_("Restaurar padrões"))
        reset_btn.add_css_class("btn-std")
        reset_btn.set_valign(Gtk.Align.CENTER)
        reset_btn.connect("clicked", self._on_reset_prefs)
        self.reset_row = Adw.ActionRow(
            title=_("Padrões"))
        explain(self.reset_row, _("voltar aos valores padrão"))
        self.reset_row.add_suffix(reset_btn)
        self.reset_row.set_activatable(False)
        g_sys.add(self.reset_row)
        for group in (g_vib, g_notify, g_auto, g_sys):
            settings_page.add(group)

        stack = Adw.ViewStack()
        stack.set_vexpand(True)
        stack.add_titled_with_icon(home_page, "home", _("Início"),
                                   "go-home-symbolic")
        stack.add_titled_with_icon(controls_page, "controls", _("Controles"),
                                   "input-gaming-symbolic")
        stack.add_titled_with_icon(audio_page, "audio", _("Áudio"),
                                   "audio-volume-high-symbolic")
        stack.add_titled_with_icon(settings_page, "settings", _("Ajustes"),
                                   "preferences-system-symbolic")
        self.tab_stack = stack
        header.set_title_widget(self.window_title)
        self.nav_rail = NavRail(stack)
        bottom_bar = Adw.ViewSwitcherBar()
        bottom_bar.set_stack(stack)

        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        body.append(header)
        body.append(self.banner)
        stack.set_hexpand(True)
        middle = Gtk.Box()
        middle.append(self.nav_rail)
        middle.append(stack)
        body.append(middle)
        body.append(bottom_bar)

        narrow = Adw.Breakpoint.new(
            Adw.BreakpointCondition.parse("max-width: 680sp"))
        narrow.add_setter(self.nav_rail, "visible", False)
        narrow.add_setter(self.hero_art, "visible", False)
        narrow.add_setter(bottom_bar, "reveal", True)
        self.add_breakpoint(narrow)
        self.set_size_request(360, 360)

        self.toasts = Adw.ToastOverlay()
        self.toasts.set_child(body)
        self.set_content(self.toasts)

        self._updating_switch = False
        self._fp_ctrl = None
        self._fp_bat = None
        self._update_check_id = None
        self._auto_refresh_id = None
        GLib.idle_add(self.on_refresh, None)
        self._schedule_auto_refresh()
        self._start_monitors()
        # verificação de atualização em 2º plano (não trava a UI)
        if self._prefs.get_bool("check-updates"):
            self._update_check_id = GLib.timeout_add_seconds(3, self._auto_update_check)
        self.connect("close-request", self._on_window_close)

    @staticmethod
    def _unit(text: str) -> Gtk.Label:
        label = Gtk.Label(label=text, width_chars=2, xalign=0)
        label.add_css_class("unit")
        return label

    def _stat_card(self, label: str, icon: str):
        box = Gtk.Box(spacing=12)
        box.add_css_class("stat-card")
        image = Gtk.Image.new_from_icon_name(icon)
        image.set_pixel_size(24)
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        value = Gtk.Label(label="—", xalign=0)
        value.add_css_class("stat-value")
        caption = Gtk.Label(label=label, xalign=0)
        caption.add_css_class("stat-label")
        caption.set_wrap(True)
        text.append(value)
        text.append(caption)
        box.append(image)
        box.append(text)
        return box, value, caption

    def _build_hero(self):
        """Painel com a situação e o controle; os números vêm embaixo."""
        self.hero_title = Gtk.Label(label=_("Verificando…"), xalign=0)
        self.hero_title.add_css_class("hero-title")
        self.hero_title.set_wrap(True)
        self.hero_title.set_max_width_chars(12)  # reserva espaço ao desenho
        self.hero_subtitle = Gtk.Label(xalign=0)
        self.hero_subtitle.add_css_class("hero-subtitle")
        self.hero_subtitle.set_wrap(True)
        self.hero_subtitle.set_max_width_chars(28)
        self.hero_btn = Gtk.Button()
        self.hero_btn.add_css_class("btn-hero")
        self.hero_btn.set_halign(Gtk.Align.START)
        self.hero_btn.set_margin_top(12)
        self.hero_btn.set_visible(False)
        self.hero_btn.connect("clicked", self._on_hero_button)

        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        text.set_hexpand(True)
        text.set_valign(Gtk.Align.CENTER)
        self.hero_mark = info_mark()
        heading = Gtk.Box(spacing=10)
        heading.append(self.hero_title)
        heading.append(self.hero_mark)
        text.append(heading)
        text.append(self.hero_subtitle)
        text.append(self.hero_btn)

        self.hero_art = ControllerArt(290, 206)
        self.hero_art.set_valign(Gtk.Align.CENTER)

        self.hero = Gtk.Box(spacing=18)
        self.hero.add_css_class("hero")
        self.hero.append(text)
        self.hero.append(self.hero_art)

        stats = Gtk.FlowBox()
        stats.add_css_class("stats")
        stats.set_selection_mode(Gtk.SelectionMode.NONE)
        stats.set_max_children_per_line(3)
        stats.set_min_children_per_line(1)
        stats.set_column_spacing(10)
        stats.set_row_spacing(10)
        stats.set_homogeneous(True)
        ctrl, self.hero_ctrl_value, _cap = self._stat_card(
            _("Controles"), "input-gaming-symbolic")
        bat, self.hero_bat_value, self.hero_bat_caption = self._stat_card(
            _("Bateria"), "battery-good-symbolic")
        fw, self.hero_fw_value, _cap = self._stat_card(
            _("Firmware"), "application-x-firmware-symbolic")
        for card in (ctrl, bat, fw):
            stats.insert(Gtk.FlowBoxChild(child=card, focusable=False), -1)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        box.append(self.hero)
        box.append(stats)
        return box

    def _unbound_text(self, clients: int) -> str:
        """Explica o caso em que o adaptador vê um controle sem driver."""
        text = _("O adaptador vê {n} dispositivo(s), mas nenhum driver de "
                 "gamepad o assumiu.").format(n=clients)
        if detector.kernel_modules_present():
            return text + " " + _("Verifique se o módulo xone_gip_gamepad "
                                  "está carregado.")
        return text + " " + _("O kernel foi atualizado: reinicie o computador.")

    def _hero_battery(self, bats: list[dict]):
        """Só mostra porcentagem quando ela é medida, nunca estimada."""
        known = [b for b in bats if battery_pct(b) >= 0]
        self.hero_bat_caption.set_text(
            _("Menor bateria") if len(known) > 1 else _("Bateria"))
        if not known:
            self.hero_bat_value.set_text("—")
            return
        lowest = min(known, key=battery_pct)
        if battery_is_reliable(lowest):
            self.hero_bat_value.set_text(f"{battery_pct(lowest)}%")
        else:
            self.hero_bat_value.set_text(
                (battery_level_text(lowest) or "—").capitalize())

    def _update_hero(self, info, pairing: bool, bats: list[dict],
                     clients: int = 0):
        count = len(self.cards)
        state = getattr(info, "state", "") or ""
        self.hero_ctrl_value.set_text(str(count))
        self._hero_battery(bats if count else [])
        if info.name not in ("xone", "xow"):
            self.hero_fw_value.set_text("—")
        if pairing:
            title = _("Pareando…")
            text = _("O adaptador está visível para novos controles.")
        elif info.name == "xone" and not count and clients > 0:
            title = _("Controle sem driver")
            text = self._unbound_text(clients)
        elif info.name == "xone" and count:
            title = _("Tudo pronto")
            text = (_("1 controle conectado.") if count == 1
                    else _("{n} controles conectados.").format(n=count))
        elif info.name == "xone":
            title = _("Adaptador pronto")
            text = _("Conecte um controle para começar.")
        elif info.name == "xow" and state != "xow-stopped":
            title = _("xow ativo")
            text = _("Driver legado xow em execução.")
        elif state == "xow-stopped":
            title = _("Serviço parado")
            text = _("Inicie o serviço xow para conectar.")
        elif state == "dongle-no-driver":
            title = _("Driver inativo")
            text = _("O adaptador foi detectado, mas o driver xone não está ativo.")
        else:
            title = _("Adaptador ausente")
            text = _("Conecte o Xbox Wireless Adapter para começar.")
        self.hero_title.set_text(title)
        self.hero_subtitle.set_text(text)
        self._style_hero(info.name, state, pairing, count,
                         unbound=info.name == "xone" and not count
                         and clients > 0)

    def _style_hero(self, driver: str, state: str, pairing: bool,
                    count: int, unbound: bool):
        """Luz do painel, desenho e botão acompanham a situação."""
        ready = driver in ("xone", "xow") and state != "xow-stopped"
        if pairing:
            look = "pairing"
        elif unbound or state in ("xow-stopped", "dongle-no-driver"):
            look = "alert"
        else:
            look = "" if ready else "offline"
        # problema fica escrito; explicação vai para o balão
        self.hero_subtitle.set_visible(look == "alert")
        self.hero_mark.set_visible(look != "alert")
        set_mark_text(self.hero_mark, self.hero_subtitle.get_text())
        for name in ("pairing", "alert", "offline"):
            if name == look:
                self.hero.add_css_class(name)
            else:
                self.hero.remove_css_class(name)
        self.hero_art.set_state(
            bool(count), self.cards[0].family if self.cards else "one")
        self.hero_btn.set_label(
            _("Testar controle") if count else _("Conectar um controle"))
        self.hero_btn.set_visible(
            bool(count) or (ready and not pairing and not unbound))

    def _on_hero_button(self, _b):
        if self.cards:
            self.open_tester(self.cards[0].pad_path)
        else:
            self.on_pair()

    def _on_window_close(self, *_args):
        # descarta a coleta que ainda estiver em andamento
        self._generation += 1
        self._refresh_again = False
        for obj in (getattr(self, "_fs_monitor", None),
                    getattr(self, "_up_monitor", None)):
            try:
                obj.stop()
            except Exception:  # noqa: BLE001
                pass
        for attr in ("_auto_refresh_id", "_update_check_id", "_xow_countdown_id",
                     "_pair_auto_id", "_event_refresh_id"):
            sid = getattr(self, attr, None)
            if sid is not None:
                try:
                    GLib.source_remove(sid)
                except Exception:  # noqa: BLE001
                    pass
                setattr(self, attr, None)
        app = self.get_application()
        if app is not None and getattr(app, "_main_window", None) is self:
            app._main_window = None
        return False

    # ---- helpers ----
    def toast(self, msg: str):
        LOG.info(msg)
        self.toasts.add_toast(Adw.Toast.new(msg))

    def _install_shortcuts(self):
        controller = Gtk.ShortcutController()
        controller.set_scope(Gtk.ShortcutScope.GLOBAL)

        def add(accel: str, callback):
            trigger = Gtk.ShortcutTrigger.parse_string(accel)
            action = Gtk.CallbackAction.new(
                lambda *_a: (callback(), True)[1])
            controller.add_shortcut(Gtk.Shortcut.new(trigger, action))

        add("<Control>r", lambda: self.on_refresh())
        add("<Control>d", lambda: self._on_diagnostics())
        add("<Control>q", lambda: self.close())
        add("F1", lambda: self._on_about())
        self.add_controller(controller)

    def copy_text(self, text: str):
        try:
            provider = Gdk.ContentProvider.new_for_bytes(
                "text/plain;charset=utf-8", GLib.Bytes.new(text.encode()))
            self.get_clipboard().set_content(provider)
            self.toast(_("copiado para a área de transferência"))
        except Exception as e:  # noqa: BLE001
            self.toast(_("não foi possível copiar: {e}").format(e=e))

    def _on_banner_button(self, *_args):
        if self._banner_mode == "xow-stopped":
            self._xow_action("start")
        elif self._banner_mode == "no-driver":
            self.copy_text(
                "sudo modprobe xone_dongle\n"
                "# se o módulo não existir, instale o driver xone "
                "(akmods/DKMS ou COPR) e reinicie a sessão.\n"
                "xbox-wireless-gui --diagnose")

    def _notify(self, title: str, body: str = "", kind: str = "info"):
        try:
            self.banner.show(title, body, kind=kind, timeout=8)
        except Exception:  # noqa: BLE001
            pass
        if not self._prefs.get_bool("notifications"):
            return
        try:
            n = Gio.Notification.new(title)
            if body:
                n.set_body(body)
            n.set_icon(Gio.ThemedIcon.new("input-gaming-symbolic"))
            app = self.get_application()
            if app is not None and app.get_is_registered():
                app.send_notification(None, n)
        except Exception:  # noqa: BLE001
            pass

    def _schedule_auto_refresh(self):
        if self._auto_refresh_id is not None:
            try:
                GLib.source_remove(self._auto_refresh_id)
            except Exception:  # noqa: BLE001
                pass
            self._auto_refresh_id = None
        try:
            secs = max(5, min(120, int(self._prefs.get_int("refresh-interval"))))
        except Exception:  # noqa: BLE001
            secs = 15
        self._auto_refresh_id = GLib.timeout_add_seconds(secs, self._auto_refresh)

    def _on_refresh_interval(self, spin):
        try:
            self._prefs.set_int("refresh-interval", int(spin.get_value()))
        except Exception:  # noqa: BLE001
            pass
        self._schedule_auto_refresh()

    def _start_monitors(self):
        try:
            self._fs_monitor = monitor.FsMonitor(self._queue_event_refresh)
            self._fs_monitor.start()
        except Exception:  # noqa: BLE001
            self._fs_monitor = None
        try:
            self._up_monitor = monitor.UPowerMonitor(self._queue_event_refresh)
            self._up_monitor.start()
        except Exception:  # noqa: BLE001
            self._up_monitor = None

    def _queue_event_refresh(self):
        if self._event_refresh_id is not None:
            return
        self._event_refresh_id = GLib.timeout_add(400, self._event_refresh)

    def _event_refresh(self):
        self._event_refresh_id = None
        try:
            if self.get_visible():
                self.refresh_async()
        except Exception as e:  # noqa: BLE001
            LOG.debug("refresh por evento falhou: %s", e)
        return False

    def _pair_auto_index(self) -> int:
        val = self._prefs.get_int("pairing-auto-off")
        return {0: 0, 30: 1, 60: 2, 120: 3}.get(val, 0)

    def _on_pair_auto(self, dd, _pspec):
        try:
            idx = int(dd.get_selected())
            value = (0, 30, 60, 120)[idx] if 0 <= idx < 4 else 0
            self._prefs.set_int("pairing-auto-off", value)
        except Exception:  # noqa: BLE001
            pass

    def _on_notifications(self, sw, _pspec):
        try:
            self._prefs.set_bool("notifications", bool(sw.get_active()))
        except Exception:  # noqa: BLE001
            pass

    def _on_check_updates_pref(self, sw, _pspec):
        enabled = bool(sw.get_active())
        self._prefs.set_bool("check-updates", enabled)
        if not enabled and self._update_check_id is not None:
            try:
                GLib.source_remove(self._update_check_id)
            except Exception:  # noqa: BLE001
                pass
            self._update_check_id = None
        elif enabled and self._update_check_id is None:
            self._update_check_id = GLib.timeout_add_seconds(
                3, self._auto_update_check)

    def _on_low_battery(self, spin):
        try:
            self._prefs.set_int("low-battery", int(spin.get_value()))
        except Exception:  # noqa: BLE001
            pass

    def _on_reset_prefs(self, _b):
        for key, value in prefs.DEFAULTS.items():
            if isinstance(value, bool):
                self._prefs.set_bool(key, value)
            elif isinstance(value, float):
                self._prefs.set_double(key, value)
            elif isinstance(value, int):
                self._prefs.set_int(key, value)
            else:
                self._prefs.set_string(key, value)
        self.notify_switch.set_active(self._prefs.get_bool("notifications"))
        self.updates_switch.set_active(self._prefs.get_bool("check-updates"))
        self.pair_auto.set_selected(self._pair_auto_index())
        self.refresh_spin.set_value(self._prefs.get_int("refresh-interval"))
        self.low_bat_spin.set_value(self._prefs.get_int("low-battery"))
        self.rumble_dur.set_value(self._prefs.get_int("rumble-duration"))
        self.rumble_int.set_value(self._prefs.get_int("rumble-strong"))
        self.rumble_weak.set_value(self._prefs.get_int("rumble-weak"))
        self._schedule_auto_refresh()
        self.toast(_("preferências restauradas"))

    # ---- energia / wakeup ----
    def _refresh_wakeup(self, val: bool | None = None):
        if val is None:
            try:
                val = xone.get_wakeup()
            except Exception:  # noqa: BLE001
                val = None
        if val is None:
            return
        self._updating_wakeup = True
        try:
            self.wakeup_switch.set_active(bool(val))
        finally:
            self._updating_wakeup = False

    def _on_wakeup_switch(self, sw, _pspec):
        if getattr(self, "_updating_wakeup", False):
            return
        enabled = bool(sw.get_active())

        def work():
            ok, msg = xone.set_wakeup(enabled)
            GLib.idle_add(self.toast, msg)
        threading.Thread(target=work, daemon=True).start()

    def _on_poweroff_all(self, _b):
        self._confirm_poweroff(-1, _("todos os controles"))

    def poweroff_controller(self, index: int, led_id: str | None,
                            label: str):
        self._confirm_poweroff(index, label)

    def _confirm_poweroff(self, index: int, label: str):
        dlg = Adw.AlertDialog(
            heading=_("Desligar {l}?").format(l=label),
            body=_("O controle só volta ao apertar o botão Xbox. "
                   "Nenhum dado é apagado."))
        dlg.add_response("cancel", _("Cancelar"))
        dlg.add_response("ok", _("Desligar"))
        dlg.set_response_appearance("ok", Adw.ResponseAppearance.DESTRUCTIVE)
        dlg.connect("response",
                    lambda d, r: self._do_poweroff(d, r, index))
        dlg.present(self)

    def _do_poweroff(self, _dlg, resp: str, index: int):
        if resp != "ok":
            return
        dongle = self._selected_dongle()

        def work():
            ok, msg = xone.poweroff(index, dongle)
            GLib.idle_add(self._poweroff_done, ok, msg)
        threading.Thread(target=work, daemon=True).start()

    def _poweroff_done(self, ok: bool, msg: str):
        self.toast(msg)
        self.banner.show(_("Energia") if ok else _("Falha ao desligar"),
                         msg, kind="ok" if ok else "err", timeout=8)
        if ok:
            self.on_refresh()
        return False

    def rename_controller(self, serial: str, current: str):
        dlg = Adw.AlertDialog(
            heading=_("Renomear controle"),
            body=_("O nome fica salvo para este controle (série {s}).").format(s=serial))
        entry = Gtk.Entry()
        entry.set_text(current if current != _("Controle") else "")
        entry.set_placeholder_text(_("Ex.: Controle da sala"))
        dlg.set_extra_child(entry)
        dlg.add_response("cancel", _("Cancelar"))
        dlg.add_response("ok", _("Salvar"))
        dlg.set_response_appearance("ok", Adw.ResponseAppearance.SUGGESTED)

        def done(_d, resp):
            if resp == "ok":
                profiles.set_name(serial, entry.get_text())
                self.on_refresh()
        dlg.connect("response", done)
        dlg.present(self)

    # ---- diagnóstico / logs ----
    def _on_remap(self, _b):
        ok, msg = remap.open_tool()
        if ok:
            self.toast(msg)
            self.banner.show(_("Remapeamento"), msg, kind="ok", timeout=8)
            return
        self.copy_text(remap.hint())
        self.toast(_("input-remapper não encontrado — dica copiada"))
        self.banner.show(_("input-remapper não encontrado"),
                         remap.hint(), kind="warn", timeout=8)

    def _on_diagnostics(self, *_args):
        self.toast(_("coletando diagnóstico…"))

        def work():
            try:
                text = diagnostics.format_markdown()
            except Exception as e:  # noqa: BLE001
                text = _("falha ao coletar diagnóstico: {e}").format(e=e)
            GLib.idle_add(self._show_text_window,
                          _("Diagnóstico"), text)
        threading.Thread(target=work, daemon=True).start()

    def _show_text_window(self, title: str, text: str):
        win = Adw.Window(transient_for=self, title=title)
        use_gamer_style(win)
        win.set_default_size(780, 620)
        header = window_header(title)
        copy_btn = Gtk.Button.new_from_icon_name("edit-copy-symbolic")
        copy_btn.add_css_class("btn-icon")
        copy_btn.set_tooltip_text(_("Copiar"))
        a11y_label(copy_btn, _("Copiar"))
        copy_btn.connect("clicked", lambda _b: self.copy_text(text))
        header.pack_end(copy_btn)
        view = Gtk.TextView()
        view.set_editable(False)
        view.set_monospace(True)
        view.set_left_margin(10)
        view.set_right_margin(10)
        view.set_top_margin(8)
        view.set_bottom_margin(8)
        view.get_buffer().set_text(text)
        scrolled = Gtk.ScrolledWindow(vexpand=True)
        scrolled.set_child(view)
        panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        panel.add_css_class("panel")
        panel.append(scrolled)
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        body.append(header)
        body.append(content_clamp(panel, 820))
        win.set_content(body)
        win.present()
        return False

    def _on_xow_logs(self, _b):
        def work():
            text = xow.logs(120)
            GLib.idle_add(self._show_text_window, _("Logs do xow"), text)
        threading.Thread(target=work, daemon=True).start()

    def _xow_action(self, action: str):
        def show(msg: str):
            self.toast(msg)
            self.banner.show(_("Serviço xow"), msg, kind="info", timeout=8)

        def work():
            ok, msg = xow.service_control(action)
            GLib.idle_add(show, msg)
            GLib.idle_add(lambda: self.on_refresh() or False)
        threading.Thread(target=work, daemon=True).start()

    def _refresh_xow_row(self, info=None, active: bool | None = None):
        if active is None:
            try:
                active = xow.service_active()
            except Exception:  # noqa: BLE001
                active = False
        state = _("ativo") if active else _("parado")
        installed = getattr(info, "xow_installed", None)
        try:
            available = xow.available()
        except Exception:  # noqa: BLE001
            available = False
        self.xow_row.set_visible(bool(installed) or available)
        if installed is False:
            self.xow_row.set_subtitle(_("xow não instalado"))
        else:
            self.xow_row.set_subtitle(_("serviço {s}").format(s=state))
        self.xow_start_btn.set_sensitive(not active)
        self.xow_stop_btn.set_sensitive(active)

    # ---- bluetooth ----
    def _on_bt_scan(self, _b):
        self.bt_row.set_subtitle(_("procurando controles Bluetooth…"))

        def work():
            try:
                devices = bluetooth.xbox_devices()
            except Exception as e:  # noqa: BLE001
                devices = []
                GLib.idle_add(self.toast, str(e))
            GLib.idle_add(self._show_bt_devices, devices)
        threading.Thread(target=work, daemon=True).start()

    def _show_bt_devices(self, devices: list[dict]):
        self.bt_row.set_subtitle(
            _("{n} controle(s) Bluetooth pareado(s)").format(n=len(devices))
            if devices else _("nenhum controle Bluetooth pareado"))
        if not devices:
            self.toast(_("Nenhum controle Bluetooth pareado. "
                         "Pareie pelo bluetoothctl/Configurações."))
            return False
        win = Adw.Window(transient_for=self, title=_("Controles pareados"))
        win.set_default_size(600, 460)
        header = window_header(_("Controles pareados"),
                               _("BlueZ / xpadneo"))
        page = Adw.PreferencesPage()
        group = Adw.PreferencesGroup(
            title=_("Pareados no BlueZ"))
        group.set_header_suffix(info_mark(
            _("Selecione um controle para conectar")))
        for d in devices:
            row = Adw.ActionRow(title=d["name"], subtitle=d["mac"])
            conn = Gtk.Button(label=_("Conectar"))
            conn.add_css_class("btn-std")
            conn.set_valign(Gtk.Align.CENTER)
            conn.connect("clicked", lambda _b, mac=d["mac"]: self._bt_connect(mac))
            row.add_suffix(conn)
            group.add(row)
        page.add(group)
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        body.append(header)
        scrolled = Gtk.ScrolledWindow(vexpand=True)
        scrolled.set_child(content_clamp(page, 640))
        body.append(scrolled)
        win.set_content(body)
        win.present()
        return False

    def _bt_connect(self, mac: str):
        def show(ok: bool, msg: str):
            self.toast(msg)
            self.banner.show(_("Bluetooth"), msg,
                             kind="ok" if ok else "err", timeout=8)

        def work():
            ok, msg = bluetooth.connect(mac)
            if ok:
                bluetooth.trust(mac)
            GLib.idle_add(show, ok, msg)
            GLib.idle_add(lambda: self.on_refresh() or False)
        threading.Thread(target=work, daemon=True).start()

    # ---- áudio ----
    def _audio_status(self) -> dict:
        try:
            return audio.status()
        except Exception as e:  # noqa: BLE001
            return {"available": False, "cards": [], "sinks": [],
                    "sources": [], "error": str(e)}

    def _refresh_audio_async(self):
        def work():
            GLib.idle_add(self._refresh_audio, self._audio_status())
        threading.Thread(target=work, daemon=True).start()

    def _refresh_audio(self, st: dict | None = None):
        if st is None:
            st = self._audio_status()
        for row in self._audio_rows[1:]:
            try:
                self.g_audio.remove(row)
            except Exception:  # noqa: BLE001
                pass
        self._audio_rows = self._audio_rows[:1]
        if not st.get("available"):
            self.audio_status_row.set_subtitle(
                _("pactl não encontrado (PipeWire/PulseAudio)"))
            return False
        sinks = st.get("sinks") or []
        sources = st.get("sources") or []
        cards = st.get("cards") or []
        if not (sinks or sources or cards):
            self.audio_status_row.set_subtitle(
                _("nenhum áudio Xbox detectado (headset conectado?)"))
            return False
        self.audio_status_row.set_subtitle(
            _("Headset detectado"))
        for kind, items in (("sink", sinks), ("source", sources)):
            for number, it in enumerate(items):
                name = it["name"]
                label = _("Saída de áudio") if kind == "sink" else _("Microfone")
                if len(items) > 1:
                    label = f"{label} {number + 1}"
                row = Adw.ActionRow(title=label)
                row.set_tooltip_text(name)
                default_btn = Gtk.Button(label=_("Usar como padrão"))
                default_btn.add_css_class("btn-std")
                default_btn.set_valign(Gtk.Align.CENTER)
                default_btn.connect(
                    "clicked",
                    lambda _b, k=kind, n=name: self._audio_default(k, n))
                row.add_suffix(default_btn)
                vol = Gtk.Scale.new_with_range(
                    Gtk.Orientation.HORIZONTAL, 0, 150, 5)
                vol.set_size_request(120, -1)
                vol.set_hexpand(True)
                vol.set_draw_value(True)
                vol.set_format_value_func(lambda _s, v: f"{v:.0f}%")
                vol.set_valign(Gtk.Align.CENTER)
                # o valor atual entra antes do sinal, para não regravá-lo
                if it.get("volume") is not None:
                    vol.set_value(it["volume"])
                elif "volume" in it:
                    vol.set_sensitive(False)
                vol.connect("value-changed",
                            lambda s, k=kind, n=name: self._audio_volume(
                                k, n, int(s.get_value())))
                mute = Gtk.Switch()
                mute.set_valign(Gtk.Align.CENTER)
                mute.set_active(bool(it.get("muted")))
                mute.connect("notify::active",
                             lambda s, k=kind, n=name: self._audio_mute(
                                 k, n, bool(s.get_active())))
                a11y_label(mute, _("Mudo"))
                level_row = Adw.ActionRow(title=_("Volume"))
                level_row.add_suffix(vol)
                level_row.add_suffix(Gtk.Label(label=_("Mudo")))
                level_row.add_suffix(mute)
                for item_row in (row, level_row):
                    item_row.set_activatable(False)
                    self.g_audio.add(item_row)
                    self._audio_rows.append(item_row)
        return False

    def _audio_default(self, kind: str, name: str):
        def work():
            ok, msg = audio.set_default(kind, name)
            GLib.idle_add(self.toast, msg)
        threading.Thread(target=work, daemon=True).start()

    def _audio_volume(self, kind: str, name: str, percent: int):
        def work():
            ok, msg = audio.set_volume(kind, name, percent)
            if not ok:
                GLib.idle_add(self.toast, msg)
        threading.Thread(target=work, daemon=True).start()

    def _audio_mute(self, kind: str, name: str, muted: bool):
        def work():
            ok, msg = audio.set_mute(kind, name, muted)
            if not ok:
                GLib.idle_add(self.toast, msg)
        threading.Thread(target=work, daemon=True).start()

    def _selected_dongle(self, dongles: list[str] | None = None) -> str | None:
        dongles = self._dongles if dongles is None else dongles
        sel = self._prefs.get_string("selected-dongle")
        if sel and sel in dongles:
            return sel
        return dongles[0] if dongles else None

    def _on_dongle_selected(self, dd, _pspec):
        if getattr(self, "_loading_dongle", False):
            return
        i = dd.get_selected()
        if 0 <= i < len(self._dongles):
            self._prefs.set_string("selected-dongle", self._dongles[i])
            self.on_refresh()

    def _on_about(self, *_args):
        dlg = Adw.AboutDialog(
            application_name="Xbox Wireless GUI",
            version=APP_VERSION,
            comments=_("Gerencie o Xbox Wireless Adapter, controles, LED, "
                       "bateria, áudio e diagnóstico no Fedora (xone + xow)."),
            website="https://github.com/viniciussralves/xbox-wireless-gui",
            issue_url="https://github.com/viniciussralves/xbox-wireless-gui/issues",
            developers=["theone <viniciussralves92@gmail.com>"],
            copyright="© 2026 theone",
            license_type=Gtk.License.GPL_3_0)
        dlg.present(self)

    def _on_copy_fw(self, _b):
        cmd = ("sudo xow-get-firmware.sh" if self._driver_name() == "xow"
               else "sudo xone-get-firmware.sh")
        try:
            provider = Gdk.ContentProvider.new_for_bytes(
                "text/plain;charset=utf-8", GLib.Bytes.new(cmd.encode()))
            self.get_clipboard().set_content(provider)
            self.toast(_("Comando copiado: {cmd}").format(cmd=cmd))
        except Exception as e:  # noqa: BLE001
            self.toast(_("Copie manualmente: {cmd} ({e})").format(cmd=cmd, e=e))

    def _driver_name(self) -> str:
        return self._driver_name_cached or detector.detect().name

    def _refresh_firmware_row(self, st: dict | None = None):
        st = st or firmware.status(self._driver_name())
        self._fw_state = st.get("state", "")
        if hasattr(self, "hero_fw_value"):
            self.hero_fw_value.set_text(
                _("Instalado") if self._fw_state == "installed"
                else _("Pendente"))
        self.fw_row.set_tooltip_text(st["detail"])
        if st["state"] == "installed":
            files = st.get("files")
            self.fw_row.set_subtitle(
                _("Instalado ({n} arquivo(s))").format(n=len(files))
                if files else st["detail"])
        else:
            self.fw_row.set_subtitle(_("firmware ausente — {d}").format(d=st["detail"]))
        self.fw_install_btn.set_sensitive(not self._fw_busy and st["script"] is not None)
        self.fw_install_btn.set_visible(
            st["state"] != "installed" or st["script"] is not None)

    def _on_fw_install(self, _b):
        if self._fw_busy or getattr(self, "_fw_dialog", None) is not None:
            return
        dlg = Adw.AlertDialog(
            heading=_("Instalar firmware do adaptador?"),
            body=_("O script oficial pede a senha de administrador. O firmware é sujeito aos Termos de Uso da Microsoft, precisa de internet e pode levar minutos."))
        dlg.add_response("cancel", _("Cancelar"))
        dlg.add_response("ok", _("Instalar"))
        dlg.set_response_appearance("ok", Adw.ResponseAppearance.SUGGESTED)
        dlg.connect("response", self._on_fw_confirm)
        self._fw_dialog = dlg
        dlg.present(self)

    def _on_fw_confirm(self, _dlg, resp: str):
        self._fw_dialog = None
        if resp != "ok":
            return
        self._fw_busy = True
        self._refresh_firmware_row()
        self.fw_spin.set_visible(True)
        self.fw_spin.start()
        driver = self._driver_name()

        def work():
            ok, msg = firmware.install(driver)
            GLib.idle_add(self._fw_done, ok, msg)
        threading.Thread(target=work, daemon=True).start()

    def _fw_done(self, ok: bool, msg: str):
        self._fw_busy = False
        self.fw_spin.stop()
        self.fw_spin.set_visible(False)
        self.toast(msg)
        self.banner.show(_("Firmware") if ok else _("Falha no firmware"),
                         msg, kind="ok" if ok else "err", timeout=8)
        self._refresh_firmware_row()
        return False

    def _refresh_perm_row(self, force: bool = False, st: dict | None = None):
        now = time.time()
        if not force and st is None and now - self._perm_checked_at < 60:
            return
        self._perm_checked_at = now
        st = st or permissions.status()
        self.perm_row.set_subtitle(st["detail"])
        self.perm_btn.set_sensitive(not getattr(self, "_perm_busy", False))

    def _on_perm_fix(self, _b):
        if getattr(self, "_perm_busy", False):
            return
        self._perm_busy = True
        self._refresh_perm_row(force=True)
        self.perm_spin.set_visible(True)
        self.perm_spin.start()

        def work():
            ok, msg = permissions.install_fix()
            GLib.idle_add(self._perm_done, ok, msg)
        threading.Thread(target=work, daemon=True).start()

    def _perm_done(self, ok: bool, msg: str):
        self._perm_busy = False
        self.perm_spin.stop()
        self.perm_spin.set_visible(False)
        self.toast(msg)
        self.banner.show(_("Permissões") if ok else _("Falha nas permissões"),
                         msg, kind="ok" if ok else "err", timeout=8)
        self._refresh_perm_row(force=True)
        self.on_refresh()
        return False

    def _on_rumble_dur(self, scale):
        try:
            self._prefs.set_int("rumble-duration", int(scale.get_value()))
        except Exception:  # noqa: BLE001
            pass

    def _on_rumble_int(self, scale):
        try:
            v = int(scale.get_value())
            self._prefs.set_int("rumble-strong", v)
            self._prefs.set_int("rumble-weak", v)
            if hasattr(self, "rumble_weak"):
                self.rumble_weak.set_value(v)
        except Exception:  # noqa: BLE001
            pass

    def _on_rumble_weak(self, scale):
        try:
            self._prefs.set_int("rumble-weak", int(scale.get_value()))
        except Exception:  # noqa: BLE001
            pass

    def _auto_update_check(self):
        def work():
            res = updates.check(APP_VERSION)
            if res.get("newer"):
                GLib.idle_add(self._show_update, res["tag"],
                              res.get("url", ""), res.get("body", ""))
        self._update_check_id = None  # o timer acaba aqui
        threading.Thread(target=work, daemon=True).start()
        return False  # roda uma vez

    def _show_update(self, tag: str, url: str, body: str = ""):
        self._upd_url = url
        self._upd_body = body
        self.upd_row.set_subtitle(_("nova versão disponível: {t}").format(t=tag))
        self.upd_btn.set_label(_("Abrir"))
        self.upd_notes_btn.set_visible(bool(body))
        self.toast(_("Nova versão {t} disponível").format(t=tag))
        self.banner.show(_("Atualização disponível"),
                         _("Versão {t} publicada no GitHub.").format(t=tag),
                         kind="info", timeout=10)
        return False

    def _on_update_notes(self, _b):
        body = getattr(self, "_upd_body", "") or _("sem notas do release")
        self._show_text_window(_("Notas da atualização"), body)

    def _on_check_updates(self, _b):
        if getattr(self, "_upd_url", ""):
            Gtk.show_uri(self, self._upd_url, Gdk.CURRENT_TIME)
            return
        self.upd_btn.set_sensitive(False)

        def work():
            res = updates.check(APP_VERSION)
            GLib.idle_add(self._check_done, res)
        threading.Thread(target=work, daemon=True).start()

    def _check_done(self, res: dict):
        self.upd_btn.set_sensitive(True)
        if res.get("newer"):
            self._show_update(res["tag"], res.get("url", ""),
                              res.get("body", ""))
        else:
            self._upd_url = ""
            self.upd_btn.set_label(_("Verificar"))
            if res.get("tag"):
                self.upd_row.set_subtitle(_("você já está na última versão"))
                self.toast(_("Você já está na última versão"))
            elif res.get("error"):
                self.upd_row.set_subtitle(_("não foi possível verificar atualizações"))
                self.toast(_("Não foi possível verificar atualizações"))
            else:
                self.upd_row.set_subtitle(_("nenhum release publicado ainda"))
                self.toast(_("Nenhum release publicado ainda"))
        return False

    def _cancel_xow_countdown(self):
        if self._xow_countdown_id is not None:
            try:
                GLib.source_remove(self._xow_countdown_id)
            except Exception:  # noqa: BLE001
                pass
            self._xow_countdown_id = None
        self._xow_left = 0

    def _start_xow_countdown(self):
        self._cancel_xow_countdown()
        self._xow_left = 20
        self.pair_btn.set_sensitive(False)

        def tick():
            self._xow_left -= 1
            if self._xow_left <= 0:
                self.pair_btn.set_label(_("Parear (xow)"))
                self.pair_btn.set_sensitive(True)
                self._xow_countdown_id = None
                self.on_refresh()
                return False
            self.pair_btn.set_label(_("Pareando… {n}s").format(n=self._xow_left))
            return True
        self.pair_btn.set_label(_("Pareando… {n}s").format(n=self._xow_left))
        self._xow_countdown_id = GLib.timeout_add_seconds(1, tick)

    # ---- refresh ----
    def _auto_refresh(self):
        try:
            self.refresh_async()
        except Exception as e:  # noqa: BLE001
            print(f"auto-refresh falhou: {e}")
        return True  # mantém o timer

    def _collect(self) -> dict:
        """Lê sistema e dispositivos. Não toca em widgets."""
        def safe(function, *args):
            try:
                return function(*args)
            except Exception:  # noqa: BLE001
                return None

        info = detector.detect()
        dongles = info.dongles or (
            [info.dongle_sysfs] if info.dongle_sysfs else [])
        chosen = self._selected_dongle(dongles)
        due = time.time() - self._perm_checked_at >= 60
        return {
            "info": info,
            "dongles": dongles,
            "chosen": chosen,
            "pairing": xone.get_pairing(chosen),
            "clients": safe(xone.active_clients, chosen),
            "wakeup": safe(xone.get_wakeup),
            "xow_active": bool(safe(xow.service_active)),
            "bats": battery.list_batteries(),
            "ctrls": xone.list_controllers(),
            "pads": rumble.find_gamepads(),
            "firmware": firmware.status(info.name),
            "permissions": permissions.status() if due else None,
        }

    def refresh_async(self):
        """Atualiza sem travar a janela (timer, eventos e botão)."""
        if self._refreshing:
            self._refresh_again = True
            return
        self._refreshing = True
        generation = self._generation

        def work():
            try:
                snapshot = self._collect()
            except Exception as e:  # noqa: BLE001
                LOG.warning("atualização falhou: %s", e)
                snapshot = None
            GLib.idle_add(self._refresh_done, snapshot, generation)
        threading.Thread(target=work, daemon=True).start()

    def _refresh_done(self, snapshot: dict | None, generation: int):
        self._refreshing = False
        # um on_refresh mais novo já passou: não sobrescreve com dado velho
        if snapshot is not None and generation == self._generation:
            self._apply(snapshot)
        if self._refresh_again:
            self._refresh_again = False
            self.refresh_async()
        return False

    def on_refresh(self, *_args):
        self._apply(self._collect())

    def _apply(self, snap: dict):
        self._generation += 1
        self.refresh_btn.set_sensitive(False)
        try:
            info = snap["info"]
            self._driver_name_cached = info.name
            self._dongles = snap["dongles"]
            chosen = snap["chosen"]
            pairing = snap["pairing"]

            # seletor de dongle
            multi = len(self._dongles) > 1
            self.dongle_row.set_visible(multi)
            if multi:
                self._loading_dongle = True
                try:
                    self.dongle_list.splice(
                        0, self.dongle_list.get_n_items(),
                        [_("Adaptador {n}").format(n=i + 1)
                         for i in range(len(self._dongles))])
                    idx = self._dongles.index(chosen) if chosen in self._dongles else 0
                    self.dongle_drop.set_selected(idx)
                finally:
                    self._loading_dongle = False

            state = getattr(info, "state", "") or ""
            if info.name == "xone":
                self._cancel_xow_countdown()
                version = getattr(info, "xone_version", "") or ""
                self.driver_row.set_title(
                    _("Adaptador conectado (xone {v})").format(v=version)
                    if version else _("Adaptador conectado (xone)"))
                if pairing:
                    if self._pair_since is None:
                        self._pair_since = time.time()
                    since = time.strftime(
                        "%H:%M:%S", time.localtime(self._pair_since))
                    self.driver_row.set_subtitle(
                        _("Pareamento ligado desde {h}").format(h=since))
                    self._start_pair_auto_off()
                else:
                    self._pair_since = None
                    self._cancel_pair_auto_off()
                    self.driver_row.set_subtitle(_("Pareamento desligado"))
                self.pair_switch.set_visible(True)
                self.pair_manual_row.set_visible(False)
                self._updating_switch = True
                self.pair_switch.set_active(bool(pairing))
                self._updating_switch = False
                self._banner_mode = ""
                self.banner.clear_state()
            elif info.name == "xow":
                self._pair_since = None
                self._cancel_pair_auto_off()
                stopped = state == "xow-stopped"
                self.driver_row.set_title(
                    _("Driver xow (serviço parado)") if stopped
                    else _("Driver xow (legado)"))
                if self._xow_countdown_id is not None:
                    self.driver_row.set_subtitle(
                        _("pareando ({n}s restantes)").format(n=self._xow_left))
                else:
                    self.driver_row.set_subtitle(
                        _("serviço ativo: {s}").format(s=snap["xow_active"]))
                    self.pair_btn.set_label(_("Parear (xow)"))
                    self.pair_btn.set_sensitive(not stopped)
                self.pair_switch.set_visible(False)
                self.pair_manual_row.set_visible(not stopped)
                if stopped:
                    self._banner_mode = "xow-stopped"
                    self.banner.show_state(
                        "xow-stopped", _("Serviço xow está parado"),
                        _("Inicie o serviço para voltar a conectar controles."),
                        "warn", _("Iniciar xow"))
                else:
                    self._banner_mode = ""
                    self.banner.clear_state()
            else:
                self._cancel_xow_countdown()
                self._cancel_pair_auto_off()
                self._pair_since = None
                no_driver = state == "dongle-no-driver"
                self.driver_row.set_title(
                    _("Adaptador detectado, driver xone inativo") if no_driver
                    else _("Nenhum adaptador detectado"))
                self.driver_row.set_subtitle(
                    info.detail if no_driver
                    else _("plugue o adaptador 045e:02e6/02d1"))
                self.pair_switch.set_visible(False)
                self.pair_manual_row.set_visible(False)
                self.pair_btn.set_label(_("Parear (xow)"))
                self.pair_btn.set_sensitive(True)
                if no_driver:
                    self._banner_mode = "no-driver"
                    self.banner.show_state(
                        "no-driver", _("Adaptador sem driver xone"),
                        info.detail, "err", _("Copiar comando"))
                else:  # o resumo da aba Início já diz o que fazer
                    self._banner_mode = ""
                    self.banner.clear_state()

            clients = snap["clients"]
            count = 0
            try:
                count = clients.get("count", 0) if isinstance(clients, dict) else 0
                if clients is None:
                    raise ValueError("sem dados")
                self.clients_row.set_subtitle(
                    _("{n} dispositivo(s) no adaptador").format(n=count))
            except Exception:  # noqa: BLE001
                self.clients_row.set_subtitle("—")
            self._refresh_wakeup(snap["wakeup"])
            self._refresh_xow_row(info, snap["xow_active"])

            bats = snap["bats"]
            self._refresh_controllers(bats, snap["ctrls"], snap["pads"])
            self._refresh_batteries(bats)
            unbound = count if info.name == "xone" else 0
            self._refresh_empty_state(unbound)
            self._refresh_firmware_row(snap["firmware"])
            self._update_hero(info, bool(pairing), bats, unbound)
            self.g_conn.set_visible(info.name in ("xone", "xow"))
            self.poweroff_all_btn.set_visible(info.name == "xone" and count > 0)
            if snap["permissions"] is not None:
                self._refresh_perm_row(st=snap["permissions"])
            if not getattr(self, "_audio_loaded", False):
                self._audio_loaded = True
                self._refresh_audio_async()
            self._check_connection_notifications(bats)
            self._check_low_battery(bats)
        finally:
            self.refresh_btn.set_sensitive(True)

    def _refresh_empty_state(self, clients: int):
        unbound = isinstance(clients, int) and clients > 0 and not getattr(
            self, "cards", [])
        if unbound:
            title = _("Controle sem driver")
            text = self._unbound_text(clients)
        else:
            title = _("Nenhum controle conectado")
            text = _("Ative o pareamento e segure o botão de parear, no topo "
                     "do controle, até o botão Xbox piscar rápido.")
        self.empty_status.set_title(title)
        self.empty_status.set_description(text, problem=unbound)
        if hasattr(self, "empty_btn"):
            self.empty_btn.set_visible(not unbound)

    def _start_pair_auto_off(self):
        if self._pair_auto_id is not None:
            return
        try:
            seconds = int(self._prefs.get_int("pairing-auto-off"))
        except Exception:  # noqa: BLE001
            seconds = 0
        if seconds <= 0:
            return
        self._pair_auto_id = GLib.timeout_add_seconds(seconds, self._pair_auto_off)

    def _cancel_pair_auto_off(self):
        if self._pair_auto_id is not None:
            try:
                GLib.source_remove(self._pair_auto_id)
            except Exception:  # noqa: BLE001
                pass
            self._pair_auto_id = None

    def _pair_auto_off(self):
        self._pair_auto_id = None
        dongle = self._selected_dongle()

        def work():
            ok, msg = xone.set_pairing(False, dongle)
            GLib.idle_add(self.toast, msg)
            GLib.idle_add(lambda: self.on_refresh() or False)
        threading.Thread(target=work, daemon=True).start()
        return False

    def _check_connection_notifications(self, bats: list[dict]):
        current = {c.serial or c.get_title() for c in self.cards}
        if self._last_conn is not None and current != self._last_conn:
            added = current - self._last_conn
            removed = self._last_conn - current
            if added:
                self._notify(_("Controle conectado"),
                             ", ".join(sorted(added)), kind="ok")
            if removed:
                self._notify(_("Controle desconectado"),
                             ", ".join(sorted(removed)), kind="warn")
        self._last_conn = current

    def _check_low_battery(self, bats: list[dict]):
        threshold = self._prefs.get_int("low-battery")
        for b in bats:
            key = b.get("serial") or b.get("device") or "?"
            low = battery_is_low(b, threshold)
            if low and key not in self._low_notified:
                self._low_notified.add(key)
                self._notify(_("Bateria baixa"),
                             _("{d}: {l}").format(
                                 d=b.get("device", "?"),
                                 l=battery_level_text(b) or "?"),
                             kind="warn")
            elif not low:
                self._low_notified.discard(key)

    def _refresh_controllers(self, bats: list[dict] | None = None,
                             ctrls: list[dict] | None = None,
                             pads: list[dict] | None = None):
        if ctrls is None:
            ctrls = xone.list_controllers()
        if pads is None:
            pads = rumble.find_gamepads()
        if bats is None:
            bats = battery.list_batteries()

        fp = repr([(c.get("id"), c.get("mode"), c.get("brightness")) for c in ctrls]
                  + [(p.get("path"), p.get("name"), p.get("phys"),
                      p.get("uniq")) for p in pads]
                  + [(b.get("device"), b.get("percentage"), b.get("state"),
                      b.get("level"), b.get("time_empty"), b.get("time_full"),
                      b.get("serial"), b.get("is_reliable"))
                     for b in bats]
                  + [profiles.name_of(p["uniq"])
                     for p in pads if p.get("uniq")])
        if fp == self._fp_ctrl and self.cards:
            return  # nada mudou: evita reconstruir e roubar o foco (auto-refresh)
        self._fp_ctrl = fp

        # tira o foco de dentro do grupo antes de remover as linhas
        # (evita Gtk-CRITICAL grab_focus em row destacada)
        try:
            focus = self.get_focus()
            w = focus
            inside = False
            while w is not None:
                if w is self.g_ctrl:
                    inside = True
                    break
                w = w.get_parent()
            if inside:
                self.set_focus(None)
        except Exception:  # noqa: BLE001
            pass
        expanded = {c.get_title(): c.get_expanded() for c in self.cards}

        for c in self.cards:
            self.g_ctrl.remove(c)
        self.cards.clear()

        used_bats: set[int] = set()

        def take_battery(led_id: str | None,
                         serial: str | None = None) -> dict | None:
            # 1) serial é a chave estável (evdev uniq == UPower serial)
            if serial:
                for i, b in enumerate(bats):
                    if i not in used_bats and (b.get("serial") or "") == serial:
                        used_bats.add(i)
                        return b
            # 2) casa pelo native_path (ex.: led 'gip0.0:white:status' <-> 'gip0.0')
            if led_id:
                short = led_id.split(":")[0]
                for i, b in enumerate(bats):
                    if i in used_bats:
                        continue
                    np = (b.get("native_path") or "").strip()
                    if np and (led_id.startswith(np) or short == np):
                        used_bats.add(i)
                        return b
            return None

        def only_battery() -> dict | None:
            """Sem serial nem caminho: só quando não há ambiguidade."""
            found = [i for i, b in enumerate(bats)
                     if i not in used_bats and battery_pct(b) >= 0
                     and "headset" not in
                     f"{b.get('kind', '')} {b.get('device', '')}".lower()]
            if len(found) != 1:
                return None
            used_bats.add(found[0])
            return bats[found[0]]

        def short_led(led_id: str) -> str:
            # 'gip0.1:white:status' -> '1.2' (adapter.client, 1-based);
            # não usar só o adapter: dois controles no mesmo dongle
            # ficariam ambos como "Controle 1".
            base = (led_id or "").split(":")[0]
            if base.startswith("gip"):
                nums = base[3:].split(".")
                if len(nums) >= 2 and nums[0].isdigit() and nums[1].isdigit():
                    return f"{int(nums[0]) + 1}.{int(nums[1]) + 1}"
                if nums[0].isdigit():
                    return str(int(nums[0]) + 1)
                return base
            return base or led_id

        # Separa gamepads reais do dispositivo virtual de compatibilidade
        # "X-Box 360 pad" criado pelo xone para compatibilidade com jogos antigos.
        real_pads = [p for p in pads if not is_virtual_pad(p.get("name"))]
        virtual_pads = [p for p in pads if is_virtual_pad(p.get("name"))]
        if ctrls:
            # um cartão por controle físico (LED), anexando evdev + bateria
            items: list[dict] = []
            used_pad_paths: set[str] = set()

            def pad_for_led(led_id: str) -> dict | None:
                # xone expõe phys = 'gip0.0/input0'; casar com o LED evita
                # trocar controles quando a ordem do evdev muda.
                base = (led_id or "").split(":")[0]
                for p in real_pads:
                    if p.get("phys") and p["phys"].split("/")[0] == base:
                        return p
                return None

            for idx, c in enumerate(ctrls):
                pad = pad_for_led(c["id"])
                if pad is None and idx < len(real_pads):
                    cand = real_pads[idx]
                    if cand["path"] not in used_pad_paths:
                        pad = cand
                if pad is not None:
                    used_pad_paths.add(pad["path"])
                n = short_led(c["id"])
                items.append({"title": _("Controle {n}").format(n=n),
                              "sub": _("{model} • LED: {m}").format(
                                  model=model_name(pad),
                                  m=led_mode_label(str(c.get("mode")))),
                              "led": c["id"],
                              "led_info": c,
                              "family": model_family(pad),
                              "path": pad["path"] if pad else None,
                              "pad_name": pad["name"] if pad else None,
                              "serial": (pad.get("uniq") or "") if pad else ""})
            # evdev real sem LED correspondente (ex.: xow/Bluetooth): mostra à parte
            used_paths = set(used_pad_paths)
            for p in real_pads:
                if p["path"] not in used_paths:
                    items.append({"title": p["name"], "sub": model_name(p),
                                  "family": model_family(p),
                                  "led": None, "path": p["path"],
                                  "pad_name": p["name"],
                                  "serial": p.get("uniq") or ""})
        else:
            items = []
            for p in real_pads or virtual_pads:
                tag = _(" (virtual)") if is_virtual_pad(p.get("name")) else ""
                items.append({"title": f"{p['name']}{tag}",
                              "sub": model_name(p),
                              "family": model_family(p),
                              "led": None, "path": p["path"],
                              "pad_name": p["name"],
                              "serial": p.get("uniq") or ""})

        # quem desconectou recebe o perfil de LED de novo ao voltar
        self._applied_profiles &= {it.get("serial") for it in items}

        has_any = bool(items)
        self.empty_wrap.set_visible(not has_any)

        for it in items:
            serial = it.get("serial") or ""
            custom = profiles.name_of(serial) if serial else ""
            card = ControllerCard(
                it["title"], it["sub"], it["led"], self,
                pad_path=it["path"], led_info=it.get("led_info"),
                serial=serial, custom_name=custom, family=it["family"],
                connection=connection_kind(it["path"], it["led"]))
            if it["title"] in expanded:
                card.set_expanded(expanded[it["title"]])
            b = take_battery(it["led"], serial)
            if b is None and len(items) == 1:
                b = only_battery()
            if b:
                card.set_battery_info(b)
            if serial and serial not in self._applied_profiles \
                    and profiles.led_of(serial):
                self._applied_profiles.add(serial)
                card.apply_saved_profile()
            self.g_ctrl.add(card)
            self.cards.append(card)

    def _refresh_batteries(self, blist: list[dict] | None = None):
        if blist is None:
            blist = battery.list_batteries()
        fp = repr([(b.get("device"), b.get("percentage"), b.get("state"),
                    b.get("level"), b.get("time_empty"), b.get("time_full"),
                    b.get("serial"), b.get("is_reliable"))
                   for b in blist])
        # os cartões já mostram a bateria; evita duplicar a seção inteira
        self.g_bat.set_visible(not self.cards and bool(blist))
        if fp == self._fp_bat and self.bat_rows:
            return
        self._fp_bat = fp
        for r in self.bat_rows:
            self.g_bat.remove(r)
        self.bat_rows.clear()
        for b in blist:
            pct = battery_pct(b)
            reliable = battery_is_reliable(b)
            bar = Gtk.LevelBar(min_value=0, max_value=100)
            bar.set_hexpand(True)
            bar.set_valign(Gtk.Align.CENTER)
            pct_lbl = Gtk.Label()
            pct_lbl.add_css_class("bat-pct")
            if pct >= 0:
                style_bat_bar(bar, pct)
                if reliable:
                    pct_lbl.set_markup(f'<b>{pct}%</b>')
                else:
                    pct_lbl.set_markup(
                        f'<b>{battery_level_text(b) or f"≈{pct}%"}</b>')
            else:
                pct_lbl.set_markup('<b>—</b>')
            suffix = Gtk.Box(spacing=10)
            suffix.append(bar)
            suffix.append(pct_lbl)
            hist = Gtk.Button.new_from_icon_name("document-open-recent-symbolic")
            hist.add_css_class("btn-icon")
            hist.set_tooltip_text(_("Histórico de bateria"))
            a11y_label(hist, _("Histórico de bateria"))
            hist.add_css_class("btn-icon")
            hist.set_valign(Gtk.Align.CENTER)
            native = b.get("native_path") or b.get("serial") or ""
            hist.connect("clicked", lambda _btn, np=native,
                         dev=b.get("device", "?"):
                         self.show_battery_history(np, dev))
            suffix.append(hist)
            detail = bat_time_text(b)
            state = b.get("state", "")
            lvl = b.get("level", "?")
            parts = [state, _("nível {lvl}").format(lvl=lvl)] if lvl and lvl != "—" else [state]
            if detail and detail != state:
                parts.append(detail)
            if not reliable:
                parts.append(_("estimativa pelo nível"))
            sub = " • ".join(s for s in parts if s) if pct >= 0 else state
            row = Adw.ActionRow(title=b["device"], subtitle=sub)
            row.add_prefix(Gtk.Image.new_from_icon_name(
                b.get("icon") or ("battery-good-symbolic" if pct > 20 else "battery-empty-symbolic")))
            row.add_suffix(suffix)
            row.set_activatable(False)
            self.g_bat.add(row)
            self.bat_rows.append(row)
        if not self.bat_rows:
            row = Adw.ActionRow(title=_("Sem dados de bateria"))
            explain(row, _("o sistema não informou a bateria de nenhum controle"))
            row.set_activatable(False)
            self.g_bat.add(row)
            self.bat_rows.append(row)

    # ---- ações ----
    def _run_pair(self, action, on_ok=None, suffix: str = ""):
        if self._pair_busy:
            return
        self._pair_busy = True
        self.pair_switch.set_sensitive(False)
        self.pair_btn.set_sensitive(False)

        def work():
            try:
                ok, msg = action()
            except Exception as e:  # noqa: BLE001
                ok, msg = False, str(e)
            if ok and suffix:
                msg += suffix
            GLib.idle_add(self._pair_done, ok, msg, on_ok)
        threading.Thread(target=work, daemon=True).start()

    def _pair_done(self, ok: bool, msg: str, on_ok=None):
        self._pair_busy = False
        self.pair_switch.set_sensitive(True)
        self.pair_btn.set_sensitive(True)
        self.toast(msg)
        self.banner.show(
            _("Pareamento") if ok else _("Falha no pareamento"),
            msg, kind="ok" if ok else "err", timeout=8)
        if ok and on_ok is not None:
            on_ok()
        self.on_refresh()
        return False

    def _on_pair_switch(self, sw, _pspec):
        if self._updating_switch or self._pair_busy:
            return
        enabled = sw.get_active()
        dongle = self._selected_dongle()
        self._run_pair(lambda: xone.set_pairing(enabled, dongle))

    def on_pair(self, *_args):
        name = self._driver_name_cached or detector.detect().name
        if name == "xone":
            dongle = self._selected_dongle()
            self._run_pair(lambda: xone.set_pairing(True, dongle),
                           suffix=_(" • ligue o controle agora"))
        elif name == "xow" or xow.available():
            self._run_pair(xow.set_pairing, on_ok=self._start_xow_countdown)
        else:
            self.toast(_("Sem driver para parear"))
            self.on_refresh()

    def disconnect_bt(self, pad_path: str):
        def work():
            ok, msg = bluetooth.disconnect(pad_path)
            GLib.idle_add(self.toast, msg)
            GLib.idle_add(lambda: self.on_refresh() or False)
        threading.Thread(target=work, daemon=True).start()

    def vibrate_first(self, motor: str = "both"):
        pads = rumble.find_gamepads()
        if not pads:
            self.toast(_("Nenhum controle encontrado"))
            return
        real = [p for p in pads if not is_virtual_pad(p.get("name"))]
        self.vibrate_path((real or pads)[0]["path"], motor=motor)

    def vibrate_path(self, path: str, motor: str = "both"):
        dur = self._prefs.get_int("rumble-duration")
        strong, weak = prefs.rumble_magnitudes(self._prefs)
        if motor == "strong":
            weak = 0
        elif motor == "weak":
            strong = 0

        def work():
            ok, msg = rumble.rumble(path, duration_ms=dur,
                                    strong=strong, weak=weak)
            GLib.idle_add(self.toast, msg)
        # rumble dorme ~dur+0.2s: fora da thread da UI para não congelar
        threading.Thread(target=work, daemon=True).start()

    def _on_vibrate_all(self, _b):
        pads = rumble.find_gamepads()
        if not pads:
            self.toast(_("Nenhum controle encontrado"))
            return
        real = [p for p in pads if not is_virtual_pad(p.get("name"))]
        dur = self._prefs.get_int("rumble-duration")
        strong, weak = prefs.rumble_magnitudes(self._prefs)

        def work():
            for p in (real or pads):
                ok, msg = rumble.rumble(p["path"], duration_ms=dur,
                                        strong=strong, weak=weak)
                GLib.idle_add(self.toast, f"{p['name']}: {msg}")
        # fora da thread da UI (cada rumble dorme ~dur+0.2s)
        threading.Thread(target=work, daemon=True).start()

    def _on_open_tester(self, _b):
        self.open_tester(None)

    def open_tester(self, pad_path: str | None):
        if pad_path is None:
            pads = rumble.find_gamepads()
            real = [p for p in pads if not is_virtual_pad(p.get("name"))]
            pad_path = (real or pads)[0]["path"] if (real or pads) else None
        TesterWindow(self, initial_path=pad_path).present()

    def show_battery_history(self, native_path: str, device: str):
        BatteryHistoryWindow(self, native_path, device).present()


def _clients_json(dongle: str | None) -> dict:
    data = xone.active_clients(dongle)
    if not isinstance(data, dict):
        return {"count": 0, "slots": [], "all_slots": []}
    return {"count": data.get("count", 0),
            "slots": sorted(data.get("slots") or []),
            "all_slots": sorted(data.get("all_slots") or [])}


def _api_status() -> dict:
    """Status rápido para D-Bus (sem UPower/evdev bloqueantes)."""
    info = detector.detect()
    return {
        "app_version": APP_VERSION,
        "driver": info.name,
        "state": info.state,
        "detail": info.detail,
        "dongle": info.dongle_sysfs,
        "xone_version": info.xone_version,
        "pairing": xone.get_pairing(info.dongle_sysfs),
        "controllers": xone.list_controllers(),
        "active_clients": _clients_json(info.dongle_sysfs),
    }


def _status_dict() -> dict:
    info = detector.detect()
    return {
        "app_version": APP_VERSION,
        "driver": info.name,
        "state": info.state,
        "detail": info.detail,
        "dongle": info.dongle_sysfs,
        "xone_version": info.xone_version,
        "pairing": xone.get_pairing(info.dongle_sysfs),
        "controllers": xone.list_controllers(),
        "batteries": battery.list_batteries(),
        "active_clients": _clients_json(info.dongle_sysfs),
    }


def _cli(argv: list[str]) -> int | None:
    """CLI mínima para scripts/waybar; sem argumentos abre a GUI."""
    parser = argparse.ArgumentParser(
        prog="xbox-wireless-gui", add_help=False,
        description="Xbox Wireless GUI — CLI de status/controle")
    parser.add_argument("--status", action="store_true")
    parser.add_argument("--diagnose", action="store_true")
    parser.add_argument("--version", action="store_true")
    parser.add_argument("--background", action="store_true")
    parser.add_argument("--verbose", action="store_true")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--pair", choices=("on", "off"))
    parser.add_argument("--poweroff", nargs="?", const="-1")
    parser.add_argument("--led", nargs=3, metavar=("ID", "MODE", "BRILHO"))
    parser.add_argument("-h", "--help", action="store_true")
    try:
        ns, _unknown = parser.parse_known_args(argv)
    except SystemExit:
        return 2
    if ns.help:
        parser.print_help()
        return 0
    log.setup(verbose=bool(ns.verbose))
    if ns.version:
        print(f"xbox-wireless-gui {APP_VERSION}")
        return 0
    if ns.background:
        from backend import background
        return background.main()
    if ns.status:
        data = _status_dict()
        if ns.json:
            print(json.dumps(data, ensure_ascii=False, indent=2, default=str))
        else:
            print(f"driver: {data['driver']} ({data['state']})")
            print(f"dongle: {data['dongle'] or '—'}")
            print(f"pairing: {data['pairing']}")
            print(f"controles: {len(data['controllers'])}")
            for c in data["controllers"]:
                print(f"  - {c.get('id')} mode={c.get('mode')} "
                      f"brilho={c.get('brightness')}/{c.get('max_brightness')}")
            for b in data["batteries"]:
                if battery_is_reliable(b):
                    val = f"{b.get('percentage')}%"
                else:
                    val = f"nível {b.get('level') or '?'}"
                print(f"  bateria: {b.get('device')} {val}")
        return 0
    if ns.diagnose:
        print(diagnostics.format_markdown())
        return 0
    if ns.pair:
        info = detector.detect()
        if info.name == "xone":
            ok, msg = xone.set_pairing(ns.pair == "on", info.dongle_sysfs)
        elif info.name == "xow" or xow.available():
            if ns.pair == "off":
                ok, msg = False, _("o xow não permite desligar o pareamento (ele encerra sozinho)")
            else:
                ok, msg = xow.set_pairing()
        else:
            ok, msg = False, _("sem driver para parear")
        print(msg)
        return 0 if ok else 1
    if ns.poweroff is not None:
        try:
            index = int(ns.poweroff)
        except ValueError:
            print(_("índice {i} inválido").format(i=ns.poweroff))
            return 2
        ok, msg = xone.poweroff(index)
        print(msg)
        return 0 if ok else 1
    if ns.led:
        ok, msg = xone.set_led(*ns.led)
        print(msg)
        return 0 if ok else 1
    return None


class App(Adw.Application):
    def __init__(self):
        GLib.set_prgname(APP_ID)
        GLib.set_application_name("Xbox Wireless GUI")
        super().__init__(application_id=APP_ID,
                         flags=Gio.ApplicationFlags.DEFAULT_FLAGS)
        self._api = None

    def _register_api(self):
        if self._api is not None:
            return
        try:
            conn = self.get_dbus_connection()
            if conn is None:
                conn = Gio.bus_get_sync(Gio.BusType.SESSION, None)
            if conn is None:
                return

            def dongle():
                win = getattr(self, "_main_window", None)
                if win is not None:
                    return win._selected_dongle()
                return detector.detect().dongle_sysfs

            self._api = api.register(conn, {
                "status": _api_status,
                "refresh": lambda: getattr(self, "_main_window", None)
                and self._main_window.on_refresh(),
                "present": self.do_activate,
                "pairing": lambda enabled: xone.set_pairing(enabled, dongle()),
                "led": lambda cid, mode, val: xone.set_led(cid, mode, val),
                "poweroff": lambda index: xone.poweroff(index, dongle()),
            })
            LOG.info("API D-Bus registrada em %s", api.OBJECT_PATH)
        except Exception as e:  # noqa: BLE001
            LOG.debug("API D-Bus indisponível: %s", e)

    def do_activate(self):
        win = getattr(self, "_main_window", None)
        if win is None:
            win = MainWindow(self)
            self._main_window = win
        win.present()
        self._register_api()


def main() -> int:
    code = _cli(sys.argv[1:])
    if code is not None:
        return code
    app = App()
    # opções já tratadas em _cli: o GApplication não as conhece
    return app.run([a for a in sys.argv if a not in ("--verbose", "--json")])


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
