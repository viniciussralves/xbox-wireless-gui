"""Gráfico do histórico de bateria."""
from __future__ import annotations
import math

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Gtk, Adw, GLib, Gdk  # noqa: E402

from backend import history
from backend.i18n import _
from ui.widgets import content_clamp, window_header


class BatteryHistoryWindow(Adw.Window):
    """Gráfico simples do histórico de carga de um controle (UPower)."""

    def __init__(self, parent: Gtk.Window, native_path: str, device: str):
        super().__init__(transient_for=parent,
                         title=_("Histórico de bateria"))
        self.set_default_size(680, 500)
        self.native_path = native_path
        self.device = device
        self.rows = history.get_history(native_path, hours=24)
        header = window_header(_("Histórico de bateria"), device)
        copy_btn = Gtk.Button.new_from_icon_name("edit-copy-symbolic")
        copy_btn.add_css_class("btn-icon")
        copy_btn.set_tooltip_text(_("Copiar resumo"))
        copy_btn.connect("clicked", self._on_copy)
        header.pack_end(copy_btn)
        self.area = Gtk.DrawingArea()
        self.area.set_content_width(560)
        self.area.set_content_height(240)
        self.area.set_hexpand(True)
        self.area.set_vexpand(True)
        self.area.set_draw_func(self._draw, None)
        self.area.set_accessible_role(Gtk.AccessibleRole.IMG)
        self.area.update_property(
            [Gtk.AccessibleProperty.LABEL],
            [_("Histórico de bateria de {d}").format(d=device)])
        s = history.summarize(self.rows)
        self.summary = Gtk.Label()
        self.summary.set_wrap(True)
        if s["count"]:
            self.summary.set_text(
                _("{n} amostras • mínimo {mn:.0f}% • máximo {mx:.0f}% • "
                  "último {last:.0f}%").format(
                      n=s["count"], mn=s["min"], mx=s["max"],
                      last=s["last"]))
        else:
            self.summary.set_text(_("sem histórico de bateria"))
        self.summary.add_css_class("dim")
        panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        panel.add_css_class("panel")
        panel.append(self.area)
        panel.append(self.summary)
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        body.append(header)
        body.append(content_clamp(panel, 680))
        self.set_content(body)

    def _on_copy(self, _b):
        s = history.summarize(self.rows)
        text = _("{d}: {n} amostras, mínimo {mn}%, máximo {mx}%, último {last}%").format(
            d=self.device, n=s["count"], mn=s["min"], mx=s["max"],
            last=s["last"])
        try:
            provider = Gdk.ContentProvider.new_for_bytes(
                "text/plain;charset=utf-8", GLib.Bytes.new(text.encode()))
            self.get_clipboard().set_content(provider)
        except Exception:  # noqa: BLE001
            pass

    def _draw(self, _area, cr, w: int, h: int, _data):
        try:
            fg = _area.get_style_context().get_color()
            FR, FG, FB = fg.red, fg.green, fg.blue
        except Exception:  # noqa: BLE001
            FR, FG, FB = 0.6, 0.6, 0.6
        cr.set_source_rgba(FR, FG, FB, 0.35)
        cr.set_line_width(1.0)
        x, y = 24, 16
        bw, bh, br = max(10, w - 48), max(10, h - 48), 12
        cr.new_path()
        cr.move_to(x + br, y)
        cr.line_to(x + bw - br, y)
        cr.arc(x + bw - br, y + br, br, -math.pi / 2, 0)
        cr.line_to(x + bw, y + bh - br)
        cr.arc(x + bw - br, y + bh - br, br, 0, math.pi / 2)
        cr.line_to(x + br, y + bh)
        cr.arc(x + br, y + bh - br, br, math.pi / 2, math.pi)
        cr.line_to(x, y + br)
        cr.arc(x + br, y + br, br, math.pi, math.pi * 1.5)
        cr.close_path()
        cr.stroke()
        if not self.rows:
            return
        vals = [max(0.0, min(100.0, r["value"])) for r in self.rows]
        n = len(vals)
        cr.set_line_width(2.2)
        cr.set_source_rgb(0.19, 0.82, 0.35)
        for i, v in enumerate(vals):
            x = 24 + (w - 48) * (i / max(1, n - 1))
            y = h - 24 - (h - 48) * (v / 100.0)
            if i == 0:
                cr.move_to(x, y)
            else:
                cr.line_to(x, y)
        cr.stroke()
