"""Одинаковые операции для командной строки и инструментов MCP."""

import json
import os
import shutil
from importlib.metadata import version
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory

from bsl_trans_form.xmlio import read_form, serialize
from mxlbuilder import export_document, read_bytes, write_xml
from mxlbuilder.binary_mxl import write_binary
from skd_builder import Schema

from . import native
from .extract import Reader
from .layout import xml_to_bsl
from .metadata import encoded
from .platform import Platform, fingerprint, run
from .project import initialize, inside, load_project
from .render import render
from .unpack_project import export_project
from .versions import NATIVE_XML_VERSION, resolve_version, version_warning


def publish(binary, dest, force):
    # В Windows перенос из приватной папки сборки сохраняет её ACL. Создаём
    # файл прямо в выходном каталоге, чтобы он унаследовал права получателя.
    staged = None
    try:
        with NamedTemporaryFile(dir=dest.parent, prefix=".epf_", delete=False) as tmp:
            staged = Path(tmp.name)
            with binary.open("rb") as source:
                shutil.copyfileobj(source, tmp)
        if force:
            staged.replace(dest)
        elif os.name == "nt":
            staged.rename(dest)
        else:
            os.link(staged, dest)
    finally:
        if staged is not None:
            staged.unlink(missing_ok=True)


class Service:
    def __init__(self, root=None, ibcmd=None, cf=None, backend="auto"):
        self.root = Path(root).resolve() if root else None
        self.platform = Platform(ibcmd, cf)
        self.backend = backend

    def select(self, backend="auto"):
        if backend == "auto":
            backend = self.backend
        if backend not in ("auto", "native", "ibcmd"):
            raise ValueError(f"Неизвестный режим сборки {backend}")
        if self.backend != "auto" and backend != self.backend:
            raise ValueError(f"У сервера задан режим {self.backend}")
        if backend == "native":
            if self.platform.cf or self.platform.ibcmd:
                raise ValueError("Параметры --cf и --ibcmd требуют режима ibcmd")
            return backend
        if backend == "ibcmd" or self.platform.cf or self.platform.ibcmd or os.environ.get("IBCMD"):
            return "ibcmd"
        try:
            self.platform.executable()
        except (OSError, ValueError):
            return "native"
        return "ibcmd"

    def execute(self, backend, work, binary, source=None, *, auto_xml=False):
        if backend == "native":
            try:
                info = native.execute(binary, source)
            except native.FormatError as exc:
                raise self.format_error(exc) from exc
        else:
            info = self.platform.execute(work, binary, source, auto_xml=auto_xml)
        return {
            **info,
            **fingerprint(binary),
            "backend": backend,
            "verified": True,
            "platform_verified": backend == "ibcmd",
        }

    def path(self, value):
        return inside(self.root, value) if self.root else Path(value).resolve()

    def doctor(self):
        report = {
            "root": str(self.root or Path.cwd()),
            "packages": {
                package: version(package)
                for package in ("bsl-trans-form", "mxlbuilder", "mcp", "skd-1c-builder")
            },
        }
        try:
            report["backend"] = self.select()
            report["native_format"] = "8.3.26"
            report["native_xml_version"] = NATIVE_XML_VERSION
            if report["backend"] == "native":
                return {**report, "ready": True, "ibcmd": None}
            exe = self.platform.executable()
            report.update(
                ibcmd=str(exe),
                platform=run(exe, Path.cwd(), "--version"),
                cf=str(self.platform.cf) if self.platform.cf else None,
                ready=True,
            )
        except (OSError, ValueError) as exc:
            report.update(ready=False, error=str(exc))
        return report

    def init(self, folder, name, title=""):
        return initialize(self.path(folder), name, title)

    def _converted(self, part, output, key, value):
        result = {"name": part.name, "type": part.kind}
        if any(part.xml_versions):
            result["xml_version"] = resolve_version(part.xml_versions)
        if len(part.available) > 1:
            result["available"] = part.available
        if part.kind == "skd" and key == "bsl" and 'ОсноваСКД("' in value:
            result["requires_source"] = True
            result["warning"] = (
                "Для применения этого сценария нужна исходная СКД. Её можно сохранить через output с расширением .xml."
            )
        if not output:
            return {**result, key: value}
        dest = self.path(output)
        if dest.exists():
            raise FileExistsError(f"Укажите новый файл: {dest}")
        if key == "document":
            value = json.dumps(value, ensure_ascii=False, indent=2).encode("utf-8")
        elif isinstance(value, str):
            value = encoded(value)
        dest.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(prefix=".convert_", dir=dest.parent) as temp:
            staged = Path(temp) / "result"
            staged.write_bytes(value)
            publish(staged, dest, False)
        return {**result, "output": str(dest), "size": len(value)}

    def epf_to_project(self, source, folder="", backend="auto"):
        return export_project(self, source, folder, backend)

    def form_to_bsl(self, source, name="", output="", xml_version="auto"):
        if output and Path(output).suffix.lower() != ".bsl":
            raise ValueError("Для формы укажите выходной файл .bsl")
        part = Reader(self, "form", name).read(source)
        root = read_form(part.data)
        versions = (*part.xml_versions, root.get("version"))
        target = resolve_version(versions, xml_version)
        warning = version_warning(versions, target)
        if target != root.get("version"):
            root.set("version", target)
            part.data = serialize(root).encode()
        result = self._converted(part, output, "bsl", xml_to_bsl(part.data))
        result["xml_version"] = target
        if warning:
            result["warnings"] = [warning]
        return result

    def template_read(self, source, name="", output="", mode=""):
        ext = Path(output).suffix.lower() if output else ""
        if output and ext not in (".xml", ".mxl", ".json", ".bsl"):
            raise ValueError("Укажите .xml, .mxl, .json или .bsl")
        target = {".mxl": "mxl", ".json": "mxl", ".bsl": "skd"}.get(ext, "template")
        if target == "template" and mode:
            target = {"compact": "mxl", "semantic": "mxl", "brief": "skd", "custom": "skd"}.get(
                mode, target
            )
        part = Reader(self, target, name).read(source)
        if part.kind == "skd":
            schema = Schema(part.data)
            if ext == ".xml":
                return self._converted(part, output, "xml", schema.to_bytes())
            return self._converted(part, output, "bsl", schema.export_bsl(mode or "full"))
        return self._spreadsheet(part, output, mode or "compact")

    def _spreadsheet(self, part, output, mode):
        doc = read_bytes(part.data)
        ext = Path(output).suffix.lower() if output else ""
        if ext == ".mxl":
            value = part.data if part.data.startswith(b"MOXCEL") else write_binary(doc)
            return self._converted(part, output, "mxl", value)
        if ext == ".xml":
            value = write_xml(doc) if part.data.startswith(b"MOXCEL") else part.data
            return self._converted(part, output, "xml", value)
        return self._converted(part, output, "document", export_document(doc, mode))

    def mxl_to_json(self, source, name="", output="", mode="compact"):
        if output and Path(output).suffix.lower() != ".json":
            raise ValueError("Для MXL JSON укажите выходной файл .json")
        part = Reader(self, "mxl", name).read(source)
        return self._spreadsheet(part, output, mode)

    def schema_from(self, source, template=""):
        return Schema(Reader(self, "skd", template).read(source).data)

    def _project(self, project, xml_version):
        spec, base = load_project(project, self.root)
        if xml_version != "auto":
            spec = spec.model_copy(update={"xml_version": resolve_version((), xml_version)})
        return spec, base

    def check(self, project, backend="auto", xml_version="auto"):
        spec, base = self._project(project, xml_version)
        selected = self.select(backend)
        with TemporaryDirectory(prefix="epf_") as temp:
            result = render(spec, base, Path(temp), native=True)
            forms, templates = native.check_parts(Path(temp) / f"{spec.name}.xml")
            issues = forms + templates
            if issues and (backend == "native" or self.backend == "native"):
                raise ValueError("\n".join(issues))
            result["warnings"].extend(f"native: {issue}" for issue in issues)
            return {
                **result,
                "backend": selected,
                "checked": not (issues and selected == "native"),
                "native_forms_ok": not forms,
                "native_templates_ok": not templates,
                "native_xml_version": NATIVE_XML_VERSION,
                "native_issues": issues,
            }

    def sources(self, project, folder, xml_version="auto"):
        spec, base = self._project(project, xml_version)
        dest = self.path(folder)
        if dest.exists():
            raise FileExistsError(f"Укажите новый каталог: {dest}")
        with TemporaryDirectory(prefix="epf_") as temp:
            xml = Path(temp)
            result = render(spec, base, xml)
            shutil.copytree(xml, dest)
        return {**result, "xml": str(dest / f"{spec.name}.xml")}

    def build(self, project, output="", force=False, backend="auto", xml_version="auto"):
        spec, base = self._project(project, xml_version)
        suffix = "." + spec.kind
        dest = self.path(output or str(base / "out" / (spec.name + suffix)))
        if dest.suffix.lower() != suffix:
            raise ValueError(f"Выходной файл должен иметь расширение {suffix}")
        if dest.exists() and not force:
            raise FileExistsError(f"Файл уже существует: {dest}. Для замены укажите force")
        backend = self.select(backend)
        dest.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(prefix=".epf_", dir=dest.parent) as temp:
            work = Path(temp)
            xml = work / "xml"
            expected = render(spec, base, xml, native=backend == "native")
            binary = work / ("result" + suffix)
            result = self.execute(
                backend, work, binary, xml / f"{spec.name}.xml", auto_xml=spec.xml_version == "auto"
            )
            for field in ("name", "main_schema", "default_form", "forms", "templates"):
                if result.get(field) != expected.get(field):
                    raise ValueError(
                        f"После сборки изменилось {field}. Ожидалось {expected.get(field)}, получено {result.get(field)}"
                    )
            result["warnings"] = expected["warnings"]
            result["source_xml_version"] = expected["xml_version"]
            if backend == "native":
                if expected["xml_version"] != NATIVE_XML_VERSION:
                    result["warnings"].append(
                        f"Исходники XML {expected['xml_version']}. Двоичный формат 8.3.26, автономное чтение по умолчанию создаёт XML {NATIVE_XML_VERSION}."
                    )
            else:
                imported = result.get("import_xml_version", expected["xml_version"])
                if result.get("xml_version") != imported:
                    raise ValueError(
                        f"Импорт XML {imported}, контрольная выгрузка 1С {result.get('xml_version')}. Укажите совместимый ibcmd или xml_version=auto."
                    )
                if imported != expected["xml_version"]:
                    result["warnings"].append(
                        f"Исходники XML {expected['xml_version']}. Для установленной 1С временный комплект приведён к {imported}."
                    )
            publish(binary, dest, force)
        return {**result, spec.kind: str(dest)}

    def format_error(self, exc):
        try:
            exe = self.platform.executable()
            hint = f"Доступен ibcmd: {exe}. Повторите с backend=ibcmd."
        except (OSError, ValueError):
            hint = "ibcmd не найден. Установите 1С или задайте --ibcmd либо переменную IBCMD."
        return ValueError(f"{exc} {hint}")

    def patch_module(self, source, module, output="", force=False):
        epf = self.path(source)
        if not epf.is_file() or epf.suffix.lower() not in (".epf", ".erf"):
            raise ValueError(f"Укажите существующий файл .epf или .erf: {epf}")
        if module.rstrip().lower().endswith(".bsl"):
            path = self.path(module)
            if not path.is_file():
                raise ValueError(f"Файл модуля не найден: {path}")
            code = path.read_text("utf-8-sig")
        else:
            code = module
        dest = self.path(output) if output else epf.with_name(epf.stem + "_patched" + epf.suffix)
        if dest == epf:
            raise ValueError("Выходной файл должен отличаться от исходного")
        if dest.suffix.lower() != epf.suffix.lower():
            raise ValueError(f"Выходной файл должен иметь расширение {epf.suffix}")
        if dest.exists() and not force:
            raise FileExistsError(f"Файл уже существует: {dest}. Для замены укажите force")
        data = epf.read_bytes()
        try:
            binary, info = native.patch_module(data, code)
        except native.FormatError as exc:
            raise self.format_error(exc) from exc
        key = info["module_key"]
        before, after = native.unpack(data), native.unpack(binary)
        if set(before) != set(after):
            raise ValueError("После замены изменился состав записей контейнера")
        changed = {k for k in before if before[k] != after[k]}
        if changed - {key, "versions"}:
            raise ValueError(
                "После замены изменились метаданные: "
                + ", ".join(sorted(changed - {key, "versions"}))
            )
        nested = native.unpack(after[key], compressed=False)
        if nested["text"].decode("utf-8-sig") != code:
            raise ValueError("Модуль после записи не совпадает с новым")
        dest.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(prefix=".epf_", dir=dest.parent) as temp:
            staged = Path(temp) / ("result" + epf.suffix)
            staged.write_bytes(binary)
            publish(staged, dest, force)
        return {
            epf.suffix[1:].lower(): str(dest),
            "source": str(epf),
            "format": info["format"],
            "module": "Ext/ObjectModule.bsl",
            "module_verified": True,
            "metadata_verified": True,
            **fingerprint(dest),
        }

    def inspect(self, path, backend="auto"):
        epf = self.path(path)
        if not epf.is_file() or epf.suffix.lower() not in (".epf", ".erf"):
            raise ValueError(f"Укажите существующий файл .epf или .erf: {epf}")
        with TemporaryDirectory(prefix="epf_") as temp:
            result = self.execute(self.select(backend), Path(temp), epf)
        return {**result, epf.suffix[1:].lower(): str(epf)}
