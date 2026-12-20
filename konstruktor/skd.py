"""Чтение и подготовка макетов отчётов. Файлы доступны только внутри проекта."""

import hashlib
import json

from skd_builder import Schema

from .project import inside, load_json


def materialize(base, template):
    spec = template.skd
    if template.skd_source is not None:
        path = inside(base, template.skd_source)
        suffix = path.suffix.lower()
        if suffix == ".xml":
            return Schema.load(path)
        if suffix == ".json":
            spec = load_json(path)
        elif suffix == ".bsl":
            spec = path.read_text("utf-8-sig")
        else:
            raise ValueError("Для skd_source нужен .xml, .json или .bsl")
    if not spec:
        raise ValueError("Пустое описание схемы")
    return Schema().apply(spec)


def schema_info(schema):
    # Сравниваем значения и структуру после нормализации XML платформой.
    sections = {}
    for section in (
        "datasets",
        "fields",
        "query",
        "parameters",
        "calculated",
        "totals",
        "links",
        "settings",
    ):
        sections[section] = schema.inspect(section, limit=1_000_000)["items"]
    payload = json.dumps(sections, ensure_ascii=False, sort_keys=True)
    return {
        "type": "DataCompositionSchema",
        "counts": schema.inspect()["counts"],
        "parameters": [x["name"] for x in sections["parameters"]],
        "variants": [x["name"] for x in sections["settings"]],
        "content_sha256": hashlib.sha256(payload.encode()).hexdigest(),
    }
