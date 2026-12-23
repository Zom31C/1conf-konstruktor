"""Запись управляемых форм в скобочную сериализацию V8 версии 8.3.26."""

import base64

from bsl_trans_form.xmlio import read_form
from mxlbuilder.v8serial import Atom, dump, parse

from .records import EVENTS, FIELDS, GROUPS, record

ITEM_TYPES = {
    "Group": "cd5394d0-7dda-4b56-8927-93ccbe967a01",
    "Field": "77ffcc29-7f2d-4223-b22f-19666e7250ba",
    "Button": "a9f3b1ac-f51b-431e-b102-55a69acdecad",
    "Table": "143c00f7-a42d-4cd7-9189-88e4467dc768",
    "LabelDecoration": "3d3cb80c-508b-41fa-8a18-680cdf5f1712",
}
TYPES = {
    "v8:ValueTable": "acf6192e-81ca-46ef-93a6-5a6968b78663",
    "v8:ValueTree": "e603c0f2-92fb-4d47-8f38-a44a381cf235",
    "v8:ValueList": "4772b3b4-f4a3-49c0-a1a5-8cb5961511a3",
    "v8:UUID": "fc01b5df-97fe-449b-83d4-218a090e681e",
    "v8:TypeDescription": "f5c65050-3bbb-11d5-b988-0050bae0a95d",
    "v8:StandardPeriod": "2fdc88ec-7c9b-43cd-8ba5-873f043bdd88",
    "v8ui:Picture": "e6f51714-91cb-4dce-94fe-90ae3e3e1ad1",
    "v8:SpreadsheetDocument": "e603103e-a318-4edc-a014-b1c6cf94d49f",
    "v8:TextDocument": "ebf766b1-f32c-11d3-9851-008048da1252",
}
COMMAND = Atom("409b9a53-7f7e-4178-86c1-33176c7c7a7a")
RIGHTS = [0, [0, ["B", 1], 0]]
SETTINGS = '<Settings xmlns="http://v8.1c.ru/8.1/data-composition-system/settings"/>'
GROUPING = "Vertical Horizontal HorizontalIfPossible AlwaysHorizontal"
LOCATION = "None Auto Left Top Right Bottom"
ADDITIONS = ("SearchStringAddition", "ViewStatusAddition", "SearchControlAddition")


def check(node, allowed):
    if node is None:
        raise ValueError("В форме отсутствует обязательный служебный элемент")
    for child in node:
        if child.tag not in allowed.split():
            raise ValueError(f"{node.tag} {node.get('name', '')}: не поддерживается {child.tag}")


def text_at(n, k):
    for tag in k.split("/"):
        n = n.find(tag)
        if n is None:
            return None
    return n.text


def number(n, k, default=0):
    value = text_at(n, k)
    if value is None:
        return default
    if value in ("true", "false", "auto"):
        return {"true": 1, "false": 0, "auto": 2}[value]
    return int(value)


def set_numbers(n, rec, **indices):
    for prop, index in indices.items():
        rec[index] = number(n, prop, rec[index])


def choice(n, k, options, default=0):
    val = n.findtext(k)
    if val is None:
        return default
    try:
        return options.split().index(val)
    except ValueError as exc:
        raise ValueError(f"Не поддерживается {k}={val}") from exc


def localized(n, k="Title"):
    items = [
        [item.findtext("v8:lang"), item.findtext("v8:content") or ""]
        for caption in n.findall(k)
        for item in caption.findall("v8:item")
    ]
    return [1, len(items), *items]


def events(n, kind, skip=()):
    pairs = []
    for item in n.findall("Events/Event"):
        name = item.get("name")
        if name in skip:
            continue
        uid = EVENTS[kind].get(name)
        if not uid or not item.text:
            raise ValueError(f"Не поддерживается событие {n.tag}.{name}")
        pairs.append((uid, item.text))
    pairs.sort()
    result = [len(pairs)]
    for uid, handler in pairs:
        result.extend([Atom(uid), handler])
    result.extend([1, 0])
    for uid, _ in pairs:
        result.extend([Atom(uid), 0, 1])
    return result


def pattern(n, types):
    result = ["Pattern"]
    if n is None:
        return result
    check(n, "v8:Type v8:StringQualifiers v8:NumberQualifiers v8:DateQualifiers")
    for item in n.findall("v8:Type"):
        tag = item.text
        if tag == "xs:string":
            size = number(n, "v8:StringQualifiers/v8:Length")
            fixed = text_at(n, "v8:StringQualifiers/v8:AllowedLength") == "Fixed"
            result.append(["S", size, int(not fixed)] if size or fixed else ["S"])
        elif tag == "xs:decimal":
            digits = number(n, "v8:NumberQualifiers/v8:Digits")
            frac = number(n, "v8:NumberQualifiers/v8:FractionDigits")
            sign = int(text_at(n, "v8:NumberQualifiers/v8:AllowedSign") == "Nonnegative")
            result.append(["N", digits, frac, sign] if digits or frac or sign else ["N"])
        elif tag == "xs:dateTime":
            fraction = text_at(n, "v8:DateQualifiers/v8:DateFractions")
            result.append(["D", fraction[0]] if fraction in ("Date", "Time") else ["D"])
        elif tag in ("xs:boolean", "v8:Type"):
            result.append(["B" if tag == "xs:boolean" else "T"])
        elif tag in types:
            result.append(["#", Atom(types[tag])])
        else:
            raise ValueError(
                f"Нет идентификатора типа {tag}. Для ссылок на конфигурацию используйте ibcmd и --cf"
            )
    return result


def attribute(n, types):
    column = n.tag == "Column"
    check(n, "Title Type" if column else "Title Type MainAttribute SavedData Columns")
    idx = int(n.get("id"))
    head = [
        5 if column else 9,
        idx if column else [idx],
        0,
        n.get("name"),
        localized(n),
        pattern(n.find("Type"), types),
        RIGHTS,
        RIGHTS,
        [0, 0],
    ]
    if column:
        return [*head, 0]
    cols = [attribute(c, types) for c in n.findall("Columns/Column")]
    return [
        *head,
        [0, 0],
        number(n, "MainAttribute"),
        number(n, "SavedData"),
        0,
        len(cols),
        *cols,
        [0, 0],
        [0, 0],
    ]


def command(n):
    check(n, "Title ToolTip Action ModifiesSavedData CurrentRowUse")
    mode = choice(n, "CurrentRowUse", "Use DontUse Auto", 2)
    return [
        9,
        [int(n.get("id")), COMMAND],
        n.get("name"),
        localized(n),
        localized(n, "ToolTip"),
        RIGHTS,
        [0, 0, 0],
        [4, 0, [0], "", -1, -1, 1, 0, ""],
        n.findtext("Action"),
        3,
        number(n, "ModifiesSavedData"),
        0,
        [0, 0],
        int(mode != 0),
        0,
        1,
        0,
        0,
        mode,
    ]


def identity(n, rec, index=6):
    rec[1][0] = int(n.get("id"))
    rec[index] = n.get("name")
    return rec


def tooltip(n):
    child = n.find("ExtendedTooltip")
    check(child, "")
    return identity(child, record("ExtendedTooltip"))


class Layout:
    def __init__(self, root):
        self.commands = {
            n.get("name").casefold(): int(n.get("id")) for n in root.findall("Commands/Command")
        }
        self.paths = {}
        for attr in root.findall("Attributes/Attribute"):
            name = attr.get("name").casefold()
            idx = int(attr.get("id"))
            self.paths[name] = [1, [idx]]
            for col in attr.findall("Columns/Column"):
                self.paths[name + "." + col.get("name").casefold()] = [
                    2,
                    [idx],
                    [int(col.get("id"))],
                ]

    def path(self, n):
        path = n.findtext("DataPath")
        if not path:
            return [0]
        if path.casefold() not in self.paths:
            raise ValueError(f"Не поддерживается путь к данным {path}")
        return self.paths[path.casefold()]

    def children(self, n, rec, start):
        children = n.find("ChildItems")
        if children is None:
            return
        items = [len(children)]
        for node in children:
            tag = node.tag
            kind = "Group" if tag in GROUPS else "Field" if tag in FIELDS else tag
            if kind not in ITEM_TYPES:
                raise ValueError(f"Не поддерживается элемент {tag}")
            fn = {
                "Group": self.group,
                "Field": self.field,
                "Button": self.button,
                "LabelDecoration": self.label,
                "Table": self.table,
            }[kind]
            items.extend([Atom(ITEM_TYPES[kind]), fn(node)])
        rec[start : start + 1] = items

    def group(self, n):
        if n is None:
            raise ValueError("Отсутствует командная панель или контекстное меню")
        bar = n.tag in ("ContextMenu", "AutoCommandBar")
        r = identity(n, record("Bar" if bar else "Group"))
        kind, settings = GROUPS[n.tag]
        r[5] = kind
        opts = r[20] = parse(settings)[0]
        common = "Title ToolTip Visible Enabled ReadOnly Width Height HorizontalStretch VerticalStretch ChildItems "
        if not bar:
            r[25] = tooltip(n)
            common += "ExtendedTooltip "
        if n.tag == "UsualGroup":
            common += "Group ShowTitle Representation Behavior"
            opts[3] = choice(
                n, "Representation", "None StrongSeparation WeakSeparation NormalSeparation", 2
            )
            opts[4] = number(n, "ShowTitle", 1)
            g = choice(n, "Group", GROUPING, 2)
            opts[1], opts[22], opts[27] = int(g != 0), 1 if g == 3 else g, g
            opts[10] = opts[24] = opts[28] = choice(n, "Behavior", "Usual Collapsible")
        if n.tag == "Pages":
            common += "PagesRepresentation Events"
            mode = choice(
                n,
                "PagesRepresentation",
                "None TabsOnTop TabsOnBottom TabsOnLeftHorizontal TabsOnRightHorizontal Swipe Auto",
                1,
            )
            opts[1], opts[5] = 1 if mode == 6 else mode, mode
            opts[2] = events(n, "Pages")
        if n.tag == "AutoCommandBar":
            common += "Autofill"
            opts[2] = number(n, "Autofill", 1)
        check(n, common)
        r[7], r[8] = localized(n), localized(n, "ToolTip")
        set_numbers(
            n,
            r,
            Enabled=10,
            ReadOnly=11,
            Width=12,
            Height=13,
            HorizontalStretch=14,
            VerticalStretch=15,
            Visible=22,
        )
        self.children(n, r, 21)
        return r

    def field(self, n):
        common = "DataPath Title ToolTip Visible Enabled ReadOnly SkipOnInput DefaultItem TitleLocation TitleHeight ShowInHeader ShowInFooter EditMode ContextMenu ExtendedTooltip Events "
        r = identity(n, record("Field"))
        r[7] = choice(n, "TitleLocation", LOCATION, 1)
        r[9], r[10], r[11] = localized(n), localized(n, "ToolTip"), self.path(n)
        set_numbers(
            n,
            r,
            TitleHeight=8,
            Enabled=13,
            ReadOnly=14,
            SkipOnInput=15,
            DefaultItem=16,
            ShowInHeader=20,
            ShowInFooter=21,
            Visible=43,
        )
        r[26] = choice(n, "EditMode", "Directly Enter EnterOnInput", 1)
        kind, settings = FIELDS[n.tag]
        r[5] = kind
        opts = r[39] = parse(settings)[0]
        if n.tag == "CalendarField":
            # Границы дат в V8 должны содержать 14 цифр, включая нули года.
            opts[8] = opts[9] = Atom("00010101000000")
        r[42], r[52] = self.group(n.find("ContextMenu")), tooltip(n)
        dimensions = "Width Height HorizontalStretch VerticalStretch "
        if n.tag == "InputField":
            common += (
                dimensions
                + "MaxWidth MaxHeight AutoMaxWidth AutoMaxHeight PasswordMode MultiLine ChoiceButton ClearButton DropListButton OpenButton QuickChoice Mask Format EditFormat InputHint"
            )
            set_numbers(
                n,
                opts,
                Width=2,
                Height=3,
                HorizontalStretch=4,
                VerticalStretch=5,
                PasswordMode=7,
                MultiLine=8,
                ChoiceButton=12,
                ClearButton=13,
                OpenButton=15,
                QuickChoice=23,
                DropListButton=47,
                AutoMaxWidth=49,
                MaxWidth=50,
                AutoMaxHeight=52,
                MaxHeight=53,
            )
            opts[18] = n.findtext("Mask", "")
            for idx, tag in [(29, "Format"), (30, "EditFormat"), (44, "InputHint")]:
                opts[idx] = localized(n, tag)
            opts[36] = events(n, "InputField", EVENTS["Field"])
            r[40] = events(n, "Field", EVENTS["InputField"])
        else:
            r[40] = events(n, "Field")
            if kind in (3, 5):
                prop = "CheckBoxType" if kind == 3 else "RadioButtonType"
                common += prop
                choice(n, prop, "Auto")
            elif kind in (9, 10):
                common += "Width Height"
                set_numbers(n, opts, Width=1, Height=2)
            else:
                common += dimensions
                h, v = (11, 12) if kind == 15 else (3, 4)
                set_numbers(n, opts, Width=1, Height=2, HorizontalStretch=h, VerticalStretch=v)
        check(n, common)
        return r

    def label(self, n):
        check(
            n,
            "Title ToolTip Visible Enabled Width Height HorizontalStretch VerticalStretch Hyperlink Events ContextMenu ExtendedTooltip",
        )
        r = identity(n, record("LabelDecoration"))
        r[7] = r[23][1] = localized(n)
        r[8] = localized(n, "ToolTip")
        set_numbers(
            n,
            r,
            Enabled=9,
            Width=10,
            Height=11,
            HorizontalStretch=12,
            VerticalStretch=13,
            Visible=21,
        )
        r[18][1] = number(n, "Hyperlink")
        r[18][5] = events(n, "LabelDecoration")
        r[20], r[26] = self.group(n.find("ContextMenu")), tooltip(n)
        return r

    def button(self, n):
        check(
            n,
            "Type Title CommandName Representation DefaultItem DefaultButton Visible Enabled Width Height MaxHeight MaxWidth HorizontalStretch VerticalStretch SkipOnInput ExtendedTooltip",
        )
        r = identity(n, record("Button"), 5)
        mode = choice(n, "Type", "CommandBarButton UsualButton Hyperlink CommandBarHyperlink", 1)
        r[4], r[46] = mode % 3, mode
        r[6] = localized(n)
        key = n.findtext("CommandName", "").casefold()
        if not key.startswith("form.command.") or key[13:] not in self.commands:
            raise ValueError(f"Ожидается кнопка команды формы: {n.get('name')}")
        r[8][0] = self.commands[key[13:]]
        r[10] = choice(n, "Representation", "Text Picture PictureAndText Auto", 3)
        set_numbers(
            n,
            r,
            Enabled=7,
            DefaultButton=11,
            DefaultItem=13,
            Width=16,
            Height=17,
            Visible=26,
            SkipOnInput=29,
            MaxWidth=35,
            MaxHeight=38,
            HorizontalStretch=39,
            VerticalStretch=40,
        )
        r[32] = tooltip(n)
        return r

    def table(self, n):
        check(
            n,
            "DataPath Title TitleLocation ToolTip Visible Enabled ReadOnly Header Footer DefaultItem Width Height HeightInTableRows AutoInsertNewRow ChangeRowSet ChangeRowOrder HorizontalStretch VerticalStretch UseAlternationRowColor SkipOnInput CommandBarLocation AutoRefresh AutoRefreshPeriod RowFilter Events ChildItems ExtendedTooltip ContextMenu AutoCommandBar "
            + " ".join(ADDITIONS),
        )
        if n.find("RowFilter") is not None and n.find("RowFilter").get("xsi:nil") != "true":
            raise ValueError("Не поддерживается отбор таблицы")
        r = identity(n, record("Table"), 5)
        r[6] = choice(n, "TitleLocation", LOCATION, 0)
        r[8] = choice(n, "CommandBarLocation", "None Auto Top Bottom", 1)
        r[9], r[10], r[11] = localized(n), localized(n, "ToolTip"), self.path(n)
        set_numbers(
            n,
            r,
            Enabled=13,
            ReadOnly=14,
            DefaultItem=16,
            ChangeRowSet=17,
            ChangeRowOrder=18,
            Width=19,
            Height=20,
            HeightInTableRows=21,
            Header=26,
            Footer=28,
            UseAlternationRowColor=36,
            AutoInsertNewRow=37,
            HorizontalStretch=41,
            VerticalStretch=42,
            Visible=66,
            SkipOnInput=71,
        )
        r[60], r[62], r[75] = (
            self.group(n.find("ContextMenu")),
            self.group(n.find("AutoCommandBar")),
            tooltip(n),
        )
        for i, tag in enumerate(ADDITIONS):
            node = n.find(tag)
            check(node, "AdditionSource ContextMenu ExtendedTooltip")
            addition = identity(node, record(tag))
            addition[15], addition[17] = self.group(node.find("ContextMenu")), tooltip(node)
            addition[19][0] = r[1][0]
            r[80 + 2 * i] = addition
        self.children(n, r, 63)
        r[57] = events(n, "Table")
        props = []
        if number(n, "AutoRefresh"):
            props.extend([5, ["B", 1]])
        if n.find("AutoRefreshPeriod") is not None:
            props.extend([6, ["N", number(n, "AutoRefreshPeriod")]])
        props.extend([13, ["U"]])
        if r[57][0]:
            props.extend([19, ["S", ""]])
        r[54:57] = [len(props) // 2, *props]
        return r

    def form(self, n):
        check(
            n,
            "Width Height AutoTitle Title Group AutoFillCheck ShowTitle ShowCloseButton WindowOpeningMode Events AutoCommandBar ChildItems Attributes Parameters Commands",
        )
        r = record("Form")
        r[2] = choice(n, "WindowOpeningMode", "Independent LockOwnerWindow LockWholeInterface")
        set_numbers(
            n, r, Width=3, Height=4, AutoTitle=9, AutoFillCheck=13, ShowTitle=41, ShowCloseButton=42
        )
        r[10] = localized(n)
        g = choice(n, "Group", GROUPING)
        r[11], r[38], r[45] = int(g != 0), 1 if g == 3 else g, g
        r[19] = events(n, "Form")
        r[22] = self.group(n.find("AutoCommandBar"))
        self.children(n, r, 23)
        return r


def write_form(xml, code, object_type, type_id):
    root = read_form(xml)
    types = {**TYPES, object_type: type_id}
    attrs = [attribute(n, types) for n in root.findall("Attributes/Attribute")]
    params = []
    for n in root.findall("Parameters/Parameter"):
        check(n, "Type KeyParameter")
        params.append([0, n.get("name"), pattern(n.find("Type"), types), number(n, "KeyParameter")])
    commands = [command(n) for n in root.findall("Commands/Command")]
    settings = Atom("#base64:" + base64.b64encode(SETTINGS.encode("utf-8-sig")).decode())
    data = [
        4,
        Layout(root).form(root),
        code,
        [4, len(attrs), *attrs, 0, 0, [settings]],
        [0, len(params), *params],
        [0, len(commands), *commands],
        [0, 0],
        [0, 0],
        0,
        0,
    ]
    return dump(data).encode("utf-8-sig")


def inspect_form(data):
    """Восстанавливаем связи по числовым идентификаторам из самих записей."""
    root, attrs, commands = data[1], data[3], data[5]
    if data[0] != 4 or root[0] != 50 or attrs[0] != 4:
        raise ValueError("Неподдерживаемая версия управляемой формы")
    paths = {}
    names = []
    for a in attrs[2 : 2 + attrs[1]]:
        idx = a[1][0]
        names.append(a[3])
        paths[(idx,)] = a[3]
        for col in a[14 : 14 + a[13]]:
            paths[idx, col[1]] = a[3] + "." + col[3]
    actions = {c[2]: c[8] for c in commands[2:]}
    buttons = {c[1][0]: "Form.Command." + c[2] for c in commands[2:]}
    if len(names) != attrs[1] or len(actions) != commands[1]:
        raise ValueError("Повреждён список реквизитов или команд")
    info = {"attributes": names, "commands": actions, "events": [], "buttons": [], "fields": []}
    kinds = {Atom(uid): kind for kind, uid in ITEM_TYPES.items()}

    def handlers(items):
        info["events"].extend(items[2 : 2 * items[0] + 1 : 2])

    def children(record, idx):
        for i in range(idx + 1, idx + 1 + 2 * record[idx], 2):
            kind = kinds[record[i]]
            child = record[i + 1]
            if kind in ("Field", "Table"):
                path = child[11]
                if path[0]:
                    info["fields"].append(paths[tuple(step[0] for step in path[1:])])
            if kind == "Field":
                handlers(child[40])
                if child[5] == 2:
                    handlers(child[39][36])
                children(child[42], 21)
            elif kind == "Table":
                # Перед событиями размещены пары (свойство, значение).
                offset = 55 + 2 * child[54]
                handlers(child[offset])
                children(child[offset + 3], 21)
                children(child[offset + 5], 21)
                children(child, offset + 6)
            elif kind == "Group":
                if child[5] == 3:
                    handlers(child[20][2])
                children(child, 21)
            elif kind == "Button":
                info["buttons"].append(buttons[child[8][0]])
            elif kind == "LabelDecoration":
                handlers(child[18][5])
                children(child[20], 21)

    handlers(root[19])
    children(root[22], 21)
    children(root, 23)
    for key in ("events", "buttons", "fields"):
        info[key].sort()
    return info
