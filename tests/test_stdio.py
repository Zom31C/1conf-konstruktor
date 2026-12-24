"""Используем настоящий дочерний MCP-процесс из стороннего рабочего каталога."""

import asyncio
import json
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


class StdioTest(unittest.TestCase):
    def test_stdio(self):
        with TemporaryDirectory(prefix="тест MCP ") as folder:
            asyncio.run(self.client(Path(folder)))

    async def client(self, root):
        params = StdioServerParameters(
            command=sys.executable,
            args=["-I", "-X", "utf8", "-m", "konstruktor", "serve", "--root", str(root)],
            cwd=str(root),
        )
        async with stdio_client(params) as streams, ClientSession(*streams) as client:
            response = await client.initialize()
            self.assertEqual(response.serverInfo.name, "1conf-konstruktor")
            listing = await client.list_tools()
            self.assertIn("epf_build", {tool.name for tool in listing.tools})
            self.assertTrue(
                {"skd_read", "skd_edit", "skd_create", "skd_copy", "erf_build", "erf_inspect"}
                <= {tool.name for tool in listing.tools}
            )

            async def tool(tool_name, **kwargs):
                response = await client.call_tool(tool_name, arguments=kwargs)
                self.assertFalse(response.isError, response.content)
                return response.structuredContent or json.loads(response.content[0].text)

            doctor = await tool("epf_doctor")
            self.assertEqual(Path(doctor["root"]), root.resolve())
            self.assertIn("forms", (await tool("epf_schema"))["properties"])
            spec = await tool("epf_example", name="Печать")
            info = await tool("epf_check", project=spec, backend="native")
            self.assertTrue(info["native_forms_ok"])
            self.assertEqual(info["native_issues"], [])
            self.assertTrue(info["checked"])
            self.assertIn("Итог", info["templates"]["Расчет"]["areas"])
            init = await tool("epf_init", folder="Заказ", name="Печать")
            self.assertTrue(Path(init["project"]).is_file())
            self.assertTrue((await tool("epf_check", project="Заказ"))["checked"])
            result = await tool("epf_sources", project="Заказ", folder="xml")
            self.assertTrue(Path(result["xml"]).is_file())
            v20 = await tool("epf_sources", project="Заказ", folder="xml20", xml_version="2.20")
            self.assertEqual(v20["xml_version"], "2.20")
            converted = await tool("form_to_bsl", source=v20["xml"])
            self.assertEqual(converted["xml_version"], "2.20")
            self.assertEqual(
                (await tool("template_read", source=v20["xml"]))["xml_version"], "2.20"
            )
            blocked = await client.call_tool("epf_check", arguments={"project": "../project.json"})
            self.assertTrue(blocked.isError)
            await tool(
                "skd_create",
                spec={"query": "ВЫБРАТЬ &Сумма КАК Сумма", "parameters": {"Сумма": 10}},
                output="Схема.xml",
            )
            sample = await tool("skd_edit", file="Схема.xml", changes={"parameters": {"Сумма": 90}})
            self.assertGreater(sample["total"], 0)
            self.assertEqual(
                (await tool("skd_read", file="Схема.xml", section="parameters"))["items"][0][
                    "value"
                ],
                10,
            )
            invalid = await client.call_tool(
                "skd_create", arguments={"spec": {}, "output": "../Вне.xml"}
            )
            self.assertTrue(invalid.isError)
            report = {
                "name": "ТестОтчета",
                "kind": "erf",
                "forms": [
                    {
                        "name": "Форма",
                        "layout": """Процедура Разметка(Ф) Экспорт
    Р = Новый Массив;
    Р.Добавить(Новый РеквизитФормы("Статус", Новый ОписаниеТипов("Строка")));
    Ф.ИзменитьРеквизиты(Р);
    Поле = Ф.Элементы.Добавить("Статус", Тип("ПолеФормы"));
    Поле.ПутьКДанным = "Статус";
    Поле.РежимВыбораИзСписка = Истина;
    Поле.СписокВыбора.Добавить("N", "Новый");
КонецПроцедуры""",
                    }
                ],
                "templates": [{"name": "СКД", "skd_source": "Схема.xml"}],
            }
            self.assertEqual((await tool("epf_check", project=report))["main_schema"], "СКД")
            for kind, project in [("epf", spec), ("erf", report)]:
                path = "Автономно." + kind
                built = await tool(kind + "_build", project=project, output=path, backend="native")
                self.assertEqual(built["backend"], "native")
                self.assertFalse(built["platform_verified"])
                self.assertTrue(built["verified"])
                checked = await tool(kind + "_inspect", path=path, backend="native")
                self.assertEqual(checked["sha256"], built["sha256"])
                project_copy = await tool(
                    "epf_to_project", source=path, folder="Копия" + kind, backend="native"
                )
                self.assertTrue(project_copy["checked"])
                self.assertTrue(Path(project_copy["project"]).is_file())
                second = await tool(
                    kind + "_build",
                    project=project_copy["project"],
                    output="Новая." + kind,
                    backend="native",
                )
                self.assertEqual(second["sha256"], built["sha256"])
                if kind == "epf":
                    form = await tool("form_to_bsl", source=path)
                    self.assertIn("ПоказатьРасчет", form["bsl"])
                    self.assertEqual(
                        form["bsl"], (await tool("form_to_bsl", source=result["xml"]))["bsl"]
                    )
                    exported = await tool("mxl_to_json", source=path, output="Макет.json")
                    self.assertNotIn("document", exported)
                    self.assertTrue(Path(exported["output"]).is_file())
                    self.assertIn(
                        "Шапка", (await tool("template_read", source=path))["document"]["areas"]
                    )
                    patched = await tool(
                        "epf_patch_module",
                        source=path,
                        module="Процедура ОбновленныйКод() Экспорт\nКонецПроцедуры",
                        output="Патч.epf",
                    )
                    self.assertTrue(patched["module_verified"])
                    self.assertTrue(patched["metadata_verified"])
                    self.assertEqual(patched["format"], "8.3.26")
                    self.assertEqual(patched["source"], str(root / path))
                    checked_patch = await tool("epf_inspect", path="Патч.epf", backend="native")
                    self.assertEqual(checked_patch["forms"], checked["forms"])
                    self.assertEqual(checked_patch["templates"], checked["templates"])
                else:
                    field = checked["forms"]["Форма"]["choice_fields"]["Статус"]
                    self.assertEqual(field, {"list_choice_mode": True, "items": 1})
                    form = await tool("form_to_bsl", source=path)
                    self.assertIn('СписокВыбора.Добавить("N", "Новый")', form["bsl"])
                    schema = await tool("template_read", source=path)
                    self.assertIn("Сумма", schema["bsl"])
                    parameters = await tool("skd_read", file=path, section="parameters")
                    self.assertEqual(parameters["items"][0]["value"], 10)
                    code = await client.call_tool(
                        "skd_export_bsl", arguments={"file": path, "mode": "full"}
                    )
                    self.assertFalse(code.isError)
                    self.assertIn("Сумма", code.content[0].text)
                    self.assertIn("variants", await tool("skd_preview", file=path))
                    self.assertIn("valid", await tool("skd_validate", file=path))
                    self.assertEqual(
                        (await tool("skd_diff", before=path, after="Схема.xml"))["total"], 0
                    )
                if os.environ.get("TEST_IBCMD") == "1":
                    exported = await tool(kind + "_inspect", path=path, backend="ibcmd")
                    self.assertTrue(exported["platform_verified"])
                    for field in (
                        "name",
                        "default_form",
                        "forms",
                        "templates",
                        "modules",
                        "main_schema",
                        "sha256",
                    ):
                        self.assertEqual(exported.get(field), built.get(field), field)
            if os.environ.get("TEST_IBCMD") == "1":
                self.assertTrue(doctor["ready"], doctor)
                spec["forms"][0]["layout"] = converted["bsl"]
                built = await tool("epf_build", project=spec, output="результат.epf")
                self.assertEqual(built["source_xml_version"], "2.20")
                self.assertEqual(built["xml_version"], built["import_xml_version"])
                self.assertTrue(built["verified"])
                self.assertTrue(Path(built["epf"]).is_file())
                inspected = await tool("epf_inspect", path="результат.epf")
                self.assertEqual(built["sha256"], inspected["sha256"])
                self.assertIn(
                    "ПоказатьРасчет", (await tool("form_to_bsl", source="результат.epf"))["bsl"]
                )
                built = await tool("erf_build", project=report, output="Отчет.erf")
                self.assertTrue(built["verified"])
                inspected = await tool("erf_inspect", path="Отчет.erf")
                self.assertEqual(inspected["templates"]["СКД"]["parameters"], ["Сумма"])
                self.assertIn("Сумма", (await tool("template_read", source="Отчет.erf"))["bsl"])
