"""Единое описание проекта для файлов, CLI и MCP."""

import json
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .metadata import encoded
from .versions import XmlVersion

Name = Annotated[str, Field(pattern=r"^[a-zA-Zа-яА-ЯёЁ_][a-zA-Zа-яА-ЯёЁ0-9_]*$", max_length=80)]


def inside(root: Path, relative: str) -> Path:
    """Сначала разрешаем символьные ссылки и junction, потом проверяем границу."""
    candidate = root / relative
    if candidate.drive.casefold() != root.drive.casefold():
        raise ValueError(f"Путь за пределами рабочего каталога: {relative}")
    path = candidate.resolve()
    if not path.is_relative_to(root) or any(":" in p for p in path.relative_to(root).parts):
        raise ValueError(f"Путь за пределами рабочего каталога: {relative}")
    return path


def load_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except ValueError as exc:
        raise ValueError(f"{path.name}: {exc}") from exc


class Named(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    name: Name
    title: str = ""

    @model_validator(mode="after")
    def valid_name(self):
        if self.name.upper() in {"CON", "PRN", "AUX", "NUL"} or (
            len(self.name) == 4
            and self.name[:3].upper() in {"COM", "LPT"}
            and self.name[3].isdigit()
        ):
            raise ValueError(f"Зарезервированное имя Windows: {self.name}")
        return self


def variants(left, right, fields, required=True):
    if left is not None and right is not None or required and left is None and right is None:
        raise ValueError(f"Выберите один вариант: {fields}")


class Form(Named):
    layout: str | None = None
    layout_file: str | None = None
    module: str | None = None
    module_file: str | None = None

    @model_validator(mode="after")
    def variants(self):
        variants(self.layout, self.layout_file, "layout или layout_file")
        variants(self.module, self.module_file, "module или module_file", required=False)
        return self


class Template(Named):
    skd: dict | str | None = None
    skd_source: str | None = None
    source: str | None = None
    document: dict | None = None
    sheet: str | None = None
    area: Name | None = None

    @model_validator(mode="after")
    def variants(self):
        if sum(v is not None for v in (self.source, self.document, self.skd, self.skd_source)) != 1:
            raise ValueError("Выберите одно поле source, document, skd или skd_source")
        if (self.sheet or self.area) and Path(self.source or "").suffix.lower() not in (
            ".xlsx",
            ".xlsm",
        ):
            raise ValueError("sheet и area применимы только к Excel")
        return self

    @property
    def is_skd(self):
        return self.skd is not None or self.skd_source is not None


class Project(Named):
    kind: Literal["epf", "erf"] = "epf"
    xml_version: XmlVersion = Field(
        default="auto",
        description='Версия выгрузки XML, например "2.20". По умолчанию берётся из извлечённых форм.',
    )
    main_schema: Name | None = None
    forms: list[Form] = Field(default_factory=list)
    default_form: Name | None = None
    templates: list[Template] = Field(default_factory=list)
    object_module: str | None = None
    object_module_file: str | None = None

    @model_validator(mode="after")
    def consistent(self):
        variants(
            self.object_module,
            self.object_module_file,
            "object_module или object_module_file",
            required=False,
        )
        for group in (self.forms, self.templates):
            seen = set()
            for item in group:
                if item.name.casefold() in seen:
                    raise ValueError(f"Повтор имени: {item.name}")
                seen.add(item.name.casefold())
        if self.default_form and self.default_form not in [f.name for f in self.forms]:
            raise ValueError(f"Не найдена основная форма {self.default_form}")
        if self.kind == "epf":
            if not self.forms:
                raise ValueError("Для обработки требуется управляемая форма")
            if self.main_schema:
                raise ValueError("main_schema применяется только к отчётам")
        else:
            names = [t.name for t in self.templates if t.is_skd]
            if not self.main_schema and len(names) == 1:
                self.main_schema = names[0]
            if self.main_schema not in names:
                raise ValueError("Для отчёта укажите основной макет СКД main_schema")
        return self


def example(name="РасчетУслуг", title="Расчёт услуг"):
    Named(name=name, title=title)
    if "\n" in title or "\r" in title:
        raise ValueError("Заголовок примера должен занимать одну строку")
    folder = Path(__file__).parent / "starter"

    def read(file):
        return (folder / file).read_text(encoding="utf-8-sig")

    layout = read("Layout.bsl").replace("PROCESSOR_NAME", name)
    layout = layout.replace("DISPLAY_TITLE", (title or name).replace('"', '""'))
    return {
        "name": name,
        "title": title or name,
        "object_module": read("ObjectModule.bsl"),
        "forms": [
            {
                "name": "Форма",
                "title": title or name,
                "layout": layout,
                "module": read("Module.bsl"),
            }
        ],
        "templates": [{"name": "Расчет", "document": load_json(folder / "Template.json")}],
    }


def initialize(folder: Path, name: str, title: str):
    spec = example(name, title)
    form = spec["forms"][0]
    template = spec["templates"][0]
    folder.mkdir(parents=True, exist_ok=False)

    def write_json(filename, data):
        (folder / filename).write_text(
            json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )

    for item, key, file in [
        (spec, "object_module", "ObjectModule.bsl"),
        (form, "layout", "Layout.bsl"),
        (form, "module", "Module.bsl"),
    ]:
        (folder / file).write_bytes(encoded(item.pop(key)))
        item[key + "_file"] = file
    write_json("Template.json", template.pop("document"))
    template["source"] = "Template.json"
    write_json("project.json", spec)
    return {"project": str(folder / "project.json"), "name": name}


def load_project(project: str | dict, root: Path | None = None):
    if isinstance(project, dict):
        data, base = project, root or Path.cwd()
    else:
        path = inside(root, project) if root else Path(project).resolve()
        if path.is_dir():
            path = inside(path, "project.json")
        if path.suffix.lower() != ".json":
            raise ValueError("Укажите папку проекта или файл .json")
        data, base = load_json(path), path.parent
    return Project.model_validate(data), base
