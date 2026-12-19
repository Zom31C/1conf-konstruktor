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
            if os.environ.get("TEST_IBCMD") == "1":
                self.assertTrue(doctor["ready"], doctor)
                built = await tool("epf_build", project=spec, output="результат.epf")
                self.assertTrue(built["verified"])
                self.assertTrue(Path(built["epf"]).is_file())
                inspected = await tool("epf_inspect", path="результат.epf")
                self.assertEqual(built["sha256"], inspected["sha256"])
