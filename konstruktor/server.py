"""MCP stdio. Клиенту доступны только операции над проектами внутри --root."""

from pathlib import Path
from typing import Literal

from mcp.server.fastmcp import FastMCP
from skd_builder.mcp import register

from .project import Project, example, load_project
from .service import Service
from .versions import XmlVersion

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
            "В режиме auto при отсутствии 1С используется native. "
            "epf_patch_module заменяет модуль объекта в готовом EPF/ERF без 1С, сохраняя метаданные и версию формата. "
            "Код модулей не выполняется."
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
    def epf_check(
        project: str | dict, backend: Backend = "auto", xml_version: XmlVersion = "auto"
    ) -> dict:
        """Проверить проект без запуска 1С. backend=native сообщает все ошибки форм. В auto см. native_issues и warnings. Параметры расшифровки в detail_parameters."""
        return service.check(project, backend, xml_version)

    @server.tool()
    def epf_sources(project: str | dict, folder: str, xml_version: XmlVersion = "auto") -> dict:
        """Создать XML и BSL в новой папке без запуска 1С. xml_version берётся из разметки или задаётся строкой, например "2.20"."""
        return service.sources(project, folder, xml_version)

    @server.tool()
    def epf_to_project(source: str, folder: str = "", backend: Backend = "auto") -> dict:
        """Выгрузить EPF или ERF в новый проект с project.json, разметкой всех форм, модулями и макетами. Без folder создаёт <имя>_project."""
        return service.epf_to_project(source, folder, backend)

    @server.tool()
    def epf_patch_module(source: str, module: str, output: str = "", force: bool = False) -> dict:
        """Заменить модуль объекта в готовом EPF или ERF без 1С. Сохраняются UUID, формы, макеты и версия формата (8.3.26, 8.3.27). module — путь к .bsl внутри --root или текст BSL. Результат — отдельный файл; модуль и метаданные сверяются повторно."""
        return service.patch_module(source, module, output, force)

    @server.tool()
    def form_to_bsl(
        source: str | dict, name: str = "", output: str = "", xml_version: XmlVersion = "auto"
    ) -> dict:
        """Разметка формы в BSL из EPF, ERF, XML или проекта. Без name берёт основную. output сохраняет .bsl."""
        return service.form_to_bsl(source, name, output, xml_version)

    @server.tool()
    def template_read(source: str | dict, name: str = "", output: str = "", mode: str = "") -> dict:
        """Макет из EPF, ERF, XML, MXL или проекта. Автоматически MXL → JSON, СКД → BSL. output сохраняет .xml/.mxl/.json/.bsl."""
        return service.template_read(source, name, output, mode)

    @server.tool()
    def mxl_to_json(
        source: str | dict, name: str = "", output: str = "", mode: str = "compact"
    ) -> dict:
        """Табличный макет из любого источника в JSON. Режимы compact, full, semantic."""
        return service.mxl_to_json(source, name, output, mode)

    @server.tool()
    def epf_build(
        project: str | dict,
        output: str = "",
        force: bool = False,
        backend: Backend = "auto",
        xml_version: XmlVersion = "auto",
    ) -> dict:
        """Собрать и проверить .epf. output относительно --root, по умолчанию out/Имя.epf в проекте.
        Для сборки без 1С задайте backend=native. force=true заменяет файл после успешной проверки.
        """
        return service.build(project, output, force, backend, xml_version)

    @server.tool()
    def epf_inspect(path: str, backend: Backend = "auto") -> dict:
        """Прочитать формы, макеты, области, параметры и SHA-256. backend=native работает без 1С."""
        return service.inspect(path, backend)

    @server.tool()
    def erf_build(
        project: str | dict,
        output: str = "",
        force: bool = False,
        backend: Backend = "auto",
        xml_version: XmlVersion = "auto",
    ) -> dict:
        """Собрать внешний отчёт. Пример проекта — {"kind":"erf","name":"Продажи","templates":[{"name":"СКД","skd":{"query":"ВЫБРАТЬ 1 КАК Номер"}}]}."""
        spec, _ = load_project(project, service.root)
        if spec.kind != "erf":
            raise ValueError("Укажите kind=erf")
        return service.build(project, output, force, backend, xml_version)

    @server.tool()
    def erf_inspect(path: str, backend: Backend = "auto") -> dict:
        """Проверить состав .erf, основную схему, параметры и варианты."""
        return service.inspect(path, backend)

    register(server, service.root or Path.cwd())
    # Сохраняем сигнатуры инструментов библиотеки и расширяем источники чтения.
    for tool in ("skd_read", "skd_export_bsl", "skd_preview", "skd_validate", "skd_diff"):
        server.remove_tool(tool)

    @server.tool()
    def skd_preview(file: str, template: str = "") -> dict:
        """Структура вывода и группировки СКД из отчёта, обработки, XML или проекта."""
        return {"variants": service.schema_from(file, template).preview()}

    @server.tool()
    def skd_validate(file: str, template: str = "") -> dict:
        """Проверить СКД из отчёта, обработки, XML или проекта без исполнения запроса."""
        rows = service.schema_from(file, template).validate()
        return {"valid": not any(row["level"] == "error" for row in rows), "diagnostics": rows}

    @server.tool()
    def skd_diff(before: str, after: str, limit: int = 100) -> dict:
        """Сравнить основные схемы из любых двух источников, включая ERF и XML."""
        return service.schema_from(before).diff(service.schema_from(after), limit)

    @server.tool()
    def skd_read(
        file: str,
        section: str = "summary",
        name: str | None = None,
        dataset: str | None = None,
        variant: str | None = None,
        find: str | None = None,
        limit: int = 25,
        offset: int = 0,
        template: str = "",
    ) -> dict:
        """СКД из ERF, EPF, XML или проекта. Разделы parameters, settings, fields, query, extras, totals, variants, links."""
        return service.schema_from(file, template).inspect(
            section,
            name=name,
            dataset=dataset,
            variant=variant,
            find=find,
            limit=min(limit, 100),
            offset=offset,
        )

    @server.tool()
    def skd_export_bsl(file: str, mode: str = "brief", template: str = "") -> str:
        """СКД из ERF, EPF, XML или проекта в BSL. Режимы brief, custom, full."""
        return service.schema_from(file, template).export_bsl(mode)

    return server
