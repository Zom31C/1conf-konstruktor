"""Сборка выгрузки XML и локальные проверки связей."""

import re
from pathlib import Path
from xml.etree import ElementTree as ET

from bsl_trans_form.syntax import Parser
from bsl_trans_form.verify import compare_xml
from bsl_trans_form.xmlio import VERSION as LAYOUT_DEFAULT
from bsl_trans_form.xmlio import read_form, serialize
from mxlbuilder import document_from_dict, read_bytes, write_document
from mxlbuilder.convert import convert
from mxlbuilder.validation import validate

from . import choices, pictures
from .layout import bsl_to_xml, xml_to_bsl
from .metadata import descriptor, encoded
from .project import Project, inside, load_json
from .skd import materialize, schema_info
from .versions import resolve_version, version_warning


def bsl(base, text, file):
    if file is None:
        return (text or "").lstrip("\ufeff")
    path = inside(base, file)
    if path.suffix.casefold() != ".bsl":
        raise ValueError(f"Ожидается исходник .bsl: {file}")
    return path.read_text(encoding="utf-8-sig")


def add_main(root, name, report=False):
    """Дополняем простые макеты из bsl-trans-form основным реквизитом обработки."""
    attrs = root.find("Attributes")
    if attrs is None:
        attrs = ET.Element("Attributes")
        index = next(
            (i for i, n in enumerate(root) if n.tag in ("Parameters", "Commands")), len(root)
        )
        root.insert(index, attrs)
    kind = "ExternalReportObject" if report else "ExternalDataProcessorObject"
    expected = f"cfg:{kind}.{name}"
    main = [a for a in attrs if a.findtext("MainAttribute") == "true"]
    if main:
        if len(main) != 1 or expected not in [
            t.text for t in main[0].findall("Type/*") if t.tag == "v8:Type"
        ]:
            raise ValueError(f"Основной реквизит должен иметь тип {expected}")
        return
    if any(a.get("name", "").casefold() == "объект" for a in attrs):
        raise ValueError("Укажите Объект.ОсновнойРеквизит = Истина в описании реквизита")
    number = max((int(a.get("id", "0")) for a in attrs), default=0) + 1
    attr = ET.SubElement(attrs, "Attribute", name="Объект", id=str(number))
    ET.SubElement(ET.SubElement(attr, "Type"), "v8:Type").text = expected
    ET.SubElement(attr, "MainAttribute").text = "true"


def text_at_picture(node, key):
    picture = node.find(key)
    return picture.findtext("xr:Ref") if picture is not None else None


def form_info(root):
    info = {
        "attributes": [node.get("name") for node in root.findall("Attributes/Attribute")],
        "commands": {
            node.get("name"): node.findtext("Action") for node in root.findall("Commands/Command")
        },
        "events": sorted((node.text or "") for node in root.iter("Event")),
        "fields": sorted(
            node.text
            for key in ("DataPath", "FooterDataPath")
            for node in root.iter(key)
            if node.text
        ),
        "buttons": sorted(node.text for node in root.iter("CommandName") if node.text),
    }

    for node in root.iter():
        if node.tag in ("Button", "Command"):
            pictures.describe(
                info, node.tag + "." + node.get("name", ""), text_at_picture(node, "Picture")
            )
        if node.find("HeaderPicture") is not None:
            pictures.describe(
                info,
                "HeaderPicture." + node.get("name", ""),
                text_at_picture(node, "HeaderPicture"),
            )
        if node.tag in choices.TAGS:
            choices.describe(
                info,
                node.get("name"),
                node.findtext("ListChoiceMode") == "true",
                len(node.findall("ChoiceList/*")),
            )
    return info


def check_links(root, info, module):
    procedures = {
        m.casefold()
        for m in re.findall(r"(?im)^[ \t]*(?:процедура|procedure)\s+(\w+)\s*\(", module)
    }
    commands = {key.casefold() for key in info["commands"]}
    for button in info["buttons"]:
        if (
            button.casefold().startswith("form.command.")
            and button.split(".")[-1].casefold() not in commands
        ):
            raise ValueError(f"Не найдена команда кнопки {button}")
    for key, action in info["commands"].items():
        if not action:
            raise ValueError(f"Для команды {key} не указано Действие")
    for action in [*info["commands"].values(), *info["events"]]:
        if action and action.casefold() not in procedures:
            raise ValueError(f"В модуле формы нет процедуры {action}")
    attrs = {a.get("name").casefold(): a for a in root.findall("Attributes/Attribute")}
    for path in info["fields"]:
        parts = path.casefold().split(".")
        if parts[0] not in attrs:
            raise ValueError(f"Не найден реквизит для пути к данным {path}")
        columns = attrs[parts[0]].findall("Columns/Column")
        if (
            columns
            and len(parts) > 1
            and parts[1] not in {c.get("name").casefold() for c in columns}
        ):
            raise ValueError(f"Не найдена колонка для пути к данным {path}")


def template_info(doc):
    return {
        "areas": sorted(a.name for a in doc.named_items),
        "parameters": sorted(doc.parameters(include_templates=True)),
        "detail_parameters": sorted(
            {
                cell.detail_parameter
                for row in doc.rows
                for _, cell in row.cells
                if cell.detail_parameter
            }
            | {drawing.detail_parameter for drawing in doc.drawings if drawing.detail_parameter}
        ),
    }


def layout_document(base, template, target, *, native=False):
    if template.source is not None:
        path = inside(base, template.source)
        if native and path.suffix.casefold() == ".mxl":
            raw = path.read_bytes()
            if raw.startswith(b"MOXCEL"):
                doc = read_bytes(raw)
                target.with_suffix(".mxl").write_bytes(raw)
                return doc
        if path.suffix.casefold() != ".json":
            if path.suffix.casefold() not in {
                ".mxl",
                ".xml",
                ".xlsx",
                ".xlsm",
                ".docx",
                ".md",
                ".markdown",
                ".html",
                ".htm",
            }:
                raise ValueError(f"Неизвестный формат макета {path.name}")
            convert(path, target, sheet=template.sheet, area_name=template.area)
            return read_bytes(target.read_bytes())
        spec = load_json(path)
    else:
        spec = template.document
    if not spec:
        raise ValueError("Пустое описание табличного документа")
    doc = document_from_dict(spec)
    write_document(doc, target)
    return read_bytes(target.read_bytes())


def project_forms(spec, base, only=None):
    """Сначала читаем заголовки всех форм, затем пишем согласованный комплект."""
    forms = {}
    versions = set()
    for form in spec.forms:
        if only is not None and form.name != only:
            # При извлечении элемента остальные формы могут быть незавершёнными.
            # Достаточно версии из заголовка без компиляции их разметки.
            if spec.xml_version == "auto":
                try:
                    code = bsl(base, form.layout, form.layout_file)
                    if "@data" in code:
                        _, (_, meta) = Parser(code).header()
                        versions.add(meta.get("header", {}).get("version"))
                except (OSError, ValueError, TypeError, AttributeError, IndexError, KeyError):
                    continue
            continue
        try:
            forms[form.name] = read_form(bsl_to_xml(bsl(base, form.layout, form.layout_file)))
        except (OSError, ValueError) as exc:
            raise ValueError(f"Форма {form.name}: {exc}") from exc
    # Для рукописной разметки библиотека подставляет свою версию по умолчанию.
    # Выгруженные отличия остаются в @data.header и задают версию всему проекту.
    versions.update(root.get("version") for root in forms.values())
    versions.difference_update((None, LAYOUT_DEFAULT))
    target = resolve_version(versions, spec.xml_version)
    for root in forms.values():
        root.set("version", target)
    return forms, target, version_warning(versions, target)


def render(spec: Project, base: Path, folder: Path, *, native=False):
    forms, target_version, warning = project_forms(spec, base)
    spec = spec.model_copy(update={"xml_version": target_version})
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{spec.name}.xml").write_bytes(descriptor(spec))
    obj = folder / spec.name
    default = spec.default_form or (spec.forms[0].name if spec.forms else "")
    result = {
        "name": spec.name,
        "default_form": default,
        "forms": {},
        "templates": {},
        "xml_version": target_version,
        "warnings": [warning] if warning else [],
    }
    if spec.kind == "erf":
        result["main_schema"] = spec.main_schema
    code = bsl(base, spec.object_module, spec.object_module_file)
    if code.strip():
        available = {t.name.casefold() for t in spec.templates}
        for key in re.findall(
            r'(?im)^[^/\n"]*?\b(?:ПолучитьМакет|GetTemplate)\s*\(\s*"(\w+)"\s*\)', code
        ):
            if key.casefold() not in available:
                result["warnings"].append(
                    f"В модуле объекта указан макет {key}, которого нет в проекте"
                )
        (obj / "Ext").mkdir(parents=True)
        (obj / "Ext/ObjectModule.bsl").write_bytes(encoded(code))
    for form in spec.forms:
        try:
            target = obj / "Forms" / form.name / "Ext"
            target.mkdir(parents=True)
            (obj / "Forms" / f"{form.name}.xml").write_bytes(descriptor(spec, "Form", form))
            root = forms[form.name]
            if form.name == default:
                add_main(root, spec.name, spec.kind == "erf")
            xml = serialize(root)
            compare_xml(xml, bsl_to_xml(xml_to_bsl(xml)))
            module = bsl(base, form.module, form.module_file)
            info = form_info(root)
            check_links(root, info, module)
            result["forms"][form.name] = info
            (target / "Form.xml").write_bytes(encoded(xml))
            if module.strip():
                (target / "Form").mkdir()
                (target / "Form/Module.bsl").write_bytes(encoded(module))
        except (OSError, ValueError) as exc:
            raise ValueError(f"Форма {form.name}: {exc}") from exc
    for template in spec.templates:
        try:
            target = obj / "Templates" / template.name / "Ext"
            target.mkdir(parents=True)
            (obj / "Templates" / f"{template.name}.xml").write_bytes(
                descriptor(spec, "Template", template)
            )
            if template.is_skd:
                schema = materialize(base, template)
                counts = schema.inspect()["counts"]
                if template.name == spec.main_schema and not counts["datasets"]:
                    raise ValueError("В основной схеме нет наборов данных")
                if not counts["variants"]:
                    # При чтении схемы без вариантов 1С добавляет пустой вариант сама.
                    schema.apply({"variants": [{"name": "Основной", "groups": [], "select": []}]})
                    result["warnings"].append(
                        f"{template.name}: добавлен стандартный вариант Основной"
                    )
                if schema.check():
                    result["warnings"].extend(f"{template.name}: {msg}" for msg in schema.check())
                (target / "Template.xml").write_bytes(schema.to_bytes())
                result["templates"][template.name] = schema_info(schema)
                continue
            doc = layout_document(base, template, target / "Template.xml", native=native)
            report = validate(doc)
            if not report["valid"]:
                raise ValueError(", ".join(report["errors"]))
            result["warnings"].extend(f"{template.name}: {w}" for w in report["warnings"])
            result["templates"][template.name] = template_info(doc)
        except Exception as exc:
            raise ValueError(f"Макет {template.name}: {exc}") from exc
    return result
