"""Метаданные внешней обработки в формате выгрузки Конфигуратора."""

from uuid import NAMESPACE_URL, uuid5

from lxml import etree as ET

from .versions import resolve_version

NS = {
    None: "http://v8.1c.ru/8.3/MDClasses",
    "xr": "http://v8.1c.ru/8.3/xcf/readable",
    "v8": "http://v8.1c.ru/8.1/data/core",
    "app": "http://v8.1c.ru/8.2/managed-application/core",
    "xsi": "http://www.w3.org/2001/XMLSchema-instance",
}
CLASS_ID = "c3831ec8-d8d5-4f93-8a22-f9bfae07327f"
REPORT_ID = "e41aff26-25cf-4bb6-b6c1-3f478a75f374"


def child(parent, tag, text=None, **attrs):
    if ":" in tag:
        prefix, local = tag.split(":")
        tag = ET.QName(NS[prefix], local)
    element = ET.SubElement(parent, tag, **attrs)
    element.text = text
    return element


def encoded(text):
    return text.replace("\r\n", "\n").replace("\n", "\r\n").encode("utf-8-sig")


def descriptor(spec, kind="ExternalDataProcessor", part=None):
    """UUID остаются прежними при изменении кода, синонимов и порядка объектов."""
    name = part.name if part else spec.name
    report = getattr(spec, "kind", "epf") == "erf"
    if report and not part:
        kind = "ExternalReport"
    namespace = uuid5(
        NAMESPACE_URL, "1conf-konstruktor/" + ("erf/" if report else "") + spec.name.casefold()
    )

    def uid(key):
        return str(uuid5(namespace, key.casefold()))

    xml = ET.Element("MetaDataObject", nsmap=NS, version=resolve_version((), spec.xml_version))
    obj = child(xml, kind, uuid=uid(kind + "/" + name))
    if kind in ("ExternalDataProcessor", "ExternalReport"):
        info = child(obj, "InternalInfo")
        ref = child(info, "xr:ContainedObject")
        child(ref, "xr:ClassId", REPORT_ID if report else CLASS_ID)
        child(ref, "xr:ObjectId", uid("object"))
        gen = child(info, "xr:GeneratedType", name=f"{kind}Object.{name}", category="Object")
        child(gen, "xr:TypeId", uid("type"))
        child(gen, "xr:ValueId", uid("value"))
    props = child(obj, "Properties")
    child(props, "Name", name)
    item = child(child(props, "Synonym"), "v8:item")
    child(item, "v8:lang", "ru")
    child(item, "v8:content", (part or spec).title or name)
    child(props, "Comment")
    if kind == "Form":
        child(props, "FormType", "Managed")
        child(props, "IncludeHelpInContents", "false")
        purpose = child(child(props, "UsePurposes"), "v8:Value", "PlatformApplication")
        purpose.set(ET.QName(NS["xsi"], "type"), "app:ApplicationUsePurpose")
        child(props, "ExtendedPresentation")
    elif kind == "Template":
        child(
            props,
            "TemplateType",
            "DataCompositionSchema" if getattr(part, "is_skd", False) else "SpreadsheetDocument",
        )
    else:
        default = spec.default_form or (spec.forms[0].name if spec.forms else "")
        child(props, "DefaultForm", f"{kind}.{name}.Form.{default}" if default else None)
        child(props, "AuxiliaryForm")
        if report:
            child(props, "MainDataCompositionSchema", f"{kind}.{name}.Template.{spec.main_schema}")
            for key in (
                "DefaultSettingsForm",
                "AuxiliarySettingsForm",
                "DefaultVariantForm",
                "VariantsStorage",
                "SettingsStorage",
            ):
                child(props, key)
        parts = child(obj, "ChildObjects")
        for form in spec.forms:
            child(parts, "Form", form.name)
        for template in spec.templates:
            child(parts, "Template", template.name)
    ET.indent(xml, space="\t")
    return encoded(
        '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(xml, encoding="unicode")
    )
