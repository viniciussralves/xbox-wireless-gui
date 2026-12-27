"""Testador de botões ao vivo."""
from __future__ import annotations
import math
import os
from collections import deque

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Gtk, Adw, GLib, Gdk  # noqa: E402

from backend import inputs, prefs
from backend.i18n import _
from backend.rumble import is_virtual_pad
from ui.widgets import UI_FONT_CANVAS, a11y_label, content_clamp, window_header


class TesterWindow(Adw.Window):
    """Testador de botões: desenho do controle Xbox com destaque ao vivo via evdev."""

    def __init__(self, parent: Gtk.Window, initial_path: str | None = None):
        super().__init__(transient_for=parent, title=_("Testar controle"))
        self.set_default_size(680, 640)
        self._dev = None
        self._limits: dict[int, tuple[int, int]] = {}
        self._state = inputs.new_state()
        self._watch_id: int | None = None
        self._devices: list[dict] = []
        self._raw: deque[str] = deque(maxlen=14)
        self._prefs = prefs.get_prefs()

        header = window_header(_("Testar controle"),
                               _("aperte os botões do controle"))
        reload_btn = Gtk.Button.new_from_icon_name("view-refresh-symbolic")
        reload_btn.add_css_class("btn-icon")
        reload_btn.set_tooltip_text(_("Procurar gamepads novamente"))
        a11y_label(reload_btn, _("Procurar gamepads novamente"))
        reload_btn.connect("clicked", lambda *_a: self._reload_devices(None))
        header.pack_start(reload_btn)
        copy_btn = Gtk.Button.new_from_icon_name("edit-copy-symbolic")
        copy_btn.add_css_class("btn-icon")
        copy_btn.set_tooltip_text(_("Copiar estado atual"))
        a11y_label(copy_btn, _("Copiar estado atual"))
        copy_btn.connect("clicked", self._on_copy_state)
        header.pack_end(copy_btn)

        self.dev_list = Gtk.StringList()
        self.dropdown = Gtk.DropDown(model=self.dev_list)
        self.dropdown.set_tooltip_text(_("Dispositivo de entrada"))
        self._loading_devices = False
        self.dropdown.connect("notify::selected", self._on_device_selected)
        dev_row = Adw.ActionRow(title=_("Controle"))
        dev_row.add_suffix(self.dropdown)
        dev_row.set_activatable(False)

        self.area = Gtk.DrawingArea()
        self.area.set_content_width(520)
        self.area.set_content_height(360)
        self.area.set_hexpand(True)
        self.area.set_vexpand(False)
        self.area.set_halign(Gtk.Align.CENTER)
        self.area.set_valign(Gtk.Align.CENTER)
        self.area.set_draw_func(self._draw, None)
        self.area.set_accessible_role(Gtk.AccessibleRole.IMG)
        self.area.update_property(
            [Gtk.AccessibleProperty.LABEL],
            [_("Desenho do controle Xbox com botões e eixos ao vivo")])
        self.area.update_property(
            [Gtk.AccessibleProperty.DESCRIPTION],
            [_("Use o testador para conferir botões, gatilhos e analógicos")])

        self.status_label = Gtk.Label(label=_("Nenhum botão pressionado"))
        self.status_label.add_css_class("dim")
        self.status_label.set_wrap(True)
        self.axis_label = Gtk.Label(label="LX 0.00  LY 0.00  •  RX 0.00  RY 0.00  •  LT 0%  RT 0%")
        self.axis_label.add_css_class("dim")
        self.axis_label.set_wrap(True)

        settings_group = Adw.PreferencesGroup(
            title=_("Leitura"),
            description=_("Escolha o controle e ajuste a zona morta"))
        settings_group.add(dev_row)
        # zona morta dos analógicos (só afeta o testador)
        self.dz_scale = Gtk.Scale.new_with_range(
            Gtk.Orientation.HORIZONTAL, 0.0, 0.5, 0.01)
        self.dz_scale.set_value(self._prefs.get_double("tester-deadzone"))
        self.dz_scale.set_draw_value(True)
        self.dz_scale.set_size_request(180, -1)
        self.dz_scale.set_valign(Gtk.Align.CENTER)
        self.dz_scale.set_tooltip_text(_("Ignora tremores pequenos dos analógicos"))
        self.dz_scale.connect("value-changed", self._on_deadzone)
        dz_row = Adw.ActionRow(title=_("Zona morta"),
                               subtitle=_("vale só para o desenho do testador"))
        dz_row.add_suffix(self.dz_scale)
        dz_row.set_activatable(False)
        settings_group.add(dz_row)

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        content.append(settings_group)
        panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        panel.add_css_class("panel")
        panel.append(self.area)
        panel.append(self.status_label)
        panel.append(self.axis_label)
        self.raw_label = Gtk.Label(label=_("eventos evdev aparecem aqui"))
        self.raw_label.add_css_class("dim")
        self.raw_label.set_wrap(True)
        self.raw_label.set_selectable(True)
        panel.append(self.raw_label)
        content.append(panel)
        # mapeamento evdev → botão (referência estática)
        try:
            from evdev import ecodes as _ec
            _rev: dict[int, str] = {}
            for _attr in dir(_ec):
                if _attr.startswith(("BTN_", "ABS_HAT")):
                    _rev.setdefault(getattr(_ec, _attr), _attr)
            map_exp = Adw.ExpanderRow(title=_("Mapeamento"),
                                      subtitle=_("código evdev → botão do desenho"))
            for _code, _name in sorted(inputs.key_map().items(),
                                       key=lambda kv: kv[1]):
                _row = Adw.ActionRow(title=_name.upper(),
                                     subtitle=str(_rev.get(_code, _code)))
                _row.set_activatable(False)
                map_exp.add_row(_row)
            map_group = Adw.PreferencesGroup(title=_("Referência evdev"))
            map_group.add(map_exp)
            content.append(map_group)
        except ImportError:
            pass
        hint = Gtk.Label(label=_("Dica: o dispositivo virtual “X-Box 360 pad” espelha o real — teste no “Microsoft Xbox Controller”."))
        hint.add_css_class("dim")
        hint.set_wrap(True)
        content.append(hint)

        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        body.append(header)
        scrolled = Gtk.ScrolledWindow(vexpand=True)
        scrolled.set_child(content_clamp(content, 760))
        body.append(scrolled)
        self.set_content(body)
        self.connect("close-request", self._on_close)

        self._reload_devices(initial_path)

    # ---- dispositivos ----
    def _reload_devices(self, initial_path: str | None = None):
        self._loading_devices = True  # ignora notify::selected durante a recarga
        try:
            self._devices = inputs.list_devices()
            self.dev_list.splice(0, self.dev_list.get_n_items(),
                                 [f"{d['name']}  ({d['path']})" for d in self._devices])
            idx = 0
            if initial_path:
                for i, d in enumerate(self._devices):
                    if d["path"] == initial_path:
                        idx = i
                        break
            else:
                for i, d in enumerate(self._devices):
                    if not is_virtual_pad(d.get("name")):
                        idx = i
                        break
            if self._devices:
                self.dropdown.set_selected(idx)
        finally:
            self._loading_devices = False
        # abertura única e explícita (set_selected acima foi ignorado de propósito)
        if self._devices:
            self._open(self._devices[idx]["path"])
        else:
            self._stop()
            self.status_label.set_text(_("Nenhum gamepad evdev encontrado (python3-evdev instalado?)"))

    def _on_device_selected(self, dd, _pspec):
        if self._loading_devices:
            return  # recarga em andamento; _reload_devices abre explicitamente
        i = dd.get_selected()
        if 0 <= i < len(self._devices):
            self._open(self._devices[i]["path"])

    def _deadzone(self) -> float:
        try:
            return max(0.0, min(0.5, float(self._prefs.get_double("tester-deadzone"))))
        except Exception:  # noqa: BLE001
            return 0.0

    def _on_deadzone(self, scale):
        try:
            self._prefs.set_double("tester-deadzone", float(scale.get_value()))
        except Exception:  # noqa: BLE001
            pass

    def _stop(self):
        if self._watch_id is not None:
            try:
                GLib.source_remove(self._watch_id)
            except Exception:  # noqa: BLE001
                pass
            self._watch_id = None
        if self._dev is not None:
            try:
                self._dev.close()
            except Exception:  # noqa: BLE001
                pass
            self._dev = None
        self._state["connected"] = False

    def _on_close(self, *_args):
        self._stop()
        return False

    def _open(self, path: str):
        self._stop()
        try:
            from evdev import InputDevice
        except ImportError:
            self.status_label.set_text(_("python3-evdev não instalado"))
            return
        try:
            dev = InputDevice(path)
            try:
                os.set_blocking(dev.fd, False)
            except Exception:  # noqa: BLE001
                pass
            limits = next((d["limits"] for d in self._devices if d["path"] == path), {})
            self._dev = dev
            self._limits = limits
            self._state = inputs.new_state(dev.name, path)
            self._state["connected"] = True
            # lê posição inicial dos eixos
            try:
                for code, (lo, hi) in limits.items():
                    try:
                        val = dev.absinfo(code).value
                    except OSError:
                        continue
                    inputs.apply_abs(self._state, code, val, limits,
                                     self._deadzone())
            except Exception:  # noqa: BLE001
                pass
            self._watch_id = GLib.io_add_watch(dev.fd, GLib.IO_IN, self._on_io)
            self.status_label.set_text(_("Lendo {name} — aperte os botões…").format(name=dev.name))
            self.area.queue_draw()
        except PermissionError:
            self.status_label.set_text(
                _("Sem permissão em {path} (uaccess/udev ou grupo xboxwireless)").format(path=path))
        except OSError as e:
            self.status_label.set_text(_("Falha ao abrir {path}: {e}").format(path=path, e=e))

    def _on_io(self, _fd, _cond):
        if self._dev is None:
            return False
        try:
            from evdev import ecodes
            changed = False
            logged = False
            # limita o lote para não monopolizar a thread da UI
            for _n in range(512):
                try:
                    ev = self._dev.read_one()
                except BlockingIOError:
                    break
                except OSError:
                    self.status_label.set_text(_("Dispositivo desconectado"))
                    self._state["connected"] = False
                    self._watch_id = None
                    try:
                        self._dev.close()
                    except OSError:
                        pass
                    self._dev = None
                    return False
                if ev is None:
                    break
                if ev.type == ecodes.EV_SYN:
                    # SYN_DROPPED = buffer transbordou, eventos perdidos:
                    # ressincroniza tudo em vez de deixar botão "grudado"
                    if ev.code == ecodes.SYN_DROPPED:
                        if inputs.resync(self._state, self._dev,
                                         self._limits, self._deadzone()):
                            changed = True
                    continue
                if ev.type == ecodes.EV_KEY:
                    name = inputs.code_name(ev.code)
                    self._raw.append(f"KEY {name}={ev.value}")
                    logged = True
                    if inputs.apply_key(self._state, ev.code, ev.value):
                        changed = True
                elif ev.type == ecodes.EV_ABS:
                    name = ecodes.bytype.get(ecodes.EV_ABS, {}).get(
                        ev.code, str(ev.code))
                    self._raw.append(f"ABS {name}={ev.value}")
                    logged = True
                    if inputs.apply_abs(self._state, ev.code, ev.value,
                                        self._limits, self._deadzone()):
                        changed = True
            if logged:
                self.raw_label.set_text("\n".join(self._raw))
            if changed:
                self._update_labels()
                self.area.queue_draw()
        except Exception as e:  # noqa: BLE001
            self.status_label.set_text(_("Erro de leitura: {e}").format(e=e))
            self._state["connected"] = False
            self._watch_id = None
            if self._dev is not None:
                try:
                    self._dev.close()
                except OSError:
                    pass
                self._dev = None
            return False
        return True

    def _update_labels(self):
        names = inputs.pressed_names(self._state)
        if names:
            self.status_label.set_text(_("Pressionados: {n}").format(
                n="  ".join(n.upper() for n in names)))
        else:
            hx, hy = self._state.get("hat", (0, 0))
            if hx or hy:
                self.status_label.set_text(
                    _("D-Pad: x={x:+d} y={y:+d}").format(x=hx, y=hy))
            else:
                self.status_label.set_text(_("Nenhum botão pressionado"))
        s = self._state
        self.axis_label.set_text(
            f"LX {s['lx']:+.2f}  LY {s['ly']:+.2f}  •  "
            f"RX {s['rx']:+.2f}  RY {s['ry']:+.2f}  •  "
            f"LT {s['lt']:.0%}  RT {s['rt']:.0%}")

    def _on_copy_state(self, _b):
        s = self._state
        text = "\n".join([
            _("Dispositivo: {n} ({p})").format(n=s.get("name", "?"),
                                               p=s.get("path", "?")),
            _("Pressionados: {n}").format(n=" ".join(inputs.pressed_names(s)) or "—"),
            f"LX {s['lx']:+.2f} LY {s['ly']:+.2f} "
            f"RX {s['rx']:+.2f} RY {s['ry']:+.2f} "
            f"LT {s['lt']:.0%} RT {s['rt']:.0%}",
            _("Últimos eventos:") + "\n" + ("\n".join(self._raw) or "—"),
        ])
        try:
            provider = Gdk.ContentProvider.new_for_bytes(
                "text/plain;charset=utf-8", GLib.Bytes.new(text.encode()))
            self.get_clipboard().set_content(provider)
        except Exception:  # noqa: BLE001
            pass

    # ---- desenho minimalista: grade quadrada, sem silhueta ----
    def _draw(self, _area, cr, w: int, h: int, _data):
        s = self._state
        # cor do tema (funciona no claro e no escuro)
        try:
            fg = _area.get_style_context().get_color()
            FR, FG, FB = fg.red, fg.green, fg.blue
        except Exception:  # noqa: BLE001
            FR, FG, FB = 0.55, 0.55, 0.57
        THIN, BOLD = 1.6, 3.2
        ON = (0.19, 0.82, 0.35)  # verde do botão acionado
        # padrão único: retangular, borda arredondada, simétrico
        BTN_W, BTN_H, BTN_R = 44, 32, 8

        scale = min(w / 520.0, h / 360.0)
        cr.save()
        cr.translate((w - 520 * scale) / 2.0, (h - 360 * scale) / 2.0)
        cr.scale(scale, scale)
        cr.set_line_cap(1)  # round
        cr.set_line_join(1)  # round

        def stroke(on: bool = False):
            if on:
                # botão acionado: halo translúcido + traço sólido (efeito "aceso")
                lw = cr.get_line_width()
                saved = cr.copy_path()
                cr.set_source_rgba(*ON, 0.22)
                cr.set_line_width(lw + 7)
                cr.stroke()
                cr.append_path(saved)
                cr.set_line_width(lw)
                cr.set_source_rgb(*ON)
                cr.stroke()
            else:
                cr.set_source_rgb(FR, FG, FB)
                cr.stroke()

        def text(x, y, label, size=UI_FONT_CANVAS, on: bool = False):
            cr.new_path()  # show_text deixa current-point; isola o caminho
            if on:
                cr.set_source_rgb(*ON)
            else:
                cr.set_source_rgb(FR, FG, FB)
            cr.set_font_size(size)
            ext = cr.text_extents(label)
            cr.move_to(x - ext.width / 2 - ext.x_bearing, y + ext.height / 2)
            cr.show_text(label)

        def rrect(x, y, w_, h_, r):
            """Retângulo padrão com borda arredondada."""
            r = min(r, w_ / 2.0, h_ / 2.0)
            cr.new_path()
            cr.move_to(x + r, y)
            cr.line_to(x + w_ - r, y)
            cr.arc(x + w_ - r, y + r, r, -math.pi / 2, 0)
            cr.line_to(x + w_, y + h_ - r)
            cr.arc(x + w_ - r, y + h_ - r, r, 0, math.pi / 2)
            cr.line_to(x + r, y + h_)
            cr.arc(x + r, y + h_ - r, r, math.pi / 2, math.pi)
            cr.line_to(x, y + r)
            cr.arc(x + r, y + r, r, math.pi, math.pi * 1.5)
            cr.close_path()

        def rbutton(x, y, w_=None, h_=None, label="", active=False, size=UI_FONT_CANVAS):
            """Botão retangular padrão; ativo ganha anel interno verde."""
            w_ = BTN_W if w_ is None else w_
            h_ = BTN_H if h_ is None else h_
            cr.new_path()
            cr.set_line_width(BOLD if active else THIN)
            rrect(x, y, w_, h_, BTN_R)
            stroke(active)
            if active:
                cr.set_line_width(1.2)
                rrect(x + 4, y + 4, w_ - 8, h_ - 8, max(BTN_R - 3, 2))
                stroke(True)
            text(x + w_ / 2, y + h_ / 2 + 0.5, label, size, active)

        # ---- LT / RT (barras arredondadas, simétricas) ----
        for i, (key, x) in enumerate((("lt", 40), ("rt", 370))):
            v = s["lt"] if key == "lt" else s["rt"]
            on = v > 0.05
            cr.new_path()
            cr.set_line_width(BOLD if on else THIN)
            rrect(x, 26, 110, 14, 7)
            stroke(on)
            if v > 0.01:
                cr.new_path()
                cr.set_line_width(2.0)
                cr.move_to(x + 6, 33)
                cr.line_to(x + 6 + 98 * v, 33)
                stroke(True)
            text(x + 55, 14, f"LT {s['lt']:.0%}" if i == 0 else f"RT {s['rt']:.0%}", UI_FONT_CANVAS, on)

        # ---- LB / View / Xbox / Menu / RB (padrão 44x32, simétricos) ----
        rbutton(60, 58, label="LB", active=s["lb"])
        rbutton(416, 58, label="RB", active=s["rb"])
        # Xbox: retangular + X centralizado
        cr.new_path()
        cr.set_line_width(BOLD if s["xbox"] else THIN)
        rrect(238, 58, BTN_W, BTN_H, BTN_R)
        stroke(s["xbox"])
        for x1, y1, x2, y2 in ((249, 66, 271, 82), (271, 66, 249, 82)):
            cr.new_path()
            cr.set_line_width(BOLD if s["xbox"] else THIN)
            cr.move_to(x1, y1)
            cr.line_to(x2, y2)
            stroke(s["xbox"])
        # View: retangular + dois quadradinhos
        cr.new_path()
        cr.set_line_width(BOLD if s["back"] else THIN)
        rrect(172, 62, BTN_W, BTN_H, BTN_R)
        stroke(s["back"])
        for qx, qy in ((187, 71), (191, 75)):
            cr.set_line_width(1.2)
            rrect(qx, qy, 7, 7, 2)
            stroke(s["back"])
        # Menu: retangular + hambúrguer
        cr.new_path()
        cr.set_line_width(BOLD if s["start"] else THIN)
        rrect(304, 62, BTN_W, BTN_H, BTN_R)
        stroke(s["start"])
        for yy in (71, 78, 85):
            cr.new_path()
            cr.set_line_width(1.4)
            cr.move_to(314, yy)
            cr.line_to(336, yy)
            stroke(s["start"])

        # ---- analógicos: poço + botão retangular padrão ----
        for key, wx, wy, ax, ay in (("l3", 40, 118, "lx", "ly"),
                                     ("r3", 200, 225, "rx", "ry")):
            on = bool(s[key])
            cr.new_path()
            cr.set_line_width(BOLD if on else THIN)
            cr.rectangle(wx, wy, 115, 115)
            stroke(on)
            cx, cy = wx + 57.5, wy + 57.5
            cr.new_path()  # mira central
            cr.set_line_width(1.0)
            cr.move_to(cx - 12, cy)
            cr.line_to(cx + 12, cy)
            cr.move_to(cx, cy - 12)
            cr.line_to(cx, cy + 12)
            stroke(on)
            kx = cx + s[ax] * 24
            ky = cy + s[ay] * 24
            cr.new_path()
            cr.set_line_width(2.2 if on else THIN)
            rrect(kx - 20, ky - 16, 40, 32, 8)
            stroke(on)

        # ---- D-Pad: cruz de retangulares padrão ----
        dx, dy, g = 74, 282, 6
        for ox, oy, hv in ((0, -(BTN_H + g), (0, -1)),
                           (0, BTN_H + g, (0, 1)),
                           (-(BTN_W + g), 0, (-1, 0)),
                           (BTN_W + g, 0, (1, 0)),
                           (0, 0, None)):
            hx, hy = s.get("hat", (0, 0))
            on = (hx, hy) == hv if hv else False
            cr.new_path()
            cr.set_line_width(BOLD if on else THIN)
            rrect(dx + ox, dy + oy, BTN_W, BTN_H, BTN_R)
            stroke(on)
        cr.new_path()  # miolo
        cr.set_source_rgb(FR, FG, FB)
        cr.rectangle(dx + BTN_W / 2 - 2, dy + BTN_H / 2 - 2, 4, 4)
        cr.fill()

        # ---- ABXY: losango de retangulares padrão ----
        rbutton(405, 124, label="Y", active=s["y"])
        rbutton(363, 166, label="X", active=s["x"])
        rbutton(447, 166, label="B", active=s["b"])
        rbutton(405, 208, label="A", active=s["a"])

        # ---- Share (pílula + seta; acende se o driver expuser) ----
        share_on = bool(s.get("share"))
        cr.new_path()
        cr.set_line_width(BOLD if share_on else THIN)
        cx, cy, hw, hh = 387, 297, 33, 12
        cr.move_to(cx - hw + hh, cy - hh)
        cr.line_to(cx + hw - hh, cy - hh)
        cr.arc(cx + hw - hh, cy, hh, -math.pi / 2, math.pi / 2)
        cr.line_to(cx - hw + hh, cy + hh)
        cr.arc(cx - hw + hh, cy, hh, math.pi / 2, math.pi * 1.5)
        cr.close_path()
        stroke(share_on)
        cr.new_path()
        cr.set_line_width(1.4)
        cr.move_to(cx, cy + 5)
        cr.line_to(cx, cy - 5)
        cr.move_to(cx - 4, cy - 1)
        cr.line_to(cx, cy - 6)
        cr.line_to(cx + 4, cy - 1)
        stroke(share_on)

        cr.restore()
