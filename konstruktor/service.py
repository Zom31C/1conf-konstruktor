"""Одинаковые операции для командной строки и инструментов MCP."""

import os
import shutil
from importlib.metadata import version
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory

from .platform import Platform, run
from .project import initialize, inside, load_project
from .render import render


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
    def __init__(self, root=None, ibcmd=None, cf=None):
        self.root = Path(root).resolve() if root else None
        self.platform = Platform(ibcmd, cf)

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

    def check(self, project):
        spec, base = load_project(project, self.root)
        with TemporaryDirectory(prefix="epf_") as temp:
            return {**render(spec, base, Path(temp)), "checked": True}

    def sources(self, project, folder):
        spec, base = load_project(project, self.root)
        dest = self.path(folder)
        if dest.exists():
            raise FileExistsError(f"Укажите новый каталог: {dest}")
        with TemporaryDirectory(prefix="epf_") as temp:
            xml = Path(temp)
            result = render(spec, base, xml)
            shutil.copytree(xml, dest)
        return {**result, "xml": str(dest / f"{spec.name}.xml")}

    def build(self, project, output="", force=False):
        spec, base = load_project(project, self.root)
        suffix = "." + spec.kind
        dest = self.path(output or str(base / "out" / (spec.name + suffix)))
        if dest.suffix.lower() != suffix:
            raise ValueError(f"Выходной файл должен иметь расширение {suffix}")
        if dest.exists() and not force:
            raise FileExistsError(f"Файл уже существует: {dest}. Для замены укажите force")
        dest.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(prefix=".epf_", dir=dest.parent) as temp:
            work = Path(temp)
            xml = work / "xml"
            expected = render(spec, base, xml)
            binary = work / ("result" + suffix)
            result = self.platform.execute(work, binary, xml / f"{spec.name}.xml", expected)
            publish(binary, dest, force)
        return {**result, spec.kind: str(dest)}

    def inspect(self, path):
        epf = self.path(path)
        if not epf.is_file() or epf.suffix.lower() not in (".epf", ".erf"):
            raise ValueError(f"Укажите существующий файл .epf или .erf: {epf}")
        with TemporaryDirectory(prefix="epf_") as temp:
            result = self.platform.execute(Path(temp), epf)
        return {**result, epf.suffix[1:].lower(): str(epf)}
