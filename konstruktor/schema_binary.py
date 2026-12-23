"""Макет СКД в контейнере 8.3.26. Настройки вариантов хранятся отдельно."""

import struct

from lxml import etree as ET
from skd_builder import Schema

from .metadata import encoded

SCHEMA = "http://v8.1c.ru/8.1/data-composition-system/schema"
SETTINGS = "http://v8.1c.ru/8.1/data-composition-system/settings"
WRAPPER = {
    None: "",
    "xs": "http://www.w3.org/2001/XMLSchema",
    "xsi": "http://www.w3.org/2001/XMLSchema-instance",
}


def xml(data):
    return ET.fromstring(data, ET.XMLParser(resolve_entities=False, no_network=True))


def serialize(node):
    return encoded(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        + ET.tostring(node, encoding="unicode", with_tail=False)
    )


def wrap(schema):
    root = ET.Element("SchemaFile", nsmap=WRAPPER)
    schema.tag = ET.QName(SCHEMA, "dataCompositionSchema")
    root.append(schema)
    return serialize(root)


def write_schema(data):
    root = xml(data)
    blocks = []
    for variant in root.findall(f"{{{SCHEMA}}}settingsVariant"):
        source = variant.find(f"{{{SETTINGS}}}settings")
        # Сохраняем также префиксы, встречающиеся только в значениях xsi:type.
        namespaces = dict(source.nsmap if source is not None else root.nsmap)
        namespaces[None] = SETTINGS
        settings = ET.Element(ET.QName(SETTINGS, "Settings"), nsmap=namespaces)
        if source is not None:
            settings.attrib.update(source.attrib)
            settings.extend(list(source))
            variant.remove(source)
        blocks.append(serialize(settings))
    blocks.insert(0, wrap(root))
    header = struct.pack("<II", 0, len(blocks) - 1) + b"".join(
        struct.pack("<Q", len(x)) for x in blocks
    )
    return (
        header
        + b"".join(blocks)
        + wrap(ET.Element(ET.QName(SCHEMA, "dataCompositionSchema"), nsmap={None: SCHEMA}))
    )


def read_schema(data):
    if len(data) < 16 or data[:4] != bytes(4):
        raise ValueError("Повреждён заголовок макета СКД")
    count = struct.unpack_from("<I", data, 4)[0]
    offset = 16 + 8 * count
    if offset >= len(data):
        raise ValueError("Повреждена таблица размеров макета СКД")
    parts = []
    for (size,) in struct.iter_unpack("<Q", data[8:offset]):
        if not size or offset + size >= len(data):
            raise ValueError("Некорректный размер части макета СКД")
        parts.append(xml(data[offset : offset + size]))
        offset += size
    if xml(data[offset:]).tag != "SchemaFile" or parts[0].tag != "SchemaFile":
        raise ValueError("Ожидается SchemaFile")
    root = parts[0].find(f"{{{SCHEMA}}}dataCompositionSchema")
    if root is None:
        raise ValueError("Не найдена схема компоновки")
    root.tag = ET.QName(SCHEMA, "DataCompositionSchema")
    for variant, settings in zip(
        root.findall(f"{{{SCHEMA}}}settingsVariant"), parts[1:], strict=True
    ):
        if settings.tag != f"{{{SETTINGS}}}Settings":
            raise ValueError("Некорректный вариант СКД")
        settings.tag = ET.QName(SETTINGS, "settings")
        variant.append(settings)
    return Schema(serialize(root))
