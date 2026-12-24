"""Автономная сборка EPF/ERF из дерева, созданного render. Формат сборки 8.3.26.

Чтение и замена модуля объекта поддерживают форматы 8.3.26 и 8.3.27.
"""

import hashlib
from uuid import UUID, uuid5

from bsl_trans_form.xmlio import parse as parse_xml
from mxlbuilder import read_bytes
from mxlbuilder.binary_mxl import write_binary
from mxlbuilder.v8serial import Atom, dump, parse

from .container import pack, unpack
from .form_binary import inspect_form, write_form
from .metadata import CLASS_ID, REPORT_ID
from .render import template_info
from .schema_binary import read_schema, write_schema
from .skd import schema_info
from .versions import NATIVE_XML_VERSION

ZERO = Atom(str(UUID(int=0)))
TEMPLATES = Atom("3daea016-69b7-4ed4-9453-127911372fe6")
EPF_FORMS = Atom("d5b0e5ed-256d-401c-9c36-f630cafd8a62")
ERF_FORMS = Atom("a3b368c0-29e2-11d6-a3c7-0050bae0a776")
APPLICATION = Atom("1708fdaa-cbce-4289-b373-07a5a74bee91")
VERSION = [[216, 0, [80326, 0]]]
FORMATS = {80326: "8.3.26", 80327: "8.3.27"}


class FormatError(ValueError):
    """Файл корректен, но его формат не поддерживается автономным чтением."""

    def __init__(self, number):
        self.number = number
        self.detected = f"8.{number // 100 % 100}.{number % 100}"
        supported = ", ".join(FORMATS.values())
        super().__init__(
            f"Формат файла {self.detected}. Автономное чтение поддерживает: {supported}."
        )


def detect_format(files):
    record = decode(files["version"])
    if isinstance(record, list) and len(record) == 1 and isinstance(record[0], list):
        record = record[0]
    if (
        not isinstance(record, list)
        or len(record) != 3
        or record[0] != 216
        or record[1] != 0
        or not isinstance(record[2], list)
        or len(record[2]) != 2
        or record[2][1] != 0
        or not isinstance(record[2][0], int)
    ):
        raise ValueError("Неизвестная запись версии V8")
    return record[2][0]


def encode(record):
    return dump(record).encode("utf-8-sig")


def common(obj, uid):
    props = obj.find("Properties")
    return [
        3,
        [1, 0, uid],
        props.findtext("Name"),
        [1, "ru", props.find("Synonym")[0][1].text],
        "",
        0,
        0,
        ZERO,
        0,
    ]


def versions(files, namespace):
    # У одинаковых файлов одинаковые версии и идентичная сборка.
    versions = [1, len(files) + 2]
    for key in ["", *sorted([*files, "versions"])]:
        digest = hashlib.sha256(files.get(key, b"")).hexdigest()
        versions.extend([key, Atom(str(uuid5(namespace, key + digest)))])
    return encode(versions)


def compile_form(path, info):
    module = path / "Ext/Form/Module.bsl"
    code = module.read_bytes().decode("utf-8-sig") if module.is_file() else ""
    try:
        return write_form(
            (path / "Ext/Form.xml").read_bytes(),
            code,
            "cfg:" + info[1].get("name"),
            info[1][0].text,
        )
    except ValueError as exc:
        raise ValueError(
            "\n".join(f"Форма {path.name}: {line}" for line in str(exc).splitlines())
        ) from exc


def compile_template(path, skd):
    # Исходный MXL из проекта уже проверен при чтении. Сохраняем его версию и данные.
    original = path / "Ext/Template.mxl"
    if not skd and original.is_file():
        return original.read_bytes()
    xml = (path / "Ext/Template.xml").read_bytes()
    try:
        return write_schema(xml) if skd else write_binary(read_bytes(xml))
    except (ValueError, NotImplementedError) as exc:
        raise ValueError(f"Макет {path.name}: {exc}") from exc


def check_parts(source):
    """Проверка тем же кодом, который пишет формы и макеты в EPF и ERF."""
    obj = parse_xml(source.read_bytes())[0]
    issues = []
    for part in obj.findall("ChildObjects/Form"):
        try:
            compile_form(source.with_suffix("") / "Forms" / part.text, obj.find("InternalInfo"))
        except ValueError as exc:
            issues.extend(str(exc).splitlines())
    template_issues = []
    for part in obj.findall("ChildObjects/Template"):
        path = source.with_suffix("") / "Templates" / part.text
        item = parse_xml(path.with_suffix(".xml").read_bytes())[0]
        try:
            compile_template(
                path, item.findtext("Properties/TemplateType") == "DataCompositionSchema"
            )
        except ValueError as exc:
            template_issues.append(str(exc))
    return issues, template_issues


def assemble(source):
    obj = parse_xml(source.read_bytes())[0]
    folder = source.with_suffix("")
    root = obj.get("uuid")
    name = obj.findtext("Properties/Name")
    report = obj.tag == "ExternalReport"
    class_id = Atom(REPORT_ID if report else CLASS_ID)
    form_class = ERF_FORMS if report else EPF_FORMS
    info = obj.find("InternalInfo")
    object_id = Atom(info[0][1].text)
    type_id, value_id = Atom(info[1][0].text), Atom(info[1][1].text)
    files = {"root": f"{{2,{root},}}".encode("utf-8-sig"), "version": encode(VERSION)}
    forms = {}
    templates = {}
    issues = []
    for part in obj.find("ChildObjects"):
        key = part.text
        path = folder / (part.tag + "s") / key
        item = parse_xml(path.with_suffix(".xml").read_bytes())[0]
        uid = Atom(item.get("uuid"))
        meta = common(item, uid)
        if part.tag == "Form":
            forms[key] = uid
            files[str(uid)] = encode(
                [1, [1, [0, [13, meta, 0, 1, [1, ["#", APPLICATION, 1]]], [0]]], 0]
            )
            try:
                content = compile_form(path, info)
            except ValueError as exc:
                issues.append(str(exc))
                continue
        else:
            templates[key] = uid
            skd = item.findtext("Properties/TemplateType") == "DataCompositionSchema"
            files[str(uid)] = encode([1, [2, 6 if skd else 0, meta], 0])
            try:
                content = compile_template(path, skd)
            except ValueError as exc:
                issues.append(str(exc))
                continue
        files[str(uid) + ".0"] = content

    if issues:
        raise ValueError("\n".join(issues))

    default = (obj.findtext("Properties/DefaultForm") or "").split(".")[-1]
    schema = (obj.findtext("Properties/MainDataCompositionSchema") or "").split(".")[-1]
    props = [4, type_id, value_id, [0, common(obj, object_id)], forms[default] if default else ZERO]
    form_list = [form_class, len(forms), *forms.values()]
    layouts = [TEMPLATES, len(templates), *templates.values()]
    if report:
        props.extend([templates[schema], ZERO, ZERO, ZERO, ZERO, "", ZERO, ZERO])
        groups = [
            layouts,
            [Atom("7e7123e0-29e2-11d6-a3c7-0050bae0a776"), 0],
            form_list,
            [Atom("b077d780-29e2-11d6-a3c7-0050bae0a776"), 0],
        ]
    else:
        props.extend(["", ZERO])
        groups = [
            [Atom("2bcef0d1-0981-11d6-b9b8-0050bae0a95d"), 0],
            layouts,
            form_list,
            [Atom("ec6bb5e5-b7a8-4d75-bec9-658107a699cf"), 0],
        ]
    files[root] = encode([1, [Atom(root)], 1, [class_id, [1, props, len(groups), *groups]]])
    module = folder / "Ext/ObjectModule.bsl"
    if module.is_file():
        files[str(object_id) + ".0"] = pack(
            {"info": encode([3, 1, 0, "", 0]), "text": module.read_bytes()}, compress=False
        )

    entries = []
    types = [0]
    if forms:
        entries.append([object_id, object_id, 1, [class_id, name]])
        types = [1, [type_id, object_id, 0]]
    if default:
        entries.append([forms[default], forms[default], 1, [form_class, default]])
    if schema:
        entries.append([templates[schema], templates[schema], 1, [TEMPLATES, schema]])
    files["copyinfo"] = encode([4, [len(entries), *entries], types, [0], [0, 0], [0]])
    files["versions"] = versions(files, UUID(root))
    return pack(files)


def decode(data):
    parsed = parse(data.decode("utf-8-sig"))
    if len(parsed) != 1 or not isinstance(parsed[0], list):
        raise ValueError("Ожидается одна запись V8")
    return parsed[0]


def catalog(files, suffix=None):
    """Читаем оглавление отдельно от содержимого форм, модулей и макетов."""
    number = detect_format(files)
    if number not in FORMATS:
        raise FormatError(number)
    directory = decode(files["versions"])
    if (
        directory[0] != 1
        or len(directory) != 2 + 2 * directory[1]
        or set(directory[2::2]) != {"", *files}
        or decode(files["copyinfo"])[0] != 4
    ):
        raise ValueError("Некорректный каталог метаданных V8")
    index = decode(files["root"])
    if index[0] != 2:
        raise ValueError("Неподдерживаемая версия корневой записи V8")
    root = index[1]
    meta = decode(files[str(root)])
    class_id, body = meta[3]
    report = class_id == Atom(REPORT_ID) if suffix is None else suffix.lower() == ".erf"
    if meta[1] != [root] or class_id != Atom(REPORT_ID if report else CLASS_ID):
        raise ValueError("Тип метаданных не совпадает с расширением файла")
    props = body[1]
    obj = props[3][1]
    if not isinstance(obj[2], str) or not obj[2] or body[2] != len(body) - 3:
        raise ValueError("Повреждено описание объекта")
    groups = {}
    for group in body[3:]:
        if group[1] != len(group) - 2:
            raise ValueError("Неверное количество дочерних объектов")
        groups[group[0]] = group[2:]
    forms = {}
    for uid in groups[ERF_FORMS if report else EPF_FORMS]:
        desc = decode(files[str(uid)])[1][1][1][1]
        name = desc[2]
        if not isinstance(name, str) or not name or desc[1][2] != uid or name in forms:
            raise ValueError("Неверный идентификатор или повтор имени формы")
        forms[name] = uid
    templates = {}
    for uid in groups[TEMPLATES]:
        desc = decode(files[str(uid)])[1]
        name = desc[2][2]
        if not isinstance(name, str) or not name or desc[2][1][2] != uid or name in templates:
            raise ValueError("Неверный идентификатор или повтор имени макета")
        templates[name] = (uid, desc[1])
    return report, props, forms, templates


def describe(files, suffix):
    report, props, forms, templates = catalog(files, suffix)
    obj = props[3][1]
    modules = {}
    module = str(obj[1][2]) + ".0"
    if module in files:
        nested = unpack(files[module], compressed=False)
        if decode(nested["info"]) != [3, 1, 0, "", 0]:
            raise ValueError("Неподдерживаемый модуль объекта")
        modules["Ext/ObjectModule.bsl"] = nested["text"].decode("utf-8-sig")
    result = {
        "name": obj[2],
        "forms": {},
        "templates": {},
        "native_format": FORMATS[detect_format(files)],
        "native_xml_version": NATIVE_XML_VERSION,
    }
    names = {ZERO: ""}
    for name, uid in forms.items():
        names[uid] = name
        form = decode(files[str(uid) + ".0"])
        try:
            result["forms"][name] = inspect_form(form)
        except (ValueError, TypeError, KeyError, IndexError, AttributeError) as exc:
            # Более новый формат платформы: состав формы читается частично.
            result["forms"][name] = {"native_inspection": False, "error": str(exc)}
        if len(form) > 2 and isinstance(form[2], str) and form[2]:
            modules[f"Forms/{name}/Ext/Form/Module.bsl"] = form[2]
    result["default_form"] = names[props[4]]
    schemas = {}
    for name, (uid, kind) in templates.items():
        data = files[str(uid) + ".0"]
        if kind == 6:
            schemas[uid] = name
            try:
                result["templates"][name] = schema_info(read_schema(data))
            except (ValueError, TypeError, KeyError, IndexError, AttributeError) as exc:
                result["templates"][name] = {
                    "type": "DataCompositionSchema",
                    "native_inspection": False,
                    "error": str(exc),
                }
        elif kind == 0:
            try:
                result["templates"][name] = template_info(read_bytes(data))
            except (ValueError, TypeError, KeyError, IndexError, AttributeError) as exc:
                result["templates"][name] = {
                    "type": "SpreadsheetDocument",
                    "native_inspection": False,
                    "error": str(exc),
                }
        else:
            raise ValueError(f"Неподдерживаемый тип макета {name}")
    if report:
        result["main_schema"] = schemas[props[5]]
    result["modules"] = sorted(modules)
    return result, modules


def execute(binary, source=None):
    if source:
        binary.write_bytes(assemble(source))
    data = binary.read_bytes()
    try:
        files = unpack(data)
    except (
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        AttributeError,
        RecursionError,
        SyntaxError,
    ) as exc:
        raise ValueError(f"Повреждён контейнер V8: {exc}") from exc
    try:
        result, modules = describe(files, binary.suffix)
    except FormatError:
        raise
    except (
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        AttributeError,
        RecursionError,
        SyntaxError,
    ) as exc:
        raise ValueError(f"Повреждена или не поддерживается запись V8: {exc}") from exc
    if source:
        folder = source.with_suffix("")
        for path in folder.rglob("*.bsl"):
            key = path.relative_to(folder).as_posix()
            if modules.get(key) != path.read_bytes().decode("utf-8-sig"):
                raise ValueError(f"После сборки изменился модуль {key}")
    return result


def module_entry(files):
    """Ключ записи модуля объекта и корневой UUID без разбора форм и макетов."""
    index = decode(files["root"])
    if index[0] != 2:
        raise ValueError("Неподдерживаемая версия корневой записи V8")
    root = index[1]
    meta = decode(files[str(root)])
    class_id, body = meta[3]
    if class_id not in (Atom(CLASS_ID), Atom(REPORT_ID)):
        raise ValueError("Ожидается внешняя обработка или отчёт")
    obj = body[1][3][1]
    return str(obj[1][2]) + ".0", root


def patch_module(data, code):
    """Заменить модуль объекта, сохранив UUID, формы, макеты и версию формата."""
    try:
        files = unpack(data)
    except (
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        AttributeError,
        RecursionError,
        SyntaxError,
    ) as exc:
        raise ValueError(f"Повреждён контейнер V8: {exc}") from exc
    number = detect_format(files)
    if number not in FORMATS:
        raise FormatError(number)
    directory = decode(files["versions"])
    if (
        directory[0] != 1
        or len(directory) != 2 + 2 * directory[1]
        or set(directory[2::2]) != {"", *files}
        or decode(files["copyinfo"])[0] != 4
    ):
        raise ValueError("Некорректный каталог метаданных V8")
    key, root = module_entry(files)
    if key not in files:
        raise ValueError("В исходном файле нет модуля объекта")
    nested = unpack(files[key], compressed=False)
    if decode(nested["info"]) != [3, 1, 0, "", 0]:
        raise ValueError("Неподдерживаемый модуль объекта")
    nested["text"] = code.encode("utf-8-sig")
    files[key] = pack(nested, compress=False)
    files.pop("versions")
    files["versions"] = versions(files, UUID(str(root)))
    return pack(files), {"format": FORMATS[number], "module_key": key}
