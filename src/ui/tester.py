"""Testador de botões ao vivo."""
from __future__ import annotations
import os
from collections import deque

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Gtk, Adw, GLib, Gdk  # noqa: E402

from backend import inputs, models, prefs
from backend.i18n import _
from backend.rumble import is_virtual_pad
from ui import controller_art
from ui.widgets import a11y_label, content_clamp, window_header


class TesterWindow(Adw.Window):
    """Testador de botões: desenho do controle Xbox com destaque ao vivo via evdev."""

    def __init__(self, parent: Gtk.Window, initial_path: str | None = None):
        super().__init__(transient_for=parent, title=_("Testar controle"))
        self.set_default_size(680, 680)
        self.set_size_request(360, 360)
        self._dev = None
        self._limits: dict[int, tuple[int, int]] = {}
        self._state = inputs.new_state()
        self._watch_id: int | None = None
        self._devices: list[dict] = []
        self._raw: deque[str] = deque(maxlen=6)
        self._family = "one"
        self._prefs = prefs.get_prefs()

        header = window_header(_("Testar controle"),
                               _("aperte os botões do controle"))
        self.window_title = header.get_title_widget()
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
        self.dropdown.set_halign(Gtk.Align.CENTER)

        self.area = Gtk.DrawingArea()
        self.area.set_content_width(300)
        self.area.set_content_height(340)
        self.area.set_hexpand(True)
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

        settings_group = Adw.PreferencesGroup(title=_("Ajuste"))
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
        content.append(self.dropdown)
        panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        panel.add_css_class("panel")
        panel.append(self.area)
        panel.append(self.status_label)
        panel.append(self.axis_label)
        self.raw_label = Gtk.Label(label=_("os últimos eventos aparecem aqui"))
        self.raw_label.add_css_class("dim")
        self.raw_label.set_wrap(True)
        self.raw_label.set_selectable(True)
        panel.append(self.raw_label)
        content.append(panel)
        content.append(settings_group)
        # mapeamento evdev → botão (referência estática)
        try:
            from evdev import ecodes as _ec
            _rev: dict[int, str] = {}
            for _attr in dir(_ec):
                if _attr.startswith(("BTN_", "ABS_HAT")):
                    _rev.setdefault(getattr(_ec, _attr), _attr)
            map_exp = Adw.ExpanderRow(title=_("Mapeamento"),
                                      subtitle=_("código do sistema → botão do desenho"))
            for _code, _name in sorted(inputs.key_map().items(),
                                       key=lambda kv: kv[1]):
                _row = Adw.ActionRow(title=_name.upper(),
                                     subtitle=str(_rev.get(_code, _code)))
                _row.set_activatable(False)
                map_exp.add_row(_row)
            map_group = Adw.PreferencesGroup(title=_("Referência técnica"))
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
                                 self._device_names())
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
            self.dropdown.set_visible(len(self._devices) > 1)
        finally:
            self._loading_devices = False
        # abertura única e explícita (set_selected acima foi ignorado de propósito)
        if self._devices:
            self._open(self._devices[idx]["path"])
        else:
            self._stop()
            self.status_label.set_text(_("Nenhum controle encontrado (o python3-evdev está instalado?)"))

    def _device_names(self) -> list[str]:
        """Só o nome; o caminho desempata quando há dois iguais."""
        names = [d["name"] for d in self._devices]
        return [f"{n}  ({d['path']})" if names.count(n) > 1 else n
                for n, d in zip(names, self._devices)]

    def _set_model(self, device: dict):
        name, self._family = models.identify(
            device.get("vendor"), device.get("product"), device.get("keys"))
        self.window_title.set_subtitle(name)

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
            device = next((d for d in self._devices if d["path"] == path), {})
            limits = device.get("limits", {})
            self._set_model(device)
            self.dropdown.set_tooltip_text(path)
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
                _("Sem permissão para ler o controle (veja Ajustes → Permissões)").format(path=path))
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
                    _("Direcional: x={x:+d} y={y:+d}").format(x=hx, y=hy))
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

    def _draw(self, _area, cr, w: int, h: int, _data):
        # cores do tema (funciona no claro e no escuro) e de destaque
        try:
            color = _area.get_style_context().get_color()
            fg = (color.red, color.green, color.blue)
        except Exception:  # noqa: BLE001
            fg = (0.55, 0.55, 0.57)
        accent = (0.19, 0.82, 0.35)
        try:  # libadwaita 1.6+
            rgba = Adw.StyleManager.get_default().get_accent_color_rgba()
            accent = (rgba.red, rgba.green, rgba.blue)
        except AttributeError:
            pass
        controller_art.draw(cr, w, h, self._state,
                            getattr(self, "_family", "one"), fg, accent)
