"""Сборка и контрольная выгрузка EPF и ERF в одноразовой базе 1С."""

import hashlib
import os
import subprocess
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from bsl_trans_form.native import resolve_ibcmd
from bsl_trans_form.xmlio import parse, read_form
from mxlbuilder import read_bytes
from skd_builder import Schema

from .render import form_info, template_info
from .skd import schema_info


def run(exe, work, *args):
    try:
        process = subprocess.run(
            [str(exe), *args],
            check=False,
            cwd=work,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=600,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except subprocess.TimeoutExpired as exc:
        raise ValueError(f"ibcmd {args[0]}: превышено время 600 с") from exc
    message = process.stdout.decode("utf-8-sig", errors="replace").strip()
    if process.returncode:
        raise ValueError(f"ibcmd {args[0]}, код {process.returncode}: {message[-3000:]}")
    return message


def fingerprint(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return {"size": path.stat().st_size, "sha256": digest.hexdigest()}


def archive_info(archive, sources=None):
    """Проверяем содержимое ZIP на месте. Пути из бинарника на диск не переносим."""
    roots = [n for n in archive.namelist() if "/" not in n and n.endswith(".xml")]
    if len(roots) != 1:
        raise ValueError("Не найден однозначный корневой XML внешней обработки")
    xml = parse(archive.read(roots[0]))
    obj = xml.find("ExternalDataProcessor")
    report = xml.find("ExternalReport")
    if obj is None:
        obj = report
    if obj is None:
        raise ValueError("Ожидается внешняя обработка или отчёт")
    name = obj.findtext("Properties/Name")
    default = obj.findtext("Properties/DefaultForm") or ""
    result = {
        "name": name,
        "default_form": default.rsplit(".", 1)[-1],
        "forms": {},
        "templates": {},
        "modules": [],
    }
    if report is not None:
        result["main_schema"] = (obj.findtext("Properties/MainDataCompositionSchema") or "").rsplit(
            ".", 1
        )[-1]
    paths = set(archive.namelist())
    for path in sorted(paths):
        if path.endswith(".bsl"):
            result["modules"].append(path)
    for form in obj.findall("ChildObjects/Form"):
        key = f"Forms/{form.text}/Ext/Form.xml"
        if key in paths:
            result["forms"][form.text] = form_info(read_form(archive.read(key)))
        else:
            result["forms"][form.text] = {"managed": False}
    for template in obj.findall("ChildObjects/Template"):
        key = f"Templates/{template.text}"
        kind = parse(archive.read(key + ".xml")).findtext("Template/Properties/TemplateType")
        if kind == "SpreadsheetDocument":
            result["templates"][template.text] = template_info(
                read_bytes(archive.read(key + "/Ext/Template.xml"))
            )
        elif kind == "DataCompositionSchema":
            result["templates"][template.text] = schema_info(
                Schema(archive.read(key + "/Ext/Template.xml"))
            )
        else:
            result["templates"][template.text] = {"type": kind}
    if sources:
        for path in sources.rglob("*.bsl"):
            key = path.relative_to(sources).as_posix()
            code = archive.read(key).decode("utf-8-sig").replace("\r\n", "\n")
            if code.rstrip() != path.read_text(encoding="utf-8-sig").rstrip():
                raise ValueError(f"После сборки изменился модуль {key}")
    return result


class Platform:
    def __init__(self, ibcmd=None, cf=None):
        self.ibcmd = ibcmd
        self.cf = Path(cf).resolve() if cf else None

    def executable(self):
        if self.cf and (self.cf.suffix.lower() != ".cf" or not self.cf.is_file()):
            raise ValueError(f"Ожидается существующий файл конфигурации .cf: {self.cf}")
        try:
            return resolve_ibcmd(self.ibcmd)
        except ValueError:
            # MCP-клиент может передать процессу только минимальное окружение Windows.
            if self.ibcmd or os.environ.get("IBCMD") or os.name != "nt":
                raise
            drive = Path(os.environ.get("SystemRoot", "C:/Windows")).anchor
            versions = {}
            for directory in ("Program Files", "Program Files (x86)"):
                for exe in (Path(drive) / directory / "1cv8").glob("*/bin/ibcmd.exe"):
                    parts = exe.parents[1].name.split(".")
                    if all(p.isdecimal() for p in parts) and exe.is_file():
                        versions.setdefault(tuple(map(int, parts)), exe)
            if not versions:
                raise
            return versions[max(versions)]

    def execute(self, work, epf, source_xml=None, expected=None):
        exe = self.executable()
        data = f"--data={work / 'data'}"
        options = [f"--load={self.cf}"] if self.cf else []
        run(exe, work, "infobase", "create", data, "--create-database", *options)
        if source_xml:
            run(exe, work, "config", "import", data, f"--out={epf}", str(source_xml))
            if not epf.is_file() or epf.stat().st_size == 0:
                raise ValueError(f"ibcmd не создал {epf.name}")
        dump = work / "dump.zip"
        run(
            exe,
            work,
            "config",
            "export",
            data,
            f"--file={epf}",
            "--threads=4",
            "--archive",
            str(dump),
        )
        try:
            with ZipFile(dump) as archive:
                result = archive_info(archive, source_xml.with_suffix("") if source_xml else None)
        except (BadZipFile, KeyError) as exc:
            raise ValueError(f"Ошибка контрольной выгрузки: {exc}") from exc
        if expected:
            if result.get("main_schema") != expected.get("main_schema"):
                raise ValueError("После сборки изменилась основная схема отчёта")
            for field in ("name", "default_form", "forms", "templates"):
                if result[field] != expected[field]:
                    raise ValueError(
                        f"После сборки изменилось {field}. Ожидалось {expected[field]}, получено {result[field]}"
                    )
            result["warnings"] = expected["warnings"]
        return {**result, **fingerprint(epf), "ibcmd": str(exe), "verified": True}
