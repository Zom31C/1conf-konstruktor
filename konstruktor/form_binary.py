"""Запись управляемых форм в скобочную сериализацию V8 версии 8.3.26."""

import base64
import re
from contextvars import ContextVar

from bsl_trans_form.xmlio import read_form
from mxlbuilder._webcolors import WEB_COLORS
from mxlbuilder.v8serial import Atom, dump, parse

from . import choices, pictures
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


# Позиции свойств в записях V8 общие для чтения и записи.
PROPERTIES = {
    "Form": {
        "Width": 3,
        "Height": 4,
        "AutoTitle": 9,
        "AutoFillCheck": 13,
        "Customizable": 14,
        "AutoURL": 27,
        "ShowTitle": 41,
        "ShowCloseButton": 42,
    },
    "Table": {
        "Enabled": 13,
        "ReadOnly": 14,
        "DefaultItem": 16,
        "ChangeRowSet": 17,
        "ChangeRowOrder": 18,
        "Width": 19,
        "Height": 20,
        "HeightInTableRows": 21,
        "ChoiceMode": 22,
        "Header": 26,
        "HeaderHeight": 27,
        "Footer": 28,
        "HorizontalLines": 32,
        "VerticalLines": 33,
        "UseAlternationRowColor": 36,
        "AutoInsertNewRow": 37,
        "HorizontalStretch": 41,
        "VerticalStretch": 42,
        "EnableStartDrag": 52,
        "EnableDrag": 53,
        "AutoMarkIncomplete": 64,
        "AutoAddIncomplete": 65,
        "Visible": 66,
        "MultipleChoice": 67,
        "SkipOnInput": 71,
    },
    "Button": {
        "Enabled": 7,
        "DefaultButton": 11,
        "DefaultItem": 13,
        "Width": 16,
        "Height": 17,
        "Check": 24,
        "Visible": 26,
        "SkipOnInput": 29,
        "MaxWidth": 35,
        "MaxHeight": 38,
        "HorizontalStretch": 39,
        "VerticalStretch": 40,
    },
    "LabelDecoration": {
        "Enabled": 9,
        "Width": 10,
        "Height": 11,
        "HorizontalStretch": 12,
        "VerticalStretch": 13,
        "Visible": 21,
    },
    "InputField": {
        "Width": 2,
        "Height": 3,
        "HorizontalStretch": 4,
        "VerticalStretch": 5,
        "PasswordMode": 7,
        "MultiLine": 8,
        "ExtendedEdit": 9,
        "MarkNegatives": 10,
        "ChoiceListButton": 11,
        "ChoiceButton": 12,
        "ClearButton": 13,
        "SpinButton": 14,
        "OpenButton": 15,
        "ListChoiceMode": 19,
        "ChoiceListHeight": 21,
        "DropListWidth": 22,
        "QuickChoice": 23,
        "AutoChoiceIncomplete": 28,
        "AutoMarkIncomplete": 31,
        "ChooseType": 32,
        "TypeDomainEnabled": 35,
        "TextEdit": 41,
        "CreateButton": 45,
        "DropListButton": 47,
        "AutoMaxWidth": 49,
        "MaxWidth": 50,
        "AutoMaxHeight": 52,
        "MaxHeight": 53,
    },
    "Field": {
        "TitleHeight": 8,
        "Enabled": 13,
        "ReadOnly": 14,
        "SkipOnInput": 15,
        "DefaultItem": 16,
        "ShowInHeader": 20,
        "ShowInFooter": 21,
        "CellHyperlink": 22,
        "AutoCellHeight": 28,
        "Visible": 43,
    },
    "Group": {
        "Enabled": 10,
        "ReadOnly": 11,
        "Width": 12,
        "Height": 13,
        "HorizontalStretch": 14,
        "VerticalStretch": 15,
        "Visible": 22,
    },
    "UsualGroup": {"Collapsed": 12, "ShowLeftMargin": 13},
    "CheckBoxField": {"ThreeState": 1, "EqualItemsWidth": 11},
    "LabelField": {"MarkNegatives": 5},
    "RadioButtonField": {"ColumnsCount": 2, "EqualColumnsWidth": 11},
    "ProgressBarField": {"ShowPercent": 9},
    "CalendarField": {"EnableStartDrag": 12, "EnableDrag": 13, "ShowMonthsPanel": 15},
    "PictureField": {"Zoomable": 7, "EnableStartDrag": 14, "EnableDrag": 15},
    "SpreadSheetDocumentField": {
        "Protection": 10,
        "Edit": 13,
        "ShowGrid": 5,
        "ShowHeaders": 6,
        "ShowCellNames": 25,
        "ShowRowAndColumnNames": 26,
    },
}


# Геометрия полей хранится в настройках конкретного вида поля.
for _tag in FIELDS.keys() - {"InputField", "CheckBoxField", "RadioButtonField"}:
    _sizes = PROPERTIES.setdefault(_tag, {})
    _sizes.update(Width=1, Height=2)
    if _tag not in ("ProgressBarField", "TrackBarField"):
        _horizontal = 11 if _tag == "HTMLDocumentField" else 3
        _sizes.update(HorizontalStretch=_horizontal, VerticalStretch=_horizontal + 1)


TABLE_FLAGS = {
    "RestoreCurrentRow": (9, 1),
    "ShowRoot": (11, 1),
    "AllowRootChoice": (12, 0),
    "AllowGettingCurrentRowURL": (20, 1),
}
for _tag, _width, _height in (
    ("Table", 86, 89),
    ("Button", 34, 37),
    ("LabelDecoration", 27, 30),
    ("LabelField", 15, 18),
    ("ProgressBarField", 11, 14),
    ("CalendarField", 19, 22),
    ("PictureField", 17, 20),
    ("SpreadSheetDocumentField", 20, 23),
    ("TextDocumentField", 10, 13),
    ("HTMLDocumentField", 6, 9),
    ("TrackBarField", 13, 16),
):
    PROPERTIES.setdefault(_tag, {}).update(
        AutoMaxWidth=_width, MaxWidth=_width + 1, AutoMaxHeight=_height, MaxHeight=_height + 1
    )

NAMED_COLORS = {
    **{"web:" + name: (2, number) for name, number in WEB_COLORS.items()},
    "win:WindowText": (1, 8),
    "style:FormBackColor": (3, -1),
    "style:FieldBackColor": (3, -10),
    "style:SpecialTextColor": (3, -16),
    "style:NegativeTextColor": (3, -17),
    "style:ButtonTextColor": (3, -21),
}
COLOR_NAMES = {code: name for name, code in NAMED_COLORS.items()}
UPDATE_ON_CHANGE = "Auto DontUpdate"
COLORS = {
    "Field": {"TitleTextColor": 31, "TitleBackColor": 33},
    "Table": {"BackColor": 45, "TextColor": 46, "BorderColor": 47, "TitleTextColor": 49},
    "Group": {"TitleTextColor": 16},
    "UsualGroup": {"BackColor": 9},
    "Button": {"BackColor": 19, "TextColor": 20, "BorderColor": 21},
    "LabelDecoration": {"TextColor": 14},
    "Label": {"BackColor": 6, "BorderColor": 7},
    "InputField": {"TextColor": 37, "BackColor": 38, "BorderColor": 39},
    "CheckBoxField": {"TextColor": 6, "BackColor": 3, "BorderColor": 2},
    "LabelField": {"TextColor": 8, "BackColor": 9, "BorderColor": 13},
    "RadioButtonField": {"TextColor": 3, "BackColor": 8, "BorderColor": 5},
    "ProgressBarField": {"BorderColor": 10},
    "CalendarField": {"BorderColor": 11},
    "PictureField": {"TextColor": 10, "BorderColor": 11},
    "SpreadSheetDocumentField": {"BorderColor": 15},
    "TextDocumentField": {"TextColor": 6, "BackColor": 7, "BorderColor": 8},
    "HTMLDocumentField": {"BorderColor": 3},
    "TrackBarField": {"BorderColor": 12},
}
FIELD_EVENTS = {
    "InputField": 36,
    "LabelField": 12,
    "CalendarField": 14,
    "PictureField": 16,
    "SpreadSheetDocumentField": 18,
    "TextDocumentField": 15,
    "HTMLDocumentField": 5,
}
FIELD_TAGS = {kind: tag for tag, (kind, _) in FIELDS.items()}
HORIZONTAL = "Left Center Right Auto"
VERTICAL = "Top Center Bottom Auto"
SPACING = "Auto None Half Single OneAndHalf Double"
TOOLTIP = "Auto None Balloon Button ShowAuto ShowTop ShowLeft ShowBottom ShowRight"
COMMAND_BAR_LOCATION = "None Auto Top Bottom"
FOLDERS = "Items Folders FoldersAndItems Auto"
LOCATION_IN_BAR = "Auto InAdditionalSubmenu InCommandBar InCommandBarAndInAdditionalSubmenu"
ALIGN = {
    "Form": (35, 36, 33, 34),
    "UsualGroup": (17, 18, 15, 16),
}
ENUM_PROPERTIES = {
    kind: {
        "HorizontalAlign": (h, HORIZONTAL),
        "VerticalAlign": (v, VERTICAL),
        "HorizontalSpacing": (hs, SPACING),
        "VerticalSpacing": (vs, SPACING),
    }
    for kind, (h, v, hs, vs) in ALIGN.items()
}
ENUM_PROPERTIES["Form"]["CommandBarLocation"] = (17, COMMAND_BAR_LOCATION)
ENUM_PROPERTIES["Form"]["AutoSaveDataInSettings"] = (7, "DontUse Use")
ENUM_PROPERTIES["UsualGroup"]["ChildItemsWidth"] = (2, "Auto Equal")
for _kind, _h, _v, _tip in (
    ("Field", 53, 54, 50),
    ("Table", 91, 92, 73),
    ("Group", 27, 28, 23),
    ("Button", 41, 42, 30),
    ("LabelDecoration", 32, 33, 24),
):
    ENUM_PROPERTIES[_kind] = {
        "GroupHorizontalAlign": (_h, HORIZONTAL),
        "GroupVerticalAlign": (_v, VERTICAL),
        "ToolTipRepresentation": (_tip, TOOLTIP),
    }
ENUM_PROPERTIES["Field"].update(
    {
        "HorizontalAlign": (23, HORIZONTAL),
        "VerticalAlign": (27, VERTICAL),
        "WarningOnEditRepresentation": (17, "Show DontShow Auto"),
        "FixingInTable": (49, "None Left Right"),
        "HeaderHorizontalAlign": (24, HORIZONTAL),
        "FooterHorizontalAlign": (25, HORIZONTAL),
    }
)
ENUM_PROPERTIES["InputField"] = {
    "ChoiceFoldersAndItems": (24, FOLDERS),
    "ChoiceHistoryOnInput": (48, "Auto DontUse"),
    "ChoiceButtonRepresentation": (46, ("Auto", "ShowInDropList", None, "ShowInInputField")),
}
ENUM_PROPERTIES["CheckBoxField"] = {"CheckBoxType": (12, "Auto CheckBox Tumbler")}
ENUM_PROPERTIES["RadioButtonField"] = {"RadioButtonType": (7, "Auto RadioButtons Tumbler")}
ENUM_PROPERTIES["Table"].update(
    {
        "RowSelectionMode": (25, "Cell Row"),
        "InitialTreeView": (39, (None, "ExpandTopLevel", "ExpandAllLevels")),
        "SearchOnInput": (72, "Use DontUse Auto"),
        "SearchStringLocation": (76, "Auto None CommandBar"),
        "ViewStatusLocation": (77, "Auto None"),
        "SearchControlLocation": (78, "Auto None CommandBar"),
    }
)
ENUM_PROPERTIES["Label"] = {"HorizontalAlign": (2, HORIZONTAL), "VerticalAlign": (3, VERTICAL)}


# Один независимый список на запись формы, в том числе при параллельных вызовах MCP.
_issues: ContextVar[list[str] | None] = ContextVar("form_issues", default=None)


def issue(node, message):
    label = " ".join(filter(None, (node.tag, node.get("name"))))
    text = f"{label}: {message}"
    issues = _issues.get()
    if issues is None:
        raise ValueError(text)
    issues.append(text)


def check(node, allowed, *groups):
    if node is None:
        raise ValueError("В форме отсутствует обязательный служебный элемент")
    keys = set(allowed.split())
    for group in (node.tag, *groups):
        keys.update(PROPERTIES.get(group, {}))
        keys.update(ENUM_PROPERTIES.get(group, {}))
        keys.update(COLORS.get(group, {}))
    unknown = sorted({child.tag for child in node} - keys)
    for key in unknown:
        issue(node, f"не поддерживается {key}")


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
    if k == "ListChoiceMode" and value not in ("true", "false"):
        issue(n, "ListChoiceMode ожидает Истина или Ложь")
        return default
    if k in ("ChoiceListHeight", "DropListWidth") and not value.isdecimal():
        issue(n, f"{k} ожидает неотрицательное целое число")
        return default
    if value in ("true", "false", "auto"):
        return {"true": 1, "false": 0, "auto": 2}[value]
    try:
        return int(value)
    except ValueError:
        issue(n, f"недопустимое значение {k}={value}")
        return default


def set_numbers(n, rec, **indices):
    for prop, index in indices.items():
        rec[index] = number(n, prop, rec[index])


def write_properties(n, rec, kind):
    set_numbers(n, rec, **PROPERTIES.get(kind, {}))
    for key, (idx, options) in ENUM_PROPERTIES.get(kind, {}).items():
        rec[idx] = choice(n, key, options, rec[idx])
    for key, idx in COLORS.get(kind, {}).items():
        value = n.findtext(key)
        if value in NAMED_COLORS:
            space, code = NAMED_COLORS[value]
            rec[idx] = [3, space, [code]]
        elif value is not None:
            if not re.fullmatch(r"#[a-fA-F0-9]{6}", value):
                issue(n, f"{key}: неизвестный цвет {value}, укажите #RRGGBB")
                continue
            rec[idx] = [3, 0, [int.from_bytes(bytes.fromhex(value[1:]), "little")]]


def choice(n, k, options, default=0):
    val = n.findtext(k)
    if val is None:
        return default
    try:
        return (options.split() if isinstance(options, str) else options).index(val)
    except ValueError:
        issue(n, f"не поддерживается {k}={val}")
        return default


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
            issue(n, f"не поддерживается событие {name}")
            continue
        pairs.append((uid, item.text))
    pairs.sort()
    result = [len(pairs)]
    for uid, handler in pairs:
        result.extend([Atom(uid), handler])
    result.extend([1, 0])
    for uid, _ in pairs:
        result.extend([Atom(uid), 0, 1])
    return result


def pattern(owner, types):
    n = owner.find("Type")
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
            issue(
                owner,
                f"Нет идентификатора типа {tag}. Для ссылок на конфигурацию используйте ibcmd и --cf",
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
        pattern(n, types),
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


def picture(n, key="Picture"):
    try:
        return pictures.encode(n.find(key))
    except ValueError as exc:
        issue(n, str(exc))
        return pictures.EMPTY


def command(n):
    check(n, "Title ToolTip Action ModifiesSavedData CurrentRowUse Picture")
    mode = choice(n, "CurrentRowUse", "Use DontUse Auto", 2)
    return [
        9,
        [int(n.get("id")), COMMAND],
        n.get("name"),
        localized(n),
        localized(n, "ToolTip"),
        RIGHTS,
        [0, 0, 0],
        picture(n),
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

    def path(self, n, key="DataPath"):
        path = n.findtext(key)
        if not path:
            return [0]
        if path.casefold() not in self.paths:
            issue(n, f"не поддерживается {key}={path}")
            return [0]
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
                issue(node, f"не поддерживается элемент {tag}")
                continue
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
        common = "Title ToolTip ChildItems "
        if not bar:
            r[25] = tooltip(n)
            common += "ExtendedTooltip "
        if n.tag == "UsualGroup":
            common += "Group ShowTitle Representation Behavior CollapsedRepresentationTitle EnableContentChange"
            r[9] = number(n, "EnableContentChange")
            write_properties(n, opts, "UsualGroup")
            opts[14] = localized(n, "CollapsedRepresentationTitle")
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
        check(n, common, "Group")
        r[7], r[8] = localized(n), localized(n, "ToolTip")
        write_properties(n, r, "Group")
        self.children(n, r, 21)
        return r

    def field(self, n):
        common = "DataPath FooterDataPath HeaderPicture Title ToolTip TitleLocation EditMode ContextMenu ExtendedTooltip Events WarningOnEdit FooterText "
        r = identity(n, record("Field"))
        r[7] = choice(n, "TitleLocation", LOCATION, 1)
        r[9], r[10], r[11] = localized(n), localized(n, "ToolTip"), self.path(n)
        r[12] = self.path(n, "FooterDataPath")
        r[29] = picture(n, "HeaderPicture")
        r[18], r[19] = localized(n, "WarningOnEdit"), localized(n, "FooterText")
        write_properties(n, r, "Field")
        r[26] = choice(n, "EditMode", "Directly Enter EnterOnInput", 1)
        kind, settings = FIELDS[n.tag]
        r[5] = kind
        opts = r[39] = parse(settings)[0]
        write_properties(n, opts, n.tag)
        if n.tag in choices.TAGS:
            common += "ChoiceList "
            try:
                opts[1] = choices.to_binary(n.find("ChoiceList"))
            except ValueError as exc:
                issue(n, f"ChoiceList: {exc}")
        if n.tag == "PictureField":
            common += "NonselectedPictureText "
            opts[9] = localized(n, "NonselectedPictureText")
        if n.tag == "CalendarField":
            # Границы дат в V8 должны содержать 14 цифр, включая нули года.
            opts[8] = opts[9] = Atom("00010101000000")
        r[42], r[52] = self.group(n.find("ContextMenu")), tooltip(n)
        if n.tag == "InputField":
            common += "Mask Format EditFormat InputHint"
            opts[18] = n.findtext("Mask", "")
            for idx, tag in [(29, "Format"), (30, "EditFormat"), (44, "InputHint")]:
                opts[idx] = localized(n, tag)
        elif n.tag == "CheckBoxField":
            # 1С дублирует вид флажка в двух версиях свойства.
            opts[4] = opts[12]
        r[40] = events(n, "Field", EVENTS.get(n.tag, {}))
        if n.tag in FIELD_EVENTS:
            opts[FIELD_EVENTS[n.tag]] = events(n, n.tag, EVENTS["Field"])
        check(n, common, "Field")
        return r

    def label(self, n):
        check(
            n,
            "Title ToolTip Hyperlink Events ContextMenu ExtendedTooltip",
            "Label",
        )
        r = identity(n, record("LabelDecoration"))
        r[7] = r[23][1] = localized(n)
        r[8] = localized(n, "ToolTip")
        write_properties(n, r, "LabelDecoration")
        write_properties(n, r[18], "Label")
        r[18][1] = number(n, "Hyperlink")
        r[18][5] = events(n, "LabelDecoration")
        r[20], r[26] = self.group(n.find("ContextMenu")), tooltip(n)
        return r

    def button(self, n):
        check(
            n,
            "Type Title CommandName Representation Picture ExtendedTooltip LocationInCommandBar",
        )
        r = identity(n, record("Button"), 5)
        mode = choice(n, "Type", "CommandBarButton UsualButton Hyperlink CommandBarHyperlink", 1)
        r[4], r[46] = mode % 3, mode
        r[6] = localized(n)
        key = n.findtext("CommandName", "").casefold()
        if not key.startswith("form.command.") or key[13:] not in self.commands:
            issue(
                n,
                f"ожидается кнопка команды формы, получено CommandName={n.findtext('CommandName')}",
            )
        else:
            r[8][0] = self.commands[key[13:]]
        r[10] = choice(n, "Representation", "Text Picture PictureAndText Auto", 3)
        r[25] = picture(n)
        write_properties(n, r, "Button")
        r[49] = choice(n, "LocationInCommandBar", LOCATION_IN_BAR)
        r[15] = (2, 0, 1, 1)[r[49]]
        r[32] = tooltip(n)
        return r

    def table(self, n):
        check(
            n,
            "DataPath Title TitleLocation ToolTip CommandBarLocation ChoiceFoldersAndItems AutoRefresh AutoRefreshPeriod UpdateOnDataChange RowFilter Events ChildItems ExtendedTooltip ContextMenu AutoCommandBar "
            + " ".join((*ADDITIONS, *TABLE_FLAGS)),
        )
        if n.find("RowFilter") is not None and n.find("RowFilter").get("xsi:nil") != "true":
            issue(n, "не поддерживается отбор таблицы RowFilter")
        r = identity(n, record("Table"), 5)
        r[6] = choice(n, "TitleLocation", LOCATION, 0)
        r[8] = choice(n, "CommandBarLocation", COMMAND_BAR_LOCATION, 1)
        r[9], r[10], r[11] = localized(n), localized(n, "ToolTip"), self.path(n)
        write_properties(n, r, "Table")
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
        values = {13: ["U"]}
        if number(n, "AutoRefresh"):
            values[5] = ["B", 1]
        if n.find("AutoRefreshPeriod") is not None:
            values[6] = ["N", number(n, "AutoRefreshPeriod")]
        if n.find("ChoiceFoldersAndItems") is not None:
            values[8] = [
                "#",
                Atom("59ef2b80-c86b-11d5-a3c1-0050bae0a776"),
                choice(n, "ChoiceFoldersAndItems", FOLDERS),
            ]
        if n.find("UpdateOnDataChange") is not None:
            values[14] = [
                "#",
                Atom("eac7bfa0-10b4-4369-996c-d258871ad519"),
                choice(n, "UpdateOnDataChange", UPDATE_ON_CHANGE),
            ]
        for key, (idx, default) in TABLE_FLAGS.items():
            value = number(n, key, default)
            if value != default:
                values[idx] = ["B", value]
        if r[57][0]:
            values[19] = ["S", ""]
        r[54:57] = [len(values), *(part for pair in sorted(values.items()) for part in pair)]
        return r

    def form(self, n):
        check(
            n,
            "Title Group WindowOpeningMode Events AutoCommandBar ChildItems Attributes Parameters Commands",
        )
        r = record("Form")
        r[2] = choice(n, "WindowOpeningMode", "Independent LockOwnerWindow LockWholeInterface")
        write_properties(n, r, "Form")
        r[10] = localized(n)
        g = choice(n, "Group", GROUPING)
        r[11], r[38], r[45] = int(g != 0), 1 if g == 3 else g, g
        r[19] = events(n, "Form")
        r[22] = self.group(n.find("AutoCommandBar"))
        self.children(n, r, 23)
        return r


def write_form(xml, code, object_type, type_id):
    root = read_form(xml)
    issues = []
    token = _issues.set(issues)
    try:
        data = form_record(root, code, object_type, type_id)
    finally:
        _issues.reset(token)
    # Не записываем даже частично собранную форму при наличии ошибок.
    if issues:
        raise ValueError("\n".join(dict.fromkeys(issues)))
    return dump(data).encode("utf-8-sig")


def form_record(root, code, object_type, type_id):
    types = {**TYPES, object_type: type_id}
    attrs = [attribute(n, types) for n in root.findall("Attributes/Attribute")]
    params = []
    for n in root.findall("Parameters/Parameter"):
        check(n, "Type KeyParameter")
        params.append([0, n.get("name"), pattern(n, types), number(n, "KeyParameter")])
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
    return data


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
    for c in commands[2:]:
        pictures.describe(info, "Command." + c[2], pictures.reference(c[7]))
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
                pictures.describe(info, "HeaderPicture." + child[6], pictures.reference(child[29]))
                handlers(child[40])
                kind_tag = FIELD_TAGS.get(child[5])
                if kind_tag in choices.TAGS:
                    opts = child[39]
                    mode = (
                        opts[PROPERTIES["InputField"]["ListChoiceMode"]]
                        if kind_tag == "InputField"
                        else False
                    )
                    choices.describe(info, child[6], mode, opts[1][1])
                if kind_tag in FIELD_EVENTS:
                    handlers(child[39][FIELD_EVENTS[kind_tag]])
                if child[12][0]:
                    info["fields"].append(paths[tuple(step[0] for step in child[12][1:])])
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
                pictures.describe(info, "Button." + child[5], pictures.reference(child[25]))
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
