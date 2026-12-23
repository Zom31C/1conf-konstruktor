"""Сборка и контрольная выгрузка EPF и ERF в одноразовой базе 1С."""

import hashlib
import os
import subprocess
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from bsl_trans_form.native import resolve_ibcmd
from bsl_trans_form.xmlio import parse, read_form, serialize
from mxlbuilder import read_bytes
from skd_builder import Schema

from .metadata import encoded
from .render import form_info, template_info
from .skd import schema_info
from .versions import NATIVE_XML_VERSION, validate_version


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
    xml_version = validate_version(xml.get("version"))

    def check_version(path, node):
        if node.get("version") != xml_version:
            raise ValueError(
                f"Выгрузка 1С содержит разные версии XML: {roots[0]} — {xml_version}, {path} — {node.get('version')}"
            )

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
        "xml_version": xml_version,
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
        descriptor = f"Forms/{form.text}.xml"
        if descriptor in paths:
            check_version(descriptor, parse(archive.read(descriptor)))
        key = f"Forms/{form.text}/Ext/Form.xml"
        if key in paths:
            layout = read_form(archive.read(key))
            check_version(key, layout)
            result["forms"][form.text] = form_info(layout)
        else:
            result["forms"][form.text] = {"managed": False}
    for template in obj.findall("ChildObjects/Template"):
        key = f"Templates/{template.text}"
        descriptor = parse(archive.read(key + ".xml"))
        check_version(key + ".xml", descriptor)
        kind = descriptor.findtext("Template/Properties/TemplateType")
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


def export_file(exe, work, data, epf, dump):
    run(exe, work, "config", "export", data, f"--file={epf}", "--threads=4", "--archive", str(dump))


def probe_version(exe, work, data):
    # Для другой платформы определяем версию по выгрузке маленькой обработки
    # в уже созданной временной базе. Конфигурацию пользователя не выгружаем.
    from .native import assemble
    from .project import Project
    from .render import render

    folder = work / "probe"
    spec = Project(
        name="ПроверкаВерсии",
        forms=[{"name": "Форма", "layout": "Процедура Разметка(Ф) Экспорт\nКонецПроцедуры"}],
    )
    render(spec, work, folder)
    probe = work / "probe.epf"
    probe.write_bytes(assemble(folder / f"{spec.name}.xml"))
    dump = work / "probe.zip"
    export_file(exe, work, data, probe, dump)
    with ZipFile(dump) as archive:
        return archive_info(archive)["xml_version"]


def align_xml(source, version):
    """Только временное дерево импорта. Файлы макетов имеют самостоятельный формат."""
    folder = source.with_suffix("")
    for path in (
        source,
        *folder.glob("Forms/*.xml"),
        *folder.glob("Templates/*.xml"),
        *folder.glob("Forms/*/Ext/Form.xml"),
    ):
        root = parse(path.read_bytes())
        if root.tag not in ("Form", "MetaDataObject"):
            raise ValueError(f"Неизвестный тип XML {path.name}")
        root.set("version", version)
        path.write_bytes(encoded(serialize(root)))


class Platform:
    def __init__(self, ibcmd=None, cf=None):
        self.ibcmd = ibcmd
        self._versions = {"8.3.26.1498": NATIVE_XML_VERSION}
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

    def export(self, work, epf, source_xml=None, *, auto_xml=False):
        exe = self.executable()
        data = f"--data={work / 'data'}"
        options = [f"--load={self.cf}"] if self.cf else []
        run(exe, work, "infobase", "create", data, "--create-database", *options)
        if source_xml:
            if auto_xml:
                release = run(exe, work, "--version").strip()
                if release not in self._versions:
                    self._versions[release] = probe_version(exe, work, data)
                target = self._versions[release]
                if parse(source_xml.read_bytes()).get("version") != target:
                    if source_xml.parent != work / "xml":
                        raise ValueError(
                            "Для автоматического изменения версии нужна временная выгрузка"
                        )
                    align_xml(source_xml, target)
            run(exe, work, "config", "import", data, f"--out={epf}", str(source_xml))
            if not epf.is_file() or epf.stat().st_size == 0:
                raise ValueError(f"ibcmd не создал {epf.name}")
        dump = work / "dump.zip"
        export_file(exe, work, data, epf, dump)
        return exe, dump

    def execute(self, work, epf, source_xml=None, *, auto_xml=False):
        exe, dump = self.export(work, epf, source_xml, auto_xml=auto_xml)
        try:
            with ZipFile(dump) as archive:
                result = archive_info(archive, source_xml.with_suffix("") if source_xml else None)
        except (BadZipFile, KeyError) as exc:
            raise ValueError(f"Ошибка контрольной выгрузки: {exc}") from exc
        if source_xml:
            result["import_xml_version"] = parse(source_xml.read_bytes()).get("version")
        return {**result, "ibcmd": str(exe)}
