"""Gráfico do histórico de bateria."""
from __future__ import annotations

import cairo
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Gtk, Adw, GLib, Gdk  # noqa: E402

from backend import history
from backend.i18n import _
from ui.widgets import (ACCENT, INK, content_clamp, use_gamer_style,
                        window_header)


class BatteryHistoryWindow(Adw.Window):
    """Gráfico simples do histórico de carga de um controle (UPower)."""

    def __init__(self, parent: Gtk.Window, native_path: str, device: str):
        super().__init__(transient_for=parent,
                         title=_("Histórico de bateria"))
        use_gamer_style(self)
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
        left, top, right, bottom = 44, 14, w - 14, h - 14
        cr.set_font_size(11)
        cr.set_line_width(1.0)
        for mark in (0, 25, 50, 75, 100):
            y = bottom - (bottom - top) * mark / 100.0
            cr.set_source_rgba(*INK, 0.14)
            cr.move_to(left, y)
            cr.line_to(right, y)
            cr.stroke()
            text = f"{mark}%"
            cr.set_source_rgba(*INK, 0.70)
            cr.move_to(left - 8 - cr.text_extents(text).x_advance, y + 4)
            cr.show_text(text)
        if not self.rows:
            return
        vals = [max(0.0, min(100.0, r["value"])) for r in self.rows]
        points = [(left + (right - left) * i / max(1, len(vals) - 1),
                   bottom - (bottom - top) * v / 100.0)
                  for i, v in enumerate(vals)]
        # área sob a linha, esmaecendo até a base
        cr.move_to(points[0][0], bottom)
        for x, y in points:
            cr.line_to(x, y)
        cr.line_to(points[-1][0], bottom)
        cr.close_path()
        fade = cairo.LinearGradient(0, top, 0, bottom)
        fade.add_color_stop_rgba(0, *ACCENT, 0.38)
        fade.add_color_stop_rgba(1, *ACCENT, 0.02)
        cr.set_source(fade)
        cr.fill()
        cr.set_line_width(2.4)
        cr.set_source_rgb(*ACCENT)
        for x, y in points:
            cr.line_to(x, y)
        cr.stroke()
