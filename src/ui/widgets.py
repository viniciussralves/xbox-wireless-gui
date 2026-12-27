"""Estilo, medidas e widgets comuns às janelas."""
from __future__ import annotations
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Gtk, Adw, GLib  # noqa: E402

from backend.i18n import _
from ui import controller_art


# Verde Xbox usado no CSS e nos desenhos em cairo.
ACCENT = (0.22, 0.85, 0.33)
INK = (0.90, 0.95, 0.91)

CSS = b"""
/* --- paleta: preto esverdeado, luz verde do botao Xbox --- */
@define-color accent_bg_color #1f9e35;
@define-color accent_fg_color #ffffff;
@define-color accent_color #4fe06a;
@define-color window_bg_color #0a0e0b;
@define-color window_fg_color #e6f2e8;
@define-color view_bg_color #0d120e;
@define-color view_fg_color #e6f2e8;
@define-color headerbar_bg_color #0a0e0b;
@define-color headerbar_fg_color #e6f2e8;
@define-color card_bg_color #141b16;
@define-color card_fg_color #e6f2e8;
@define-color dialog_bg_color #141b16;
@define-color dialog_fg_color #e6f2e8;
@define-color popover_bg_color #18211b;
@define-color popover_fg_color #e6f2e8;
@define-color success_color #4fe06a;
@define-color success_bg_color #1f9e35;
@define-color warning_color #ffc83d;
@define-color warning_bg_color #e5a50a;
@define-color error_color #ff7a70;
@define-color error_bg_color #d13438;
@define-color line_color #26332a;

window.gamer { background-color: @window_bg_color; }
window.gamer headerbar { background: transparent; box-shadow: none; }
window.gamer .boxed-list, window.gamer list.boxed-list {
    background-color: @card_bg_color;
    border: 1px solid @line_color;
    box-shadow: none;
}
window.gamer preferencesgroup > box > box.header label.heading,
window.gamer preferencesgroup .heading { font-size: 12pt; font-weight: 800; }

/* --- medidores --- */
levelbar trough { background: transparent; }
levelbar block { border-radius: 3px; min-height: 8px; }
levelbar block.empty { background: #26332a; }
levelbar block.filled { background: @success_color; }
levelbar.warn block.filled { background: @warning_color; }
levelbar.crit block.filled { background: @error_color; }
scale trough { background: #26332a; min-height: 6px; }
scale highlight { background: @accent_color; }
.bat-pct { font-size: 14pt; font-weight: 800; }
.dim { font-size: 10pt; opacity: .75; }

/* --- botoes --- */
.btn-std { min-width: 56px; min-height: 36px; border-radius: 8px; padding: 0 10px; }
.linked > button { min-height: 36px; padding: 0 12px; }
.btn-icon { min-width: 36px; min-height: 36px; border-radius: 8px; padding: 0; }
.btn-hero {
    min-height: 44px;
    padding: 0 20px;
    border-radius: 8px;
    font-weight: 800;
    color: #04140a;
    background: @accent_color;
}
.btn-hero:hover { background: #74ec8a; }
.btn-hero:active { background: #35c451; }

/* --- menu lateral --- */
.rail { padding: 8px 0 12px 12px; }
.rail button {
    min-width: 76px;
    padding: 10px 4px;
    border-radius: 12px;
    background: transparent;
    color: alpha(@window_fg_color, .72);
    font-size: 9pt;
    font-weight: 700;
}
.rail button:hover { background: #141b16; color: @window_fg_color; }
.rail button:checked {
    background: alpha(@accent_bg_color, .24);
    color: @accent_color;
}

viewswitcherbar button:checked { color: @accent_color; }

/* --- painel principal --- */
.hero {
    background-color: #0f1711;
    background-image: radial-gradient(circle at 78% 45%,
        alpha(@accent_bg_color, .50), alpha(@accent_bg_color, 0) 62%);
    border: 1px solid @line_color;
    border-radius: 20px;
    padding: 22px;
}
.hero.offline {
    background-image: radial-gradient(circle at 78% 45%,
        alpha(#5b6b60, .28), alpha(#5b6b60, 0) 60%);
}
.hero.alert {
    background-image: radial-gradient(circle at 78% 45%,
        alpha(@warning_bg_color, .30), alpha(@warning_bg_color, 0) 60%);
}
@keyframes searching {
    from { border-color: @line_color; box-shadow: 0 0 0 0 alpha(@accent_color, .45); }
    to { border-color: @accent_color; box-shadow: 0 0 0 7px alpha(@accent_color, 0); }
}
.hero.pairing { animation: searching 1.4s ease-out infinite; }
.hero-title { font-size: 25pt; font-weight: 900; }
.hero-subtitle { font-size: 11pt; opacity: .82; }
.stats flowboxchild { padding: 0; }
.stat-card {
    background: @card_bg_color;
    border: 1px solid @line_color;
    border-radius: 14px;
    padding: 12px 14px;
}
.stat-card image { color: @accent_color; }
.stat-value { font-size: 15pt; font-weight: 800; font-feature-settings: "tnum"; }
.stat-label { font-size: 9pt; opacity: .72; }
.battery-chip {
    border-radius: 6px;
    padding: 3px 9px;
    font-size: 9pt;
    font-weight: 700;
    color: @success_color;
    background: alpha(@success_bg_color, 0.20);
}
.battery-chip.low { background: alpha(@warning_bg_color, 0.20); color: @warning_color; }
.battery-chip.crit { background: alpha(@error_bg_color, 0.24); color: @error_color; }

/* --- avisos --- */
.notification-bar {
    margin: 6px 18px 0 18px;
    padding: 11px 14px;
    border-radius: 12px;
    background: #18211b;
    border: 1px solid @line_color;
}
.notification-bar.info > image { color: @window_fg_color; }
.notification-bar.ok { border-color: alpha(@success_color, .55); }
.notification-bar.ok > image { color: @success_color; }
.notification-bar.warn { border-color: alpha(@warning_color, .55); }
.notification-bar.warn > image { color: @warning_color; }
.notification-bar.err { border-color: alpha(@error_color, .60); }
.notification-bar.err > image { color: @error_color; }
.notification-title { font-weight: 700; }
.notification-detail { font-size: 9.5pt; opacity: .80; }

.panel {
    background: @card_bg_color;
    border: 1px solid @line_color;
    border-radius: 16px;
    padding: 14px;
}
.panel.stage {
    background-image: radial-gradient(circle at 50% 42%,
        alpha(@accent_bg_color, .30), alpha(@accent_bg_color, 0) 60%);
}
/* --- explicacoes: marca discreta e balao ao passar o mouse --- */
.info-mark { opacity: .50; }
row:hover .info-mark, .info-mark:hover { opacity: 1; color: @accent_color; }
tooltip, tooltip.background {
    background-color: #1c2720;
    color: @window_fg_color;
    border: 1px solid alpha(@accent_color, .55);
    border-radius: 10px;
}
tooltip > box { padding: 6px 8px; }
.unit { opacity: .75; }
.readout { font-family: monospace; font-size: 9.5pt; opacity: .82; }
"""


def use_gamer_style(window: Gtk.Window):
    """Tema escuro próprio do app, igual em todas as janelas."""
    Adw.StyleManager.get_default().set_color_scheme(
        Adw.ColorScheme.FORCE_DARK)
    window.add_css_class("gamer")


class ControllerArt(Gtk.DrawingArea):
    """Controle decorativo: aceso quando há um conectado."""

    def __init__(self, width: int, height: int):
        super().__init__()
        self.family = "one"
        self.lit = False
        self._size = (width, height)
        self.set_accessible_role(Gtk.AccessibleRole.PRESENTATION)
        self.set_draw_func(self._draw)

    def do_measure(self, orientation, _for_size):
        """Encolhe na largura quando falta espaço para o texto ao lado."""
        width, height = self._size
        if orientation == Gtk.Orientation.HORIZONTAL:
            return min(width, 64), width, -1, -1
        return height, height, -1, -1

    def set_state(self, lit: bool, family: str = "one"):
        if (lit, family) != (self.lit, self.family):
            self.lit, self.family = lit, family
            self.queue_draw()

    def _draw(self, _area, cr, w: int, h: int):
        controller_art.draw(cr, w, h, {"xbox": self.lit}, self.family,
                            INK if self.lit else (0.50, 0.56, 0.52),
                            ACCENT, labels=False)


class NavRail(Gtk.Box):
    """Menu lateral ligado a um ``Adw.ViewStack``."""

    def __init__(self, stack: Adw.ViewStack):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.add_css_class("rail")
        self._stack = stack
        self.buttons: dict[str, Gtk.ToggleButton] = {}
        first = None
        for page in stack.get_pages():
            name = page.get_name()
            icon = Gtk.Image.new_from_icon_name(page.get_icon_name())
            icon.set_pixel_size(22)
            content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
            content.append(icon)
            content.append(Gtk.Label(label=page.get_title()))
            button = Gtk.ToggleButton(child=content)
            a11y_label(button, page.get_title())
            if first is None:
                first = button
            else:
                button.set_group(first)
            button.connect("toggled", self._on_toggled, name)
            self.buttons[name] = button
            self.append(button)
        stack.connect("notify::visible-child-name", self._sync)
        self._sync()

    def _on_toggled(self, button, name: str):
        if button.get_active():
            self._stack.set_visible_child_name(name)

    def _sync(self, *_args):
        button = self.buttons.get(self._stack.get_visible_child_name())
        if button is not None:
            button.set_active(True)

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


def info_mark(text: str = "") -> Gtk.Image:
    """Ícone cuja explicação aparece num balão ao passar o mouse."""
    mark = Gtk.Image.new_from_icon_name("help-about-symbolic")
    mark.add_css_class("info-mark")
    mark.set_valign(Gtk.Align.CENTER)
    set_mark_text(mark, text)
    return mark


def set_mark_text(mark: Gtk.Image, text: str):
    mark.set_tooltip_text(text)
    a11y_label(mark, text)


def explain(row, text: str):
    """Troca o subtítulo explicativo de uma linha por um balão.

    O balão vale para a linha toda; a marca fica antes dos controles.
    """
    mark = info_mark(text)
    row.add_suffix(mark)
    mark.get_parent().reorder_child_after(mark, None)
    if not isinstance(row, Adw.ExpanderRow):  # senão cobriria as filhas
        row.set_tooltip_text(text)
    row.update_property([Gtk.AccessibleProperty.DESCRIPTION], [text])
    return row


class EmptyState(Gtk.Box):
    """Ícone, título e explicação para uma lista vazia.

    O ``Adw.StatusPage`` tem rolagem própria e, dentro de um grupo de
    preferências, encolhe até sumir.
    """

    def __init__(self, icon_name: str):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        icon = Gtk.Image.new_from_icon_name(icon_name)
        icon.set_pixel_size(64)
        icon.add_css_class("dim-label")
        self._title = Gtk.Label()
        self._title.add_css_class("title-4")
        self._description = Gtk.Label()
        for label in (self._title, self._description):
            label.set_wrap(True)
            label.set_justify(Gtk.Justification.CENTER)
        self._mark = info_mark()
        heading = Gtk.Box(spacing=8, halign=Gtk.Align.CENTER)
        heading.append(self._title)
        heading.append(self._mark)
        self.append(icon)
        self.append(heading)
        self.append(self._description)

    def set_title(self, text: str):
        self._title.set_text(text)

    def get_title(self) -> str:
        return self._title.get_text()

    def set_description(self, text: str, problem: bool = False):
        """Só um problema fica escrito na tela; o resto vai para o balão."""
        self._description.set_text(text)
        self._description.set_visible(problem)
        self._mark.set_visible(not problem)
        set_mark_text(self._mark, text)

    def get_description(self) -> str:
        return self._description.get_text()


class NotificationBar(Gtk.Revealer):
    """Barra de notificação detalhada, com título, detalhe e ação."""

    KINDS = {
        "info": "dialog-information-symbolic",
        "ok": "object-select-symbolic",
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
