"""Версия выгрузки XML не является номером двоичного формата EPF/ERF."""

import re
from typing import Annotated

from pydantic import Field

# Контрольная выгрузка 1С 8.3.26.1498. Атрибут version есть у Form и
# MetaDataObject, но не у содержимого табличного документа или схемы СКД.
NATIVE_XML_VERSION = "2.19"
VERSION_PATTERN = r"2\.(0|[1-9][0-9]{0,2})"
XmlVersion = Annotated[str, Field(pattern=rf"^(auto|{VERSION_PATTERN})$")]


def validate_version(value):
    if not isinstance(value, str) or not re.fullmatch(VERSION_PATTERN, value):
        raise ValueError(f"Недопустимая версия XML {value!r}. Укажите строку вида 2.20")
    return value


def resolve_version(versions, target="auto"):
    """Согласуем версии целиком для дерева. Сравнение 2.9 и 2.20 числовое."""
    if target != "auto":
        return validate_version(target)
    found = {validate_version(value) for value in versions if value is not None}
    return max(found, key=lambda v: int(v.split(".")[1]), default=NATIVE_XML_VERSION)


def version_warning(versions, target):
    other = sorted({v for v in versions if v and v != target})
    if other:
        return f"Исходный XML {', '.join(other)} приведён к версии {target}."
    return ""
