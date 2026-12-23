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
            info = await tool("epf_check", project=spec)
            self.assertTrue(info["checked"])
            self.assertIn("Итог", info["templates"]["Расчет"]["areas"])
            init = await tool("epf_init", folder="Заказ", name="Печать")
            self.assertTrue(Path(init["project"]).is_file())
            self.assertTrue((await tool("epf_check", project="Заказ"))["checked"])
            result = await tool("epf_sources", project="Заказ", folder="xml")
            self.assertTrue(Path(result["xml"]).is_file())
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
                built = await tool("epf_build", project=spec, output="результат.epf")
                self.assertTrue(built["verified"])
                self.assertTrue(Path(built["epf"]).is_file())
                inspected = await tool("epf_inspect", path="результат.epf")
                self.assertEqual(built["sha256"], inspected["sha256"])
                built = await tool("erf_build", project=report, output="Отчет.erf")
                self.assertTrue(built["verified"])
                inspected = await tool("erf_inspect", path="Отчет.erf")
                self.assertEqual(inspected["templates"]["СКД"]["parameters"], ["Сумма"])
