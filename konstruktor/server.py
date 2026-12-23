"""MCP stdio. Клиенту доступны только операции над проектами внутри --root."""

from pathlib import Path
from typing import Literal

from mcp.server.fastmcp import FastMCP
from skd_builder.mcp import register

from .project import Project, example, load_project
from .service import Service

Backend = Literal["auto", "native", "ibcmd"]


def create_server(service: Service):
    server = FastMCP(
        "1conf-konstruktor",
        instructions=(
            "Создание внешних обработок 1С. Начните с epf_doctor и epf_example или epf_init. "
            "Для отчёта задайте kind=erf и макет skd или skd_source. Для работы со схемой есть skd_help. "
            "Проверьте проект через epf_check, затем вызовите epf_build или erf_build. "
            "project — папка, путь к JSON или сам объект JSON. Пути ограничены рабочим каталогом. "
            "backend=native собирает и читает EPF и ERF без 1С, ibcmd проверяет выгрузкой платформы. "
            "В режиме auto при отсутствии 1С используется native. Код модулей не выполняется."
        ),
        log_level="WARNING",
    )

    @server.tool()
    def epf_doctor() -> dict:
        """Показать рабочий каталог, версии библиотек и выбранный режим сборки."""
        return service.doctor()

    @server.tool()
    def epf_schema() -> dict:
        """Получить JSON Schema проекта. Поля *_file и source задаются относительно проекта."""
        return Project.model_json_schema()

    @server.tool()
    def epf_example(name: str = "РасчетУслуг", title: str = "") -> dict:
        """Вернуть редактируемый проект целиком, с BSL и макетом. Его можно передать как project."""
        return example(name, title or ("Расчёт услуг" if name == "РасчетУслуг" else name))

    @server.tool()
    def epf_init(folder: str, name: str, title: str = "") -> dict:
        """Создать новую папку с project.json, описанием формы, двумя модулями и макетом."""
        return service.init(folder, name, title)

    @server.tool()
    def epf_check(project: str | dict) -> dict:
        """Проверить форму, привязки, обработчики и макеты без запуска платформы."""
        return service.check(project)

    @server.tool()
    def epf_sources(project: str | dict, folder: str) -> dict:
        """Создать комплект XML и BSL в новой папке folder без запуска 1С."""
        return service.sources(project, folder)

    @server.tool()
    def epf_build(
        project: str | dict, output: str = "", force: bool = False, backend: Backend = "auto"
    ) -> dict:
        """Собрать и проверить .epf. output относительно --root, по умолчанию out/Имя.epf в проекте.
        Для сборки без 1С задайте backend=native. force=true заменяет файл после успешной проверки.
        """
        return service.build(project, output, force, backend)

    @server.tool()
    def epf_inspect(path: str, backend: Backend = "auto") -> dict:
        """Прочитать формы, макеты, области, параметры и SHA-256. backend=native работает без 1С."""
        return service.inspect(path, backend)

    @server.tool()
    def erf_build(
        project: str | dict, output: str = "", force: bool = False, backend: Backend = "auto"
    ) -> dict:
        """Собрать внешний отчёт. Пример проекта — {"kind":"erf","name":"Продажи","templates":[{"name":"СКД","skd":{"query":"ВЫБРАТЬ 1 КАК Номер"}}]}."""
        spec, _ = load_project(project, service.root)
        if spec.kind != "erf":
            raise ValueError("Укажите kind=erf")
        return service.build(project, output, force, backend)

    @server.tool()
    def erf_inspect(path: str, backend: Backend = "auto") -> dict:
        """Проверить состав .erf, основную схему, параметры и варианты."""
        return service.inspect(path, backend)

    register(server, service.root or Path.cwd())
    return server
