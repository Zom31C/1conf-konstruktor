"""Консоль выдаёт результаты в JSON, ошибки — в stderr."""

import argparse
import json
import sys
from pathlib import Path

from .clients import config
from .project import Project, example
from .service import Service


def parser():
    cli = argparse.ArgumentParser(
        prog="1conf-konstruktor", description="Конструктор внешних обработок и отчётов 1С"
    )
    commands = cli.add_subparsers(dest="action", required=True)

    def mode(cmd):
        options = cmd.add_mutually_exclusive_group()
        options.add_argument(
            "--backend",
            choices=("auto", "native", "ibcmd"),
            default="auto",
            help="native работает без платформы 1С, auto использует ibcmd при наличии",
        )
        options.add_argument(
            "--native",
            action="store_const",
            const="native",
            dest="backend",
            help="сокращение для --backend native",
        )

    def xml_target(cmd):
        cmd.add_argument(
            "--xml-version",
            default="auto",
            help="версия XML, например 2.20. По умолчанию определяется автоматически",
        )

    def platform_command(name, help):
        cmd = commands.add_parser(name, help=help)
        mode(cmd)
        cmd.add_argument("--ibcmd", help="путь к утилите ibcmd платформы 1С")
        cmd.add_argument("--cf", help="файл .cf для загрузки в одноразовую базу")
        return cmd

    platform_command("doctor", "проверить окружение и наличие 1С")
    unpack = platform_command("epf_to_project", "выгрузить EPF или ERF в новый проект")
    unpack.add_argument("source", help="файл .epf или .erf")
    unpack.add_argument(
        "folder", nargs="?", default="", help="новая папка, по умолчанию <имя>_project"
    )
    for action, description in (
        ("form_to_bsl", "извлечь управляемую форму в BSL"),
        ("template_read", "извлечь макет в JSON, BSL, XML или MXL"),
        ("mxl_to_json", "извлечь табличный макет в JSON"),
    ):
        cmd = platform_command(action, description)
        cmd.add_argument(
            "source",
            help="EPF, ERF, XML, макет, проект, каталог выгрузки или - для XML/JSON из stdin",
        )
        cmd.add_argument(
            "--name",
            "--form" if action == "form_to_bsl" else "--template",
            default="",
            help="имя элемента, по умолчанию основной",
        )
        cmd.add_argument(
            "-o", "--output", default="", help="сохранить в новый файл вместо вывода содержимого"
        )
        if action == "form_to_bsl":
            xml_target(cmd)
        else:
            cmd.add_argument(
                "--mode",
                default="compact" if action == "mxl_to_json" else "",
                help="MXL: compact, full, semantic. СКД: full, brief, custom",
            )
    client = commands.add_parser("config", help="показать настройки MCP для клиента")
    client.add_argument("client", choices=("codex", "claude", "opencode", "opencode-v1", "json"))
    client.add_argument("--root", type=Path, default=Path.cwd())
    mode(client)
    commands.add_parser("schema", help="вывести JSON Schema проекта")
    for action, description in (
        ("init", "создать проект"),
        ("example", "вывести готовый проект в JSON"),
    ):
        cmd = commands.add_parser(action, help=description)
        if action == "init":
            cmd.add_argument("folder", help="новая папка для исходников")
        cmd.add_argument("--name", default="РасчетУслуг")
        cmd.add_argument("--title", default=None)
    check = commands.add_parser("check", help="проверить проект локально без 1С")
    mode(check)
    sources = commands.add_parser("sources", help="записать комплект XML для Конфигуратора")
    build = platform_command("build", "собрать EPF или ERF и проверить чтением результата")
    for cmd in (check, sources, build):
        xml_target(cmd)
        cmd.add_argument("project", help="папка проекта, JSON-файл или - для JSON из stdin")
    sources.add_argument("folder", help="новый каталог XML")
    build.add_argument("-o", "--output", default="", help="по умолчанию out/<Имя>.epf или .erf")
    build.add_argument(
        "--force", action="store_true", help="заменить существующий файл после проверки"
    )
    platform_command("inspect", "показать состав готовой обработки или отчёта").add_argument("path")
    patch = commands.add_parser(
        "patch_module", help="заменить модуль объекта в готовом EPF или ERF без 1С"
    )
    patch.add_argument("source", help="файл .epf или .erf")
    patch.add_argument("module", help="файл .bsl или - для текста модуля из stdin")
    patch.add_argument(
        "-o", "--output", default="", help="по умолчанию <имя>_patched.epf рядом с исходным"
    )
    patch.add_argument(
        "--force", action="store_true", help="заменить существующий выходной файл"
    )
    serve = platform_command("serve", "запустить сервер MCP stdio")
    serve.add_argument("--root", type=Path, default=Path.cwd(), help="рабочая папка MCP")
    return cli


def main():
    args = vars(parser().parse_args())
    action = args.pop("action")
    if action == "config":
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8")
        print(config(**args))
        return 0
    service = Service(
        args.pop("root", None),
        args.pop("ibcmd", None),
        args.pop("cf", None),
        args.pop("backend", "auto"),
    )
    if action == "serve":
        from .server import create_server

        create_server(service).run(transport="stdio")
        return 0
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    try:
        if args.get("source") == "-":
            args["source"] = sys.stdin.buffer.read().decode("utf-8-sig")
            if not args["source"].lstrip().startswith(("<", "{")):
                raise ValueError("Из stdin ожидается XML или JSON")
        if args.get("project") == "-":
            args["project"] = json.loads(sys.stdin.buffer.read().decode("utf-8-sig"))
            if not isinstance(args["project"], dict):
                raise ValueError("Ожидается JSON-объект проекта")
        if args.get("module") == "-":
            args["module"] = sys.stdin.buffer.read().decode("utf-8-sig")
        if action in ("example", "init") and args["title"] is None:
            args["title"] = "Расчёт услуг" if args["name"] == "РасчетУслуг" else args["name"]
        if action == "example":
            result = example(**args)
        elif action == "schema":
            result = Project.model_json_schema()
        else:
            result = getattr(service, action)(**args)
        print(json.dumps(result, indent=2, ensure_ascii=False))
        if action == "check" and not result["checked"]:
            return 1
        return 0 if result.get("ready", True) else 1
    except (OSError, ValueError, RuntimeError) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1
