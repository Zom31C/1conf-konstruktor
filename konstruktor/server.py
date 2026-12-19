"""MCP stdio. Клиенту доступны только операции над проектами внутри --root."""

from mcp.server.fastmcp import FastMCP

from .project import Project, example
from .service import Service


def create_server(service: Service):
    server = FastMCP(
        "1conf-konstruktor",
        instructions=(
            "Создание внешних обработок 1С. Начните с epf_doctor и epf_example или epf_init. "
            "Проверьте проект через epf_check, затем вызовите epf_build. "
            "project — папка, путь к JSON или сам объект JSON. Пути ограничены рабочим каталогом. "
            "Сборка проверяет EPF обратной выгрузкой, код обработки не запускается."
        ),
        log_level="WARNING",
    )

    @server.tool()
    def epf_doctor() -> dict:
        """Показать рабочий каталог, версии библиотек и готовность утилиты ibcmd 1С."""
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
    def epf_build(project: str | dict, output: str = "", force: bool = False) -> dict:
        """Собрать и проверить .epf. output относительно --root, по умолчанию out/Имя.epf в проекте.
        force=true заменяет имеющийся .epf только после успешной проверки нового файла.
        """
        return service.build(project, output, force)

    @server.tool()
    def epf_inspect(path: str) -> dict:
        """Выгрузить состав .epf через ibcmd. Возвращает формы, макеты, области, параметры и SHA-256."""
        return service.inspect(path)

    return server
