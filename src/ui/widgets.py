"""Estilo, medidas e widgets comuns às janelas."""
from __future__ import annotations
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Gtk, Adw, GLib  # noqa: E402

from backend.i18n import _


CSS = b"""
levelbar block { border-radius: 4px; min-height: 10px; }
levelbar block.filled { background: @success_bg_color; }
levelbar.warn block.filled { background: @warning_bg_color; }
levelbar.crit block.filled { background: @error_bg_color; }
.bat-pct { font-size: 14pt; font-weight: 800; }
.dim { font-size: 10pt; opacity: .75; }
.btn-std { min-width: 56px; min-height: 36px; border-radius: 9px; padding: 0 10px; }
.linked > button { min-height: 36px; padding: 0 12px; }
.btn-icon { min-width: 36px; min-height: 36px; border-radius: 9px; padding: 0; }

/* --- identidade visual / dashboard --- */
.hero {
    background-image: linear-gradient(135deg, alpha(@accent_bg_color, 0.20),
                                      alpha(@accent_bg_color, 0.03));
    border: 1px solid alpha(@accent_bg_color, 0.28);
    border-radius: 16px;
    padding: 14px;
}
.hero-title { font-size: 15pt; font-weight: 800; }
.hero-subtitle { font-size: 10pt; opacity: .80; }
.stat-card {
    background: alpha(@card_bg_color, 0.80);
    border: 1px solid alpha(@borders, 0.55);
    border-radius: 12px;
    padding: 8px 10px;
}
.stat-value { font-size: 14pt; font-weight: 800; }
.stat-label { font-size: 9pt; opacity: .70; }
.battery-chip {
    border-radius: 999px;
    padding: 3px 9px;
    font-size: 9pt;
    font-weight: 700;
    background: alpha(@success_bg_color, 0.16);
}
.battery-chip.low { background: alpha(@warning_bg_color, 0.20); color: @warning_color; }
.battery-chip.crit { background: alpha(@error_bg_color, 0.20); color: @error_color; }
.notification-bar {
    margin: 10px 18px 0 18px;
    padding: 11px 14px;
    border-radius: 12px;
    background: alpha(@card_bg_color, 0.96);
    border: 1px solid alpha(@borders, 0.65);
}
.notification-bar.info { border-left: 4px solid @accent_bg_color; }
.notification-bar.ok { border-left: 4px solid @success_color; }
.notification-bar.warn { border-left: 4px solid @warning_color; }
.notification-bar.err { border-left: 4px solid @error_color; }
.notification-title { font-weight: 700; }
.notification-detail { font-size: 9.5pt; opacity: .78; }
.panel {
    background: alpha(@card_bg_color, 0.65);
    border: 1px solid alpha(@borders, 0.55);
    border-radius: 16px;
    padding: 14px;
}
"""

# Escala única de fontes da interface: cada papel, um tamanho.
WINDOW_MARGIN = 18       # respiro externo padrão de janelas e páginas
WINDOW_SPACING = 12      # espaçamento vertical padrão


def window_header(title: str, subtitle: str = "") -> Adw.HeaderBar:
    header = Adw.HeaderBar()
    header.set_title_widget(Adw.WindowTitle(title=title, subtitle=subtitle))
    return header


def content_clamp(child: Gtk.Widget, width: int = 760,
                  margin: int = WINDOW_MARGIN) -> Adw.Clamp:
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL,
                  spacing=WINDOW_SPACING)
    box.set_margin_top(margin)
    box.set_margin_bottom(margin)
    box.set_margin_start(margin)
    box.set_margin_end(margin)
    box.append(child)
    clamp = Adw.Clamp()
    clamp.set_maximum_size(width)
    clamp.set_tightening_threshold(max(320, width - 180))
    clamp.set_child(box)
    return clamp


def a11y_label(widget, text: str):
    """Rótulo acessível para botões só de ícone."""
    try:
        widget.update_property([Gtk.AccessibleProperty.LABEL], [text])
    except Exception:  # noqa: BLE001
        pass


class EmptyState(Gtk.Box):
    """Ícone, título e explicação para uma lista vazia.

    O ``Adw.StatusPage`` tem rolagem própria e, dentro de um grupo de
    preferências, encolhe até sumir.
    """

    def __init__(self, icon_name: str):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        icon = Gtk.Image.new_from_icon_name(icon_name)
        icon.set_pixel_size(48)
        icon.add_css_class("dim-label")
        self._title = Gtk.Label()
        self._title.add_css_class("title-4")
        self._description = Gtk.Label()
        for label in (self._title, self._description):
            label.set_wrap(True)
            label.set_justify(Gtk.Justification.CENTER)
        self.append(icon)
        self.append(self._title)
        self.append(self._description)

    def set_title(self, text: str):
        self._title.set_text(text)

    def get_title(self) -> str:
        return self._title.get_text()

    def set_description(self, text: str):
        self._description.set_text(text)

    def get_description(self) -> str:
        return self._description.get_text()


class NotificationBar(Gtk.Revealer):
    """Barra de notificação detalhada, com título, detalhe e ação."""

    KINDS = {
        "info": "dialog-information-symbolic",
        "ok": "emblem-ok-symbolic",
        "warn": "dialog-warning-symbolic",
        "err": "dialog-error-symbolic",
    }

    def __init__(self):
        super().__init__()
        self.set_transition_type(Gtk.RevealerTransitionType.SLIDE_DOWN)
        self.set_transition_duration(180)
        self._timeout_id: int | None = None
        self._action_cb = None
        self._action_visible = False
        # aviso de estado em exibição (None = passageiro) e o que foi fechado
        self.state_key: str | None = None
        self.dismissed_key: str | None = None

        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        box.add_css_class("notification-bar")
        box.add_css_class("info")
        self._box = box
        self._icon = Gtk.Image.new_from_icon_name(self.KINDS["info"])
        self._icon.set_pixel_size(20)
        self._icon.set_valign(Gtk.Align.START)
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        text.set_hexpand(True)
        self._title = Gtk.Label()
        self._title.add_css_class("notification-title")
        self._title.set_halign(Gtk.Align.START)
        self._detail = Gtk.Label()
        self._detail.add_css_class("notification-detail")
        self._detail.set_halign(Gtk.Align.START)
        self._detail.set_wrap(True)
        self._detail.set_visible(False)
        text.append(self._title)
        text.append(self._detail)
        self._action = Gtk.Button()
        self._action.add_css_class("btn-std")
        self._action.set_valign(Gtk.Align.CENTER)
        self._action.set_visible(False)
        self._action.connect("clicked", self._on_action)
        close = Gtk.Button.new_from_icon_name("window-close-symbolic")
        close.add_css_class("btn-icon")
        close.set_valign(Gtk.Align.CENTER)
        close.set_tooltip_text(_("Fechar"))
        a11y_label(close, _("Fechar notificação"))
        close.connect("clicked", lambda _b: self.dismiss())
        box.append(self._icon)
        box.append(text)
        box.append(self._action)
        box.append(close)
        self.set_child(box)

    def _on_action(self, _b):
        if self._action_cb is not None:
            self._action_cb()
        self.set_revealed(False)

    def set_action(self, callback):
        self._action_cb = callback

    def set_button_label(self, label: str | None):
        self._action_visible = bool(label)
        self._action.set_visible(self._action_visible)
        if label:
            self._action.set_label(label)

    def set_title(self, text: str):
        self._title.set_text(text)

    def set_detail(self, text: str):
        self._detail.set_text(text)
        self._detail.set_visible(bool(text))

    def set_kind(self, kind: str):
        kind = kind if kind in self.KINDS else "info"
        for cls in ("info", "ok", "warn", "err"):
            self._box.remove_css_class(cls)
        self._box.add_css_class(kind)
        self._icon.set_from_icon_name(self.KINDS[kind])

    def set_revealed(self, revealed: bool):
        if self._timeout_id is not None:
            try:
                GLib.source_remove(self._timeout_id)
            except Exception:  # noqa: BLE001
                pass
            self._timeout_id = None
        self.set_reveal_child(bool(revealed))

    def get_revealed(self) -> bool:
        return bool(self.get_reveal_child())

    def show(self, title: str, detail: str = "", kind: str = "info",
             action_label: str | None = None, callback=None,
             timeout: int | None = None):
        self.state_key = None
        self.set_kind(kind)
        self.set_title(title)
        self.set_detail(detail)
        self.set_button_label(action_label)
        if callback is not None:
            self.set_action(callback)
        self.set_revealed(True)
        if timeout:
            self._timeout_id = GLib.timeout_add_seconds(timeout, self._auto_hide)

    def show_state(self, key: str, title: str, detail: str, kind: str,
                   action_label: str | None = None):
        """Aviso que vale enquanto a situação durar.

        Não cobre um aviso passageiro nem volta depois de fechado.
        """
        transient = self.get_revealed() and self.state_key is None
        if transient or key == self.dismissed_key:
            return
        self.show(title, detail, kind=kind, action_label=action_label)
        self.set_button_label(action_label)
        self.state_key = key

    def clear_state(self):
        """A situação passou; avisos passageiros continuam na tela."""
        if self.state_key is not None:
            self.set_revealed(False)
            self.state_key = None
        self.dismissed_key = None

    def dismiss(self):
        self.dismissed_key = self.state_key
        self.set_revealed(False)

    def _auto_hide(self):
        self._timeout_id = None
        self.set_reveal_child(False)
        return False
