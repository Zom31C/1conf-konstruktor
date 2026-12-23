"""Статический список выбора в XML, в двоичной форме V8 и в описании BSL."""

import re
from datetime import datetime

from bsl_trans_form.syntax import Call, Ref, quote, string
from bsl_trans_form.xmlio import FormError, element
from mxlbuilder.v8serial import Atom

TAGS = {"InputField", "RadioButtonField"}
NUMBER = re.compile(r"-?[0-9]+(?:\.[0-9]+)?")
EMPTY_PICTURE = [4, 0, [0], "", -1, -1, 1, 0, ""]


def describe(info, name, mode, count):
    if mode or count:
        info.setdefault("choice_fields", {})[name] = {
            "list_choice_mode": bool(mode),
            "items": count,
        }


def xml_item(kind, value, title, state=66):
    attrs = {"xsi:type": "xs:" + kind} if kind else {"xsi:nil": "true"}
    item = element("xr:Item")
    item.extend(
        [
            element("xr:Presentation", title),
            element("xr:CheckState", str(state)),
            element("xr:Value", value, **attrs),
        ]
    )
    return item


def date_value(args):
    if len(args) == 1 and isinstance(args[0], str):
        digits = args[0]
        if len(digits) == 8:
            digits += "000000"
        if re.fullmatch("[0-9]{14}", digits):
            return datetime.strptime(digits, "%Y%m%d%H%M%S")
    if len(args) in (3, 6) and all(isinstance(a, Ref) and a.name.isdecimal() for a in args):
        return datetime(*(int(a.name) for a in args))
    raise FormError("В списке выбора дата задаётся через Дата(год, месяц, день)")


def from_call(call):
    call.check(1, 2)
    value = call.args[0]
    title = string(call.args[1]) if len(call.args) > 1 else ""
    if isinstance(value, str):
        return xml_item("string", value, title)
    if isinstance(value, Ref):
        if value.name == "неопределено":
            return xml_item(None, None, title)
        if value.name in ("истина", "ложь"):
            return xml_item("boolean", "true" if value.name == "истина" else "false", title)
        if NUMBER.fullmatch(value.name):
            return xml_item("decimal", value.name, title)
    if isinstance(value, Call) and value.name == "дата":
        return xml_item("dateTime", date_value(value.args).isoformat(), title)
    raise FormError("В списке выбора ожидается строка, число, булево, дата или Неопределено")


def to_binary(node):
    if node is None:
        return [3, 0]
    items = [3, len(node)]
    flags = []
    for item in node:
        value = item.find("xr:Value")
        if (
            item.tag != "xr:Item"
            or value is None
            or any(
                x.tag not in ("xr:Presentation", "xr:Value", "xr:CheckState") or len(x)
                for x in item
            )
        ):
            raise ValueError("Не поддерживается элемент списка выбора")
        text = value.text or ""
        kind = value.get("xsi:type")
        if value.get("xsi:nil") == "true" and not kind and not text:
            pair = ["U"]
        elif kind == "xs:string":
            pair = ["S", text]
        elif kind == "xs:boolean" and text in ("true", "false", "1", "0"):
            pair = ["B", int(text in ("true", "1"))]
        elif kind == "xs:decimal" and NUMBER.fullmatch(text):
            pair = ["N", Atom(text)]
        elif kind == "xs:dateTime":
            date = datetime.fromisoformat(text)
            if date.tzinfo or date.microsecond:
                raise ValueError("Для списка выбора нужна локальная дата с точностью до секунды")
            pair = ["D", Atom(date.isoformat().translate(str.maketrans("", "", "-:T")))]
        else:
            raise ValueError(f"Не поддерживается значение списка выбора {kind}")
        items.extend([item.findtext("xr:Presentation", ""), pair])
        flags.append([int(item.findtext("xr:CheckState", "66")), EMPTY_PICTURE])
    return items + flags


def to_xml(data):
    count = data[1]
    if data[0] != 3 or count < 0 or len(data) != 2 + 3 * count:
        raise ValueError("Неподдерживаемый формат списка выбора")
    node = element("ChoiceList")
    for i in range(count):
        title, pair = data[2 + i * 2 : 4 + i * 2]
        kind, value = ("U", None) if pair == ["U"] else pair
        state, picture = data[2 + count * 2 + i]
        if picture != EMPTY_PICTURE:
            raise ValueError("Картинка элемента списка выбора требует ibcmd")
        if kind == "U":
            item = xml_item(None, None, title, state)
        elif kind == "S":
            item = xml_item("string", value, title, state)
        elif kind == "N" and NUMBER.fullmatch(str(value)):
            item = xml_item("decimal", str(value), title, state)
        elif kind == "B" and value in (0, 1):
            item = xml_item("boolean", "true" if value else "false", title, state)
        elif kind == "D":
            date = date_value([str(value).zfill(14)])
            item = xml_item("dateTime", date.isoformat(), title, state)
        else:
            raise ValueError(f"Неизвестный тип значения списка выбора {kind}")
        node.append(item)
    return node


def statements(node, var):
    values = to_binary(node)
    lines = []
    for i in range(values[1]):
        title, pair = values[2 + 2 * i : 4 + 2 * i]
        kind, value = ("U", None) if pair == ["U"] else pair
        if kind == "U":
            literal = "Неопределено"
        elif kind == "S":
            literal = quote(value)
        elif kind == "N":
            literal = str(value)
        elif kind == "B":
            literal = "Истина" if value else "Ложь"
        else:
            date = date_value([str(value).zfill(14)])
            args = (date.year, date.month, date.day, date.hour, date.minute, date.second)
            literal = "Дата(" + ", ".join(map(str, args)) + ")"
        if title:
            literal += ", " + quote(title)
        lines.append(f"{var}.СписокВыбора.Добавить({literal});")
    return lines
