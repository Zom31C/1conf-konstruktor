"""Стандартные картинки формы. Ресурсы остаются в библиотеке самой 1С."""

from bsl_trans_form.xmlio import element
from mxlbuilder.v8serial import Atom

from .picture_ids import PICTURES

BY_ID = {code: name for name, (_, code) in PICTURES.items()}
BY_NAME = {
    key.casefold(): "StdPicture." + name
    for name, (ru, _) in PICTURES.items()
    for key in ("StdPicture." + name, "PictureLib." + name, "БиблиотекаКартинок." + ru)
}
EMPTY = [4, 0, [0], "", -1, -1, 1, 0, ""]


def encode(node):
    if node is None:
        return EMPTY
    ref = node.findtext("xr:Ref", "")
    name = BY_NAME.get(ref.casefold())
    if not name:
        raise ValueError(
            f"{node.tag}: {ref!r} отсутствует в StdPicture 8.3.26. Для общей картинки используйте ibcmd с --cf"
        )
    transparent = node.findtext("xr:LoadTransparent", "true")
    if (
        transparent not in ("true", "false")
        or node.attrib
        or len(node.findall("xr:Ref")) != 1
        or len(node.findall("xr:LoadTransparent")) > 1
        or any(
            len(child) or child.attrib or child.tag not in ("xr:Ref", "xr:LoadTransparent")
            for child in node
        )
    ):
        raise ValueError(f"{node.tag}: неподдерживаемые параметры {ref}")
    code = PICTURES[name.split(".")[1]][1]
    ident = [code] if isinstance(code, int) else [0, Atom(code)]
    return [4, 1, ident, "", -1, -1, int(transparent == "true"), 0, ""]


def reference(value):
    if value == EMPTY:
        return None
    if len(value) != 9 or value[:2] != [4, 1] or value[6] not in (0, 1):
        raise ValueError("Неизвестный формат картинки формы")
    ident = value[2]
    code = ident[0] if len(ident) == 1 else str(ident[1])
    if code not in BY_ID:
        raise ValueError(f"Картинка {code} требует выгрузки через ibcmd")
    return "StdPicture." + BY_ID[code]


def restore(parent, value, key="Picture"):
    ref = reference(value)
    if ref:
        item = element(key)
        item.extend(
            [element("xr:Ref", ref), element("xr:LoadTransparent", "true" if value[6] else "false")]
        )
        if encode(item) != value:
            raise ValueError(f"Неизвестные параметры картинки {ref}")
        parent.append(item)


def describe(info, key, value):
    if value:
        info.setdefault("pictures", {})[key] = BY_NAME.get(value.casefold(), value)
