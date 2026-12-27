"""Desenho frontal do controle (Xbox One ou Series), com o estado ao vivo.

Só cairo, sem GTK: recebe as cores e o estado de ``backend.inputs``.
As duas famílias diferem no D-pad (cruz no One, disco no Series) e no
botão Share, que só o Series tem.
"""
from __future__ import annotations
import math

import cairo

WIDTH, HEIGHT = 520, 360
FACE_COLORS = {
    "a": (0.32, 0.85, 0.40),
    "b": (1.00, 0.42, 0.38),
    "x": (0.38, 0.68, 1.00),
    "y": (1.00, 0.80, 0.24),
}
LEFT_STICK = (158, 138)
RIGHT_STICK = (314, 208)
DPAD = (206, 208)
FACE = (366, 138)
TAU = 2 * math.pi


def _body(cr):
    """Contorno: ombros, punhos e o vão entre eles."""
    cr.new_path()
    cr.move_to(182, 76)
    cr.curve_to(222, 66, 298, 66, 338, 76)
    cr.curve_to(372, 68, 410, 78, 428, 100)
    cr.curve_to(458, 136, 490, 248, 482, 302)
    cr.curve_to(475, 348, 430, 352, 404, 318)
    cr.curve_to(378, 284, 358, 262, 326, 258)
    cr.curve_to(296, 254, 224, 254, 194, 258)
    cr.curve_to(162, 262, 142, 284, 116, 318)
    cr.curve_to(90, 352, 45, 348, 38, 302)
    cr.curve_to(30, 248, 62, 136, 92, 100)
    cr.curve_to(110, 78, 148, 68, 182, 76)
    cr.close_path()


def _round_rect(cr, x, y, w, h, r):
    r = min(r, w / 2.0, h / 2.0)
    cr.new_path()
    cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    cr.arc(x + r, y + r, r, math.pi, math.pi * 1.5)
    cr.close_path()


def _circle(cr, x, y, r):
    cr.new_path()
    cr.arc(x, y, r, 0, TAU)
    cr.close_path()


def draw(cr, width: int, height: int, state: dict, family: str,
         fg: tuple, accent: tuple, labels: bool = True):
    """``labels=False`` tira os textos e aproveita melhor o espaço."""
    left, top, art_w, art_h = (
        (0, 0, WIDTH, HEIGHT) if labels else (26, 20, 468, 332))
    scale = min(width / art_w, height / art_h)
    cr.save()
    cr.translate((width - art_w * scale) / 2.0, (height - art_h * scale) / 2.0)
    cr.scale(scale, scale)
    cr.translate(-left, -top)
    cr.set_line_cap(1)
    cr.set_line_join(1)

    def paint(on: bool = False, color: tuple | None = None,
              idle: float = 0.10):
        """Preenche e contorna o caminho atual."""
        if on:
            # halo: o que está aceso ilumina em volta
            for spread, alpha in ((14, 0.10), (8, 0.16), (4, 0.24)):
                cr.set_source_rgba(*(color or accent), alpha)
                cr.set_line_width(spread)
                cr.stroke_preserve()
            cr.set_source_rgba(*(color or accent), 0.90)
        else:
            cr.set_source_rgba(*fg, idle)
        cr.fill_preserve()
        cr.set_source_rgba(*(color or accent if on else fg),
                           1.0 if on else 0.55)
        cr.set_line_width(1.6)
        cr.stroke()

    def label(x, y, text, size=12, color=None, alpha=0.95):
        if not labels:
            return
        cr.new_path()
        cr.set_font_size(size)
        ext = cr.text_extents(text)
        cr.move_to(x - ext.width / 2 - ext.x_bearing,
                   y - ext.height / 2 - ext.y_bearing)
        cr.set_source_rgba(*(color or fg), alpha)
        cr.show_text(text)

    def text_on(on: bool) -> dict:
        return {"color": (1.0, 1.0, 1.0), "alpha": 1.0} if on else {}

    # ---- gatilhos: enchem conforme o curso ----
    for key, x in (("lt", 108), ("rt", 334)):
        value = max(0.0, min(1.0, float(state.get(key) or 0.0)))
        _round_rect(cr, x, 26, 78, 24, 10)
        paint(idle=0.05)
        if value > 0.01:
            cr.save()
            _round_rect(cr, x, 26, 78, 24, 10)
            cr.clip()
            left = x if key == "lt" else x + 78 * (1 - value)
            cr.rectangle(left, 26, 78 * value, 24)
            cr.set_source_rgba(*accent, 0.90)
            cr.fill()
            cr.restore()
        label(x + 39, 14, f"{key.upper()} {value:.0%}", 11)

    # ---- bumpers ----
    for key, x in (("lb", 106), ("rb", 332)):
        on = bool(state.get(key))
        _round_rect(cr, x, 54, 82, 18, 9)
        paint(on)
        label(x + 41, 63, key.upper(), 11, **text_on(on))

    # ---- corpo ----
    _body(cr)
    shell = cairo.LinearGradient(0, 70, 0, 345)
    shell.add_color_stop_rgba(0, *fg, 0.26)
    shell.add_color_stop_rgba(0.55, *fg, 0.11)
    shell.add_color_stop_rgba(1, *fg, 0.05)
    cr.set_source(shell)
    cr.fill_preserve()
    cr.set_source_rgba(*fg, 0.70)
    cr.set_line_width(2.0)
    cr.stroke()

    # ---- analógicos: o centro acompanha o eixo; L3/R3 acendem ----
    for (cx, cy), ax, ay, press in ((LEFT_STICK, "lx", "ly", "l3"),
                                    (RIGHT_STICK, "rx", "ry", "r3")):
        on = bool(state.get(press))
        _circle(cr, cx, cy, 34)
        paint(idle=0.10)
        kx = cx + float(state.get(ax) or 0.0) * 13
        ky = cy + float(state.get(ay) or 0.0) * 13
        _circle(cr, kx, ky, 22)
        paint(on, idle=0.22)
        _circle(cr, kx, ky, 12)
        cr.set_source_rgba(*fg, 0.35)
        cr.set_line_width(1.2)
        cr.stroke()

    # ---- D-pad ----
    dx, dy = DPAD
    hx, hy = state.get("hat", (0, 0))
    arms = {(0, -1): (dx - 10, dy - 31, 20, 23),
            (0, 1): (dx - 10, dy + 8, 20, 23),
            (-1, 0): (dx - 31, dy - 10, 23, 20),
            (1, 0): (dx + 8, dy - 10, 23, 20)}
    if family == "series":
        _circle(cr, dx, dy, 34)  # disco facetado
        paint(idle=0.10)
    cr.new_path()
    for x, y in ((-10, -31), (10, -31), (10, -10), (31, -10), (31, 10),
                 (10, 10), (10, 31), (-10, 31), (-10, 10), (-31, 10),
                 (-31, -10), (-10, -10)):
        cr.line_to(dx + x, dy + y)
    cr.close_path()
    paint(idle=0.20)
    for (ax, ay), rect in arms.items():
        if (ax and hx == ax) or (ay and hy == ay):
            _round_rect(cr, *rect, 4)
            paint(True)

    # ---- A B X Y ----
    fx, fy = FACE
    for key, ox, oy in (("y", 0, -31), ("x", -31, 0),
                        ("b", 31, 0), ("a", 0, 31)):
        on = bool(state.get(key))
        _circle(cr, fx + ox, fy + oy, 15.5)
        paint(on, FACE_COLORS[key])
        if not labels and state.get("xbox"):  # sem letra, a cor identifica
            _circle(cr, fx + ox, fy + oy, 9)
            cr.set_source_rgba(*FACE_COLORS[key], 0.90)
            cr.fill()
        label(fx + ox, fy + oy, key.upper(), 15,
              color=(0.02, 0.08, 0.04) if on else FACE_COLORS[key], alpha=1.0)

    # ---- Xbox, View e Menu ----
    on = bool(state.get("xbox"))
    _circle(cr, 260, 100, 19)
    paint(on, idle=0.20)
    label(260, 100, "Xbox", 11, **text_on(on))
    if not labels:  # sem texto, o botão central ganha o "X"
        cr.set_line_width(3.0)
        cr.set_source_rgba(*((1.0, 1.0, 1.0) if on else fg), 0.95)
        for side in (-1, 1):
            cr.move_to(260 - 8 * side, 92)
            cr.line_to(260 + 8 * side, 108)
        cr.stroke()

    on = bool(state.get("back"))
    _circle(cr, 228, 142, 11)
    paint(on)
    cr.set_line_width(1.3)
    cr.set_source_rgba(1, 1, 1, 1) if on else cr.set_source_rgba(*fg, 0.9)
    for x, y in ((223, 137), (227, 141)):
        cr.rectangle(x, y, 6, 6)
        cr.stroke()

    on = bool(state.get("start"))
    _circle(cr, 292, 142, 11)
    paint(on)
    cr.set_line_width(1.5)
    cr.set_source_rgba(1, 1, 1, 1) if on else cr.set_source_rgba(*fg, 0.9)
    for y in (138, 142, 146):
        cr.move_to(287, y)
        cr.line_to(297, y)
    cr.stroke()

    # ---- Share: só o Series ----
    if family == "series":
        on = bool(state.get("share"))
        _round_rect(cr, 248, 158, 24, 14, 6)
        paint(on)
        cr.set_line_width(1.3)
        cr.set_source_rgba(1, 1, 1, 1) if on else cr.set_source_rgba(*fg, 0.9)
        cr.move_to(260, 169)
        cr.line_to(260, 161)
        cr.move_to(256.5, 164.5)
        cr.line_to(260, 161)
        cr.line_to(263.5, 164.5)
        cr.stroke()

    cr.restore()
