"""Восстановление редактируемого проекта из EPF или ERF за один вызов."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

from bsl_trans_form.verify import compare_xml
from bsl_trans_form.xmlio import parse
from mxlbuilder import document_from_dict, export_document, read_bytes, write_xml
from mxlbuilder.binary_mxl import write_binary

from . import native
from .container import LIMIT, unpack
from .extract import read_file
from .form_reader import form_xml
from .layout import bsl_to_xml, xml_to_bsl
from .metadata import encoded
from .platform import archive_info
from .project import Named, Project
from .schema_binary import read_schema


def json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def title(meta):
    names = meta[3]
    if not names[0]:
        return meta[2]
    translations = dict(zip(names[1::2], names[2::2], strict=True))
    return translations.get("ru", names[2])


def xml_title(node):
    items = node.findall("Properties/Synonym")
    translations = {
        item.findtext("v8:lang"): item.findtext("v8:content")
        for parent in items
        for item in parent.findall("v8:item")
    }
    return (
        translations.get("ru")
        or next(iter(translations.values()), None)
        or node.findtext("Properties/Name")
    )


def from_native(data, suffix):
    files = unpack(data)
    report, props, forms, templates = native.catalog(files, suffix)
    info, modules = native.describe(files, suffix)
    obj = props[3][1]
    result = Sources(info, report, title(obj), modules)
    root = native.decode(files["root"])[1]
    groups = native.decode(files[str(root)])[3][1][3:]
    if any(
        group[1] and group[0] not in (native.EPF_FORMS, native.ERF_FORMS, native.TEMPLATES)
        for group in groups
    ):
        result.warnings.append(
            "В исходнике есть дополнительные объекты метаданных. Проект переносит формы, модули и макеты."
        )
    if obj[4]:
        result.warnings.append("Комментарий объекта не входит в описание проекта.")
    obj_type = "ExternalReportObject" if report else "ExternalDataProcessorObject"
    for name, uid in forms.items():
        meta = native.decode(files[str(uid)])[1][1][1][1]
        record = native.decode(files[str(uid) + ".0"])
        xml = form_xml(record, f"cfg:{obj_type}.{obj[2]}", props[1])
        result.add_form(name, title(meta), xml)
    for name, (uid, kind) in templates.items():
        meta = native.decode(files[str(uid)])[1][2]
        raw = files[str(uid) + ".0"]
        if kind == 6:
            result.add_template(name, title(meta), read_schema(raw).to_bytes(), True)
        elif kind == 0:
            result.add_template(name, title(meta), raw, False)
        else:
            raise ValueError(f"Не поддерживается тип макета {name}: {kind}")
    return result


def from_archive(path):
    # Не распаковываем произвольные пути из архива, читаем только объявленные объекты.
    with ZipFile(path) as archive:
        entries = archive.infolist()
        if sum(f.file_size for f in entries) > LIMIT or len(entries) != len(
            set(archive.namelist())
        ):
            raise ValueError("Слишком большой архив или повтор имени при выгрузке 1С")
        info = archive_info(archive)
        main = next(n for n in archive.namelist() if "/" not in n and n.endswith(".xml"))
        obj = parse(archive.read(main))[0]
        modules = {key: archive.read(key).decode("utf-8-sig") for key in info["modules"]}
        result = Sources(info, obj.tag == "ExternalReport", xml_title(obj), modules)
        for group in obj.find("ChildObjects"):
            if group.tag not in ("Form", "Template"):
                result.warnings.append(f"Вне модели проекта: {group.tag} {group.text}")
        for name, form in info["forms"].items():
            if form.get("managed") is False:
                raise ValueError(f"Для обычной формы {name} нужна управляемая разметка")
            key = f"Forms/{name}"
            meta = parse(archive.read(key + ".xml"))[0]
            result.add_form(name, xml_title(meta), archive.read(key + "/Ext/Form.xml"))
        for name, template in info["templates"].items():
            key = f"Templates/{name}"
            meta = parse(archive.read(key + ".xml"))[0]
            kind = template.get("type")
            if kind not in (None, "DataCompositionSchema"):
                raise ValueError(f"Не поддерживается тип макета {name}: {kind}")
            result.add_template(
                name,
                xml_title(meta),
                archive.read(key + "/Ext/Template.xml"),
                kind == "DataCompositionSchema",
            )
        return result


class Sources:
    def __init__(self, info, report, caption, modules):
        self.info = info
        self.modules = modules
        self.files = {}
        self.warnings = []
        self.spec = {
            "name": info["name"],
            "title": caption,
            "kind": "erf" if report else "epf",
            "forms": [],
            "templates": [],
            "object_module_file": "ObjectModule.bsl",
        }
        if info["default_form"]:
            self.spec["default_form"] = info["default_form"]
        if report:
            self.spec["main_schema"] = info["main_schema"]
        if "xml_version" in info:
            self.spec["xml_version"] = info["xml_version"]
        self.files["ObjectModule.bsl"] = encoded(modules.pop("Ext/ObjectModule.bsl", ""))

    def add_form(self, name, caption, xml):
        Named(name=name)
        code = xml_to_bsl(xml)
        compare_xml(xml, bsl_to_xml(code))
        folder = f"Forms/{name}"
        layout = folder + "/Layout.bsl"
        module = folder + "/Module.bsl"
        self.files[layout] = encoded(code)
        self.files[module] = encoded(self.modules.pop(folder + "/Ext/Form/Module.bsl", ""))
        self.spec["forms"].append(
            {"name": name, "title": caption, "layout_file": layout, "module_file": module}
        )

    def add_template(self, name, caption, raw, skd):
        Named(name=name)
        base = f"Templates/{name}/Template"
        path = base + ".xml"
        if not skd:
            binary = raw.startswith(b"MOXCEL")
            if binary:
                path = base + ".mxl"
            # JSON удобнее править. При потере данных оставляем исходный макет.
            try:
                doc = read_bytes(raw)
                payload = json_bytes(export_document(doc, "full"))
                restored = document_from_dict(json.loads(payload))
                same = (
                    write_binary(restored) == raw
                    if binary
                    else write_xml(restored) == write_xml(doc)
                )
                if same:
                    raw, path = payload, base + ".json"
            except (TypeError, KeyError, ValueError, NotImplementedError):
                pass
            if not path.endswith(".json"):
                self.warnings.append(
                    f"Макет {name} сохранён в исходном формате {Path(path).suffix}"
                )
        self.files[path] = raw
        self.spec["templates"].append(
            {"name": name, "title": caption, "skd_source" if skd else "source": path}
        )

    def save(self, folder):
        Project.model_validate(self.spec)
        if self.modules:
            raise ValueError("В проект не помещаются модули: " + ", ".join(self.modules))
        self.files["project.json"] = json_bytes(self.spec)
        for key, data in self.files.items():
            dest = folder / key
            dest.parent.mkdir(parents=True, exist_ok=True)
            with dest.open("xb") as file:
                file.write(data)


def export_project(service, source, folder, backend):
    epf = service.path(source)
    if epf.suffix.lower() not in (".epf", ".erf") or not epf.is_file():
        raise ValueError("Укажите файл .epf или .erf")
    dest = service.path(folder) if folder else epf.with_name(epf.stem + "_project")
    if dest.exists():
        raise FileExistsError(f"Укажите новую папку проекта: {dest}")
    selected = service.select(backend)
    forced_platform = (
        backend == "ibcmd"
        or service.backend == "ibcmd"
        or service.platform.cf
        or service.platform.ibcmd
    )
    sources = None
    if not forced_platform:
        try:
            sources = from_native(read_file(epf), epf.suffix)
        except (
            ValueError,
            IndexError,
            TypeError,
            KeyError,
            AttributeError,
            RecursionError,
            SyntaxError,
        ) as exc:
            if selected == "native":
                raise ValueError(f"Не удалось восстановить проект автономно: {exc}") from exc
    if sources is None:
        with TemporaryDirectory(prefix="epf_import_") as work:
            _, archive = service.platform.export(Path(work), epf)
            try:
                sources = from_archive(archive)
            except (BadZipFile, KeyError) as exc:
                raise ValueError(f"Не удалось прочитать выгрузку 1С: {exc}") from exc
        used = "ibcmd"
    else:
        used = "native"
    dest.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".project_", dir=dest.parent) as temp:
        stage = Path(temp) / "project"
        sources.save(stage)
        # Ручные доработки могут требовать платформу. Оставляем агенту исходники и диагностику.
        try:
            check = service.check(stage)
        except ValueError as exc:
            check = {"checked": False, "warnings": [str(exc)]}
        if dest.exists():
            raise FileExistsError(f"Папка уже существует: {dest}")
        stage.rename(dest)
    return {
        "project": str(dest / "project.json"),
        "folder": str(dest),
        "backend": used,
        "kind": sources.spec["kind"],
        "name": sources.spec["name"],
        "forms": list(sources.info["forms"]),
        "templates": sources.info["templates"],
        "checked": check["checked"],
        "native_issues": check.get("native_issues", []),
        "warnings": sources.warnings + check["warnings"],
        "files": sorted(sources.files),
    }
