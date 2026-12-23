"""Восстановление Form.xml из записи управляемой формы V8 без платформы."""

from base64 import b64decode
from xml.etree import ElementTree as ET

from bsl_trans_form.schema import IMPLICIT, ordering, services
from bsl_trans_form.xmlio import NAMESPACES, element, ensure, serialize
from bsl_trans_form.xmlio import parse as parse_xml
from mxlbuilder.v8serial import parse

from . import choices, pictures
from .form_binary import (
    COLOR_NAMES,
    COLORS,
    COMMAND_BAR_LOCATION,
    ENUM_PROPERTIES,
    FIELD_EVENTS,
    FIELD_TAGS,
    FOLDERS,
    GROUPING,
    ITEM_TYPES,
    LOCATION,
    LOCATION_IN_BAR,
    PROPERTIES,
    TABLE_FLAGS,
    TYPES,
    UPDATE_ON_CHANGE,
    write_form,
)
from .records import EVENTS, FIELDS, GROUPS, record
from .versions import NATIVE_XML_VERSION

ITEMS = {uid: kind for kind, uid in ITEM_TYPES.items()}
GROUP_TAGS = {num: tag for tag, (num, _) in GROUPS.items()}
HANDLERS = {key: {uid: event for event, uid in pairs.items()} for key, pairs in EVENTS.items()}
NUMERIC = {
    "Width",
    "Height",
    "MaxWidth",
    "MaxHeight",
    "TitleHeight",
    "HeightInTableRows",
    "AutoRefreshPeriod",
    "ChoiceListHeight",
    "DropListWidth",
    "HeaderHeight",
    "ColumnsCount",
}
PRIMITIVE = {
    "B": "xs:boolean",
    "T": "v8:Type",
    "S": "xs:string",
    "N": "xs:decimal",
    "D": "xs:dateTime",
}


def prop(node, key, value, default=None):
    if value == default:
        return
    if isinstance(value, int) and key not in NUMERIC:
        value = ("false", "true", "auto")[value]
    node.append(element(key, str(value)))


def numbers(node, data, defaults, fields):
    for key, index in fields.items():
        prop(node, key, data[index], defaults[index])


def properties(node, data, defaults, kind):
    numbers(node, data, defaults, PROPERTIES.get(kind, {}))
    for key, (idx, options) in ENUM_PROPERTIES.get(kind, {}).items():
        enum(node, key, data[idx], options, defaults[idx])
    for key, idx in COLORS.get(kind, {}).items():
        if data[idx] != defaults[idx]:
            color = data[idx]
            if color[0] == 3 and (color[1], color[2][0]) in COLOR_NAMES:
                prop(node, key, COLOR_NAMES[color[1], color[2][0]])
                continue
            if color[:2] != [3, 0] or not 0 <= color[2][0] <= 0xFFFFFF:
                raise ValueError(f"Неизвестный формат цвета {key}")
            prop(node, key, "#" + color[2][0].to_bytes(3, "little").hex().upper())


def enum(node, key, value, choices, default=0):
    if value != default or key in IMPLICIT.get(node.tag, {}):
        names = choices.split() if isinstance(choices, str) else choices
        if not 0 <= value < len(names) or names[value] is None:
            raise ValueError(f"Неизвестный вариант {key}={value}")
        prop(node, key, names[value])


def localized(node, data, key="Title"):
    for lang, text in data[2:]:
        item = ET.SubElement(ensure(node, key), "v8:item")
        item.extend([element("v8:lang", lang), element("v8:content", text)])


def handlers(node, rec, kind):
    for i in range(1, 2 * rec[0] + 1, 2):
        uid = str(rec[i])
        if uid not in HANDLERS[kind]:
            raise ValueError(f"Неизвестное событие {kind} {uid}")
        ensure(node, "Events").append(element("Event", rec[i + 1], name=HANDLERS[kind][uid]))


def data_type(node, pattern, types):
    target = ET.SubElement(node, "Type")
    qualifiers = {}
    for item in pattern[1:]:
        kind = item[0]
        if kind == "#":
            uid = str(item[1])
            if uid not in types:
                raise ValueError(f"Неизвестный тип реквизита {uid}")
            typename = types[uid]
        else:
            typename = PRIMITIVE[kind]
        target.append(element("v8:Type", typename))
        if kind == "N":
            digits, frac, sign = item[1:] or (0, 0, 0)
            qualifiers["Number"] = {
                "Digits": digits,
                "FractionDigits": frac,
                "AllowedSign": "Nonnegative" if sign else "Any",
            }
        elif kind == "S":
            size, variable = item[1:] or (0, 1)
            qualifiers["String"] = {
                "Length": size,
                "AllowedLength": "Variable" if variable else "Fixed",
            }
        elif kind == "D":
            qualifiers["Date"] = {
                "DateFractions": {"D": "Date", "T": "Time"}[item[1]]
                if len(item) > 1
                else "DateTime"
            }
    for kind in ("Number", "String", "Date"):
        if kind in qualifiers:
            q = ET.SubElement(target, "v8:" + kind + "Qualifiers")
            for key, value in qualifiers[kind].items():
                q.append(element("v8:" + key, str(value)))


def split_children(data, start):
    """Идущие после коллекции индексы считаются для пустой коллекции."""
    count = data[start]
    end = start + 1 + 2 * count
    if count < 0 or end > len(data):
        raise ValueError("Повреждён список элементов формы")
    children = [(ITEMS[str(data[i])], data[i + 1]) for i in range(start + 1, end, 2)]
    return data[:start] + [0] + data[end:], children


class FormReader:
    def __init__(self, object_type, type_id):
        self.types = {uid: tag for tag, uid in TYPES.items()}
        self.types[str(type_id)] = object_type
        self.paths = {}
        self.commands = {}

    def attribute(self, parent, data, owner=None):
        idx = data[1] if owner is not None else data[1][0]
        name = data[3]
        if owner is None:
            self.paths[idx,] = name
        else:
            self.paths[owner, idx] = self.paths[owner,] + "." + name
        node = ET.SubElement(
            parent, "Column" if owner is not None else "Attribute", name=name, id=str(idx)
        )
        localized(node, data[4])
        data_type(node, data[5], self.types)
        if owner is None:
            prop(node, "MainAttribute", data[10], 0)
            prop(node, "SavedData", data[11], 0)
            for column in data[14 : 14 + data[13]]:
                self.attribute(ensure(node, "Columns"), column, idx)

    def form(self, data):
        if data[0] != 4 or data[1][0] != 50 or data[3][0] != 4:
            raise ValueError("Неподдерживаемая версия управляемой формы")
        node = element("Form", **NAMESPACES, version=NATIVE_XML_VERSION)
        for a in data[3][2 : 2 + data[3][1]]:
            self.attribute(ensure(node, "Attributes"), a)
        for c in data[5][2:]:
            self.commands[c[1][0]] = c[2]
            cmd = ET.SubElement(ensure(node, "Commands"), "Command", name=c[2], id=str(c[1][0]))
            localized(cmd, c[3])
            localized(cmd, c[4], "ToolTip")
            pictures.restore(cmd, c[7])
            prop(cmd, "Action", c[8])
            prop(cmd, "ModifiesSavedData", c[10], 0)
            enum(cmd, "CurrentRowUse", c[18], "Use DontUse Auto", 2)
        for p in data[4][2:]:
            param = ET.SubElement(ensure(node, "Parameters"), "Parameter", name=p[1])
            data_type(param, p[2], self.types)
            prop(param, "KeyParameter", p[3], 0)
        r, children = split_children(data[1], 23)
        properties(node, r, record("Form"), "Form")
        enum(node, "WindowOpeningMode", r[2], "Independent LockOwnerWindow LockWholeInterface")
        localized(node, r[10])
        enum(node, "Group", r[45], GROUPING)
        handlers(node, r[19], "Form")
        node.append(self.item("Group", r[22]))
        self.add_children(node, children)
        for item in node.iter():
            if item.tag in ("Form", "Attribute", "Command", "Column", "Parameter") or item.get(
                "id"
            ):
                item[:] = sorted(item, key=lambda child: ordering(item.tag)(child.tag))
        return serialize(node)

    def add_children(self, node, children):
        for kind, child in children:
            ensure(node, "ChildItems").append(self.item(kind, child))

    def item(self, kind, r):
        tag = kind
        children = []
        if kind == "Group":
            tag = GROUP_TAGS[r[5]]
            r, children = split_children(r, 21)
        elif kind == "Field":
            tag = FIELD_TAGS[r[5]]
        elif kind == "Table":
            offset = 55 + 2 * r[54]
            props = dict(zip(r[55:offset:2], r[56:offset:2], strict=True))
            r, children = split_children(r, offset + 6)
            # Убираем переменное число пар свойств перед событиями.
            r = r[:54] + [0, 0, 0] + r[offset:]
        idx = r[1][0]
        name = r[5 if kind in ("Button", "Table") else 6]
        node = element(tag, name=name, id=str(idx))
        bar = tag in ("AutoCommandBar", "ContextMenu")
        properties(node, r, record("Bar" if bar else kind), kind)
        if kind in ("Field", "Table"):
            localized(node, r[9])
            localized(node, r[10], "ToolTip")
            if r[11][0]:
                prop(node, "DataPath", self.paths[tuple(step[0] for step in r[11][1:])])
        if kind == "Group":
            localized(node, r[7])
            localized(node, r[8], "ToolTip")
            opts = r[20]
            if tag == "UsualGroup":
                prop(node, "EnableContentChange", r[9], 0)
                properties(node, opts, parse(GROUPS[tag][1])[0], tag)
                localized(node, opts[14], "CollapsedRepresentationTitle")
                enum(node, "Group", opts[27], GROUPING, 2)
                enum(
                    node,
                    "Representation",
                    opts[3],
                    "None StrongSeparation WeakSeparation NormalSeparation",
                    2,
                )
                enum(node, "Behavior", opts[28], "Usual Collapsible")
                prop(node, "ShowTitle", opts[4], 1)
            elif tag == "Pages":
                enum(
                    node,
                    "PagesRepresentation",
                    opts[5],
                    "None TabsOnTop TabsOnBottom TabsOnLeftHorizontal TabsOnRightHorizontal Swipe Auto",
                    1,
                )
                handlers(node, opts[2], "Pages")
            elif tag == "AutoCommandBar":
                prop(node, "Autofill", opts[2], 1)
        elif kind == "Field":
            self.field(node, r)
        elif kind == "Button":
            enum(
                node, "Type", r[46], "CommandBarButton UsualButton Hyperlink CommandBarHyperlink", 1
            )
            localized(node, r[6])
            enum(node, "Representation", r[10], "Text Picture PictureAndText Auto", 3)
            pictures.restore(node, r[25])
            prop(node, "CommandName", "Form.Command." + self.commands[r[8][0]])
            enum(node, "LocationInCommandBar", r[49], LOCATION_IN_BAR)
        elif kind == "LabelDecoration":
            localized(node, r[7])
            localized(node, r[8], "ToolTip")
            prop(node, "Hyperlink", r[18][1], 0)
            properties(node, r[18], record("LabelDecoration")[18], "Label")
            handlers(node, r[18][5], "LabelDecoration")
        elif kind == "Table":
            enum(node, "TitleLocation", r[6], LOCATION)
            enum(node, "CommandBarLocation", r[8], COMMAND_BAR_LOCATION, 1)
            for key, (index, default) in TABLE_FLAGS.items():
                if index in props:
                    prop(node, key, props[index][1], default)
            if 8 in props:
                enum(node, "ChoiceFoldersAndItems", props[8][2], FOLDERS, -1)
            if 14 in props:
                enum(node, "UpdateOnDataChange", props[14][2], UPDATE_ON_CHANGE, -1)
            if 5 in props:
                prop(node, "AutoRefresh", props[5][1])
            if 6 in props:
                prop(node, "AutoRefreshPeriod", props[6][1])
            if r[11][0]:
                node.append(element("RowFilter", **{"xsi:nil": "true"}))
            handlers(node, r[57], "Table")
        if not bar:
            self.services(node, r, kind)
        self.add_children(node, children)
        return node

    def services(self, node, r, kind):
        entries = {
            "Field": (42, 52),
            "Group": (25,),
            "Button": (32,),
            "LabelDecoration": (20, 26),
            "Table": (60, 62, 75, 80, 82, 84),
        }

        def identify(item, data):
            item.set("id", str(data[1][0]))
            item.set("name", data[6])

        for child, pos in zip(services(node.tag, node.get("name")), entries[kind], strict=True):
            data = r[pos]
            if child.tag in ("AutoCommandBar", "ContextMenu"):
                child = self.item("Group", data)
            else:
                identify(child, data)
                if child.tag != "ExtendedTooltip":
                    identify(child.find("ContextMenu"), data[15])
                    identify(child.find("ExtendedTooltip"), data[17])
            node.append(child)

    def field(self, node, r):
        pictures.restore(node, r[29], "HeaderPicture")
        if r[12][0]:
            prop(node, "FooterDataPath", self.paths[tuple(step[0] for step in r[12][1:])])
        localized(node, r[18], "WarningOnEdit")
        localized(node, r[19], "FooterText")
        enum(node, "TitleLocation", r[7], LOCATION, 1)
        enum(node, "EditMode", r[26], "Directly Enter EnterOnInput", 1)
        opts = r[39]
        defaults = parse(FIELDS[node.tag][1])[0]
        handlers(node, r[40], "Field")
        properties(node, opts, defaults, node.tag)
        if node.tag in choices.TAGS and opts[1][1]:
            node.append(choices.to_xml(opts[1]))
        if node.tag in FIELD_EVENTS:
            handlers(node, opts[FIELD_EVENTS[node.tag]], node.tag)
        if node.tag == "PictureField":
            localized(node, opts[9], "NonselectedPictureText")
        if node.tag == "InputField":
            prop(node, "Mask", opts[18], "")
            for i, key in ((29, "Format"), (30, "EditFormat"), (44, "InputHint")):
                localized(node, opts[i], key)


def form_xml(data, object_type, type_id):
    """Сверяем восстановленную форму с оригиналом до передачи агенту."""
    xml = FormReader(object_type, type_id).form(data)
    rebuilt = parse(write_form(xml, data[2], object_type, str(type_id)).decode("utf-8-sig"))[0]
    # Платформа хранит своё представление пустых настроек компоновки формы.
    if rebuilt[3][-1] != data[3][-1]:
        (settings,) = data[3][-1]
        content = str(settings).removeprefix("#base64:")
        root = parse_xml(b64decode("".join(content.split()), validate=True))
        if root.tag != "Settings" or len(root) or root.text:
            raise ValueError("У формы есть дополнительные настройки компоновки")
        rebuilt[3][-1] = data[3][-1]
    if rebuilt != data:
        raise ValueError("Форма содержит свойства вне автономного формата 8.3.26")
    return xml
