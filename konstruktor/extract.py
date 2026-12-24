"""Один вход для отдельного файла, выгрузки XML, проекта или контейнера 1С."""

import json
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

from bsl_trans_form.xmlio import parse, serialize
from mxlbuilder import document_from_dict, write_xml
from mxlbuilder.convert import convert
from skd_builder import Schema

from . import native
from .container import LIMIT, unpack
from .form_reader import form_xml
from .layout import bsl_to_xml
from .project import Project
from .render import add_main, layout_document, project_forms
from .schema_binary import read_schema
from .skd import materialize

TITLES = {"form": "форма", "template": "макет", "mxl": "табличный макет", "skd": "схема СКД"}
TEMPLATE_TYPES = {"SpreadsheetDocument": "mxl", "DataCompositionSchema": "skd"}
OFFICE = {".xlsx", ".xlsm", ".docx", ".md", ".markdown", ".htm", ".html"}


class SelectionError(ValueError):
    """Источник прочитан, но в нём нет требуемого элемента."""


@dataclass
class Part:
    kind: str
    name: str
    data: bytes
    available: list[str]
    xml_versions: tuple[str | None, ...] = ()


def read_file(path):
    if not path.is_file():
        raise ValueError(f"Файл не найден: {path}")
    if path.stat().st_size > LIMIT:
        raise ValueError("Исходный файл превышает 256 МиБ")
    return path.read_bytes()


def checked_name(value):
    # Имена берутся в том числе из недоверенных XML и используются как сегмент пути.
    if not value or value in (".", "..") or any(c in value for c in "/\\:\0"):
        raise ValueError(f"Недопустимое имя элемента: {value!r}")
    return value


class Reader:
    def __init__(self, service, target, name=""):
        self.service = service
        self.target = target
        self.name = name.strip().replace("\\", "/").rsplit("/", 1)[-1].rsplit(".", 1)[-1]
        self.form = target == "form"
        self.group = "Forms" if self.form else "Templates"
        self.file = "Form.xml" if self.form else "Template.xml"

    def choose(self, entries, primary=""):
        # Выбираем основной элемент, а для списка сохраняем порядок метаданных.
        candidates = [
            k
            for k, kind in entries.items()
            if kind == self.target or (self.target == "template" and kind in ("mxl", "skd"))
        ]
        if not candidates:
            hint = " В отчёте со стандартной формой нет сохранённой разметки." if self.form else ""
            raise SelectionError(f"В источнике отсутствует {TITLES[self.target]}.{hint}")
        if self.name:
            matches = [k for k in candidates if k.casefold() == self.name.casefold()]
            if len(matches) != 1:
                raise SelectionError(
                    f"Не найдено однозначное совпадение для {self.name}. Доступны {', '.join(candidates)}"
                )
            return matches[0], candidates
        return primary if primary in candidates else candidates[0], candidates

    def single(self, kind, data, name=""):
        if kind != self.target and not (self.target == "template" and kind in ("skd", "mxl")):
            raise SelectionError(
                f"Получен объект «{TITLES[kind]}», требуется «{TITLES[self.target]}»"
            )
        if self.name and name and name.casefold() != self.name.casefold():
            raise SelectionError(f"В источнике найден только элемент {name}")
        return Part(kind, name or self.name, data, [name] if name else [])

    def binary(self, data):
        files = unpack(data)
        report, props, forms, templates = native.catalog(files)
        if self.form:
            main = next((k for k, v in forms.items() if v == props[4]), "")
            name, available = self.choose(dict.fromkeys(forms, "form"), main)
            obj = "ExternalReportObject" if report else "ExternalDataProcessorObject"
            raw = native.decode(files[str(forms[name]) + ".0"])
            xml = form_xml(raw, f"cfg:{obj}.{props[3][1][2]}", props[1])
            return Part("form", name, xml.encode(), available)
        main = next((k for k, (uid, _) in templates.items() if report and props[5] == uid), "")
        kinds = {k: {0: "mxl", 6: "skd"}.get(i) for k, (_, i) in templates.items()}
        name, available = self.choose(kinds, main)
        value = files[str(templates[name][0]) + ".0"]
        if kinds[name] == "skd":
            value = read_schema(value).to_bytes()
        return Part(kinds[name], name, value, available)

    def container(self, path, data):
        # В auto распознаём совместимый контейнер сами. Штатный экспорт нужен
        # только для неизвестной версии или свойств, требующих платформы.
        service = self.service
        if service.backend != "ibcmd" and not service.platform.cf and not service.platform.ibcmd:
            try:
                return self.binary(data)
            except SelectionError:
                raise
            except (
                ValueError,
                TypeError,
                IndexError,
                KeyError,
                AttributeError,
                SyntaxError,
                RecursionError,
            ) as exc:
                if service.select() == "native":
                    if isinstance(exc, native.FormatError):
                        raise service.format_error(exc) from exc
                    raise ValueError(f"Не удалось прочитать контейнер V8 автономно: {exc}") from exc
        elif service.backend == "native":
            service.select()
        with TemporaryDirectory(prefix="extract_") as folder:
            _, archive = service.platform.export(Path(folder), path)
            return self.archive(archive)

    def project(self, spec, base):
        project = Project.model_validate(spec)
        if self.form:
            forms = {f.name: f for f in project.forms}
            primary = project.default_form or next(iter(forms), "")
            name, available = self.choose(dict.fromkeys(forms, "form"), primary)
            layouts, _, _ = project_forms(project, base, only=name)
            root = layouts[name]
            if name == primary:
                add_main(root, project.name, project.kind == "erf")
            return Part("form", name, serialize(root).encode(), available)
        templates = {t.name: t for t in project.templates}
        kinds = {k: "skd" if t.is_skd else "mxl" for k, t in templates.items()}
        name, available = self.choose(kinds, project.main_schema)
        t = templates[name]
        if t.is_skd:
            value = materialize(base, t).to_bytes()
        else:
            with TemporaryDirectory(prefix="template_") as temp:
                path = Path(temp) / "Template.xml"
                layout_document(base, t, path)
                value = path.read_bytes()
        _, version, _ = project_forms(project, base, only="")
        return Part(kinds[name], name, value, available, (version,))

    def dump(self, names, primary, get, version=None):
        kinds = {}
        versions = {}
        for key in names:
            key = checked_name(key)
            if key in kinds:
                raise SelectionError(f"Повтор имени в выгрузке: {key}")
            if self.form:
                kinds[key] = "form"
            else:
                meta = get(f"Templates/{key}.xml", True)
                if meta is not None:
                    descriptor = parse(meta)
                    versions[key] = descriptor.get("version")
                    tag = descriptor.findtext("Template/Properties/TemplateType")
                    kinds[key] = TEMPLATE_TYPES.get(tag)
                else:
                    kinds[key] = xml_kind(get(f"Templates/{key}/Ext/Template.xml"))
        key, available = self.choose(kinds, primary)
        value = get(f"{self.group}/{key}/Ext/{self.file}")
        kind = xml_kind(value)
        if kind != kinds[key]:
            raise ValueError(f"Содержимое {key} не совпадает с описанием")
        if self.form:
            meta = get(f"Forms/{key}.xml", True)
            if meta is not None:
                versions[key] = parse(meta).get("version")
        return Part(kind, key, value, available, (version, versions.get(key)))

    def metadata(self, root, get):
        obj = root[0]
        if obj.tag not in ("ExternalDataProcessor", "ExternalReport", "DataProcessor", "Report"):
            raise ValueError(f"Неподдерживаемый тип метаданных {obj.tag}")
        key = "DefaultForm" if self.form else "MainDataCompositionSchema"
        primary = (obj.findtext("Properties/" + key) or "").split(".")[-1]
        names = [n.text for n in obj.findall("ChildObjects/" + self.group[:-1])]
        return self.dump(names, primary, get, root.get("version"))

    def archive(self, source):
        try:
            with ZipFile(source) as archive:
                files = {x.filename: x for x in archive.infolist() if not x.is_dir()}
                if sum(x.file_size for x in files.values()) > LIMIT:
                    raise ValueError("Размер данных в ZIP превышает 256 МиБ")

                def get(key, optional=False):
                    if key not in files:
                        if optional:
                            return None
                        raise ValueError(f"В архиве отсутствует {key}")
                    return archive.read(files[key])

                roots = [k for k in files if "/" not in k and k.lower().endswith(".xml")]
                if len(roots) == 1:
                    root = parse(get(roots[0]))
                    if root.tag == "MetaDataObject" and len(root):
                        prefix = roots[0][:-4] + "/"
                        if any(k.startswith(prefix + self.group + "/") for k in files):
                            return self.metadata(
                                root, lambda k, optional=False: get(prefix + k, optional)
                            )
                        return self.metadata(root, get)
                keys = [
                    Path(k).parts[-3]
                    for k in files
                    if k.startswith(self.group + "/")
                    and k.endswith("/Ext/" + self.file)
                    and len(Path(k).parts) == 4
                ]
                return self.dump(keys, "", get)
        except (BadZipFile, RuntimeError, NotImplementedError) as exc:
            raise ValueError(f"Ошибка чтения ZIP: {exc}") from exc

    def disk(self, folder):
        def get(key, optional=False):
            path = self.service.path(folder / key)
            if optional and not path.exists():
                return None
            return read_file(path)

        return get

    def directory(self, path):
        resolve = self.service.path
        for relative in ("project.json", "Ext/" + self.file, self.file):
            file = resolve(path / relative)
            if file.is_file():
                return self.read(file)
        if path.name == self.group and path != self.service.root:
            path = resolve(path.parent)
        sub = resolve(path / self.group)
        if sub.is_dir():
            meta = path.with_suffix(".xml") if path != self.service.root and path.name else None
            if meta and resolve(meta).is_file():
                return self.read(meta)
            names = sorted(
                p.name
                for p in sub.iterdir()
                if p.is_dir() and resolve(p / "Ext" / self.file).is_file()
            )
            return self.dump(names, "", self.disk(path))
        entries = [file for file in path.glob("*.xml") if resolve(file.with_suffix("")).is_dir()]
        if len(entries) == 1:
            return self.read(entries[0])
        raise ValueError("Укажите файл или папку одного проекта, формы, макета или выгрузки 1С")

    def xml(self, data, path=None):
        root = parse(data)
        if root.tag == "MetaDataObject" and len(root):
            if path is None:
                raise ValueError(
                    "Для описания метаданных нужен путь к XML с соседней папкой выгрузки"
                )
            obj = root[0]
            folder = path.with_suffix("")
            if obj.tag in ("Form", "Template"):
                name = obj.findtext("Properties/Name") or path.stem
                value = self.disk(folder)(f"Ext/{obj.tag}.xml")
                part = self.single(xml_kind(value), value, name)
                part.xml_versions = (root.get("version"),)
                return part
            return self.metadata(root, self.disk(folder))
        name = ""
        if path:
            name = path.parent.parent.name if path.parent.name == "Ext" else path.stem
            if path.name.casefold() == self.file.casefold() and path.parent.name != "Ext":
                name = ""
        return self.single(xml_kind(data, root), data, name)

    def json(self, spec, path=None):
        if "forms" in spec or "templates" in spec or ("kind" in spec and "name" in spec):
            return self.project(spec, path.parent if path else self.service.root or Path.cwd())
        name = path.stem if path else ""
        if "query" in spec or "datasets" in spec or self.target == "skd":
            return self.single("skd", Schema().apply(spec).to_bytes(), name)
        return self.single("mxl", write_xml(document_from_dict(spec)), name)

    def read(self, source):
        path = None
        if isinstance(source, dict):
            return self.json(source)
        if isinstance(source, str) and source.lstrip("\ufeff \r\n\t").startswith(("<", "{")):
            data = source.lstrip("\ufeff \r\n\t").encode()
        else:
            if not source:
                raise ValueError("Укажите источник")
            path = self.service.path(source)
            if path.is_dir():
                return self.directory(path)
            data = read_file(path)
        suffix = path.suffix.lower() if path else ""
        if data.startswith(b"MOXCEL"):
            return self.single("mxl", data, path.stem)
        if data[4:8] == b"\x00\x02\x00\x00" and data[16:18] == b"\r\n":
            return self.container(path, data)
        if suffix in OFFICE and not self.form:
            with TemporaryDirectory(prefix="mxl_") as folder:
                doc = convert(path, Path(folder) / "Template.xml")
                return self.single("mxl", write_xml(doc), path.stem)
        if data.startswith(b"PK"):
            return self.archive(BytesIO(data))
        if data.removeprefix(b"\xef\xbb\xbf").lstrip().startswith(b"{"):
            return self.json(json.loads(data), path)
        if suffix == ".bsl":
            code = data.decode("utf-8-sig")
            if self.form:
                return self.single("form", bsl_to_xml(code).encode(), path.stem)
            return self.single("skd", Schema().apply(code).to_bytes(), path.stem)
        return self.xml(data, path)


def xml_kind(data, root=None):
    if root is None:
        root = parse(data)
    kind = {"Form": "form", "document": "mxl", "DataCompositionSchema": "skd"}.get(root.tag)
    if kind is None:
        raise ValueError(f"Неизвестный вид XML: {root.tag}")
    return kind
