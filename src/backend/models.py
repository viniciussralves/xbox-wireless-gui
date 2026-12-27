"""Qual controle Xbox está conectado, pelos identificadores do evdev."""
from __future__ import annotations

MICROSOFT = 0x045E
# product id -> (nome, família do desenho)
PRODUCTS = {
    0x02D1: ("Xbox One", "one"),
    0x02DD: ("Xbox One", "one"),
    0x02E3: ("Xbox Elite", "one"),
    0x02E0: ("Xbox One S", "one"),
    0x02EA: ("Xbox One S", "one"),
    0x02FD: ("Xbox One S", "one"),
    0x0B20: ("Xbox One S", "one"),
    0x0B00: ("Xbox Elite 2", "one"),
    0x0B05: ("Xbox Elite 2", "one"),
    0x0B22: ("Xbox Elite 2", "one"),
    0x0B12: ("Xbox Series X|S", "series"),
    0x0B13: ("Xbox Series X|S", "series"),
}
FAMILY_NAMES = {"one": "Xbox One", "series": "Xbox Series X|S"}
KEY_RECORD = 167  # botão Share; só a família Series tem


def _number(value) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def identify(vendor, product, keys=()) -> tuple[str, str]:
    """Devolve ``(nome, família)``.

    Um produto desconhecido (controle de terceiros) é tratado como Series
    quando tem o botão Share, e como One caso contrário.
    """
    if _number(vendor) == MICROSOFT and _number(product) in PRODUCTS:
        return PRODUCTS[_number(product)]
    family = "series" if KEY_RECORD in (keys or ()) else "one"
    return FAMILY_NAMES[family], family
