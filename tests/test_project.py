import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile

from bsl_trans_form.xmlio import parse, read_form
from mxlbuilder import document_from_dict, write_document

from konstruktor.clients import config
from konstruktor.platform import archive_info
from konstruktor.project import example
from konstruktor.service import Service, publish


class ProjectTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(prefix="тест epf ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.api = Service(self.root)
        self.spec = example("Расчет", 'Цена "с НДС" & налог')

    def test_inline_and_project_match(self):
        initialized = self.api.init("тест проекта", self.spec["name"], self.spec["title"])
        checked = self.api.check(initialized["project"])
        self.assertEqual(self.api.check(self.spec), checked)
        self.assertEqual(checked["warnings"], [])
        self.assertIn("Позиция", checked["templates"]["Расчет"]["areas"])
        self.assertEqual(checked["forms"]["Форма"]["commands"]["Сформировать"], "ПоказатьРасчет")
        with self.assertRaises(FileExistsError):
            self.api.init("тест проекта", "Повтор")

    def test_sources(self):
        first = self.api.sources(self.spec, "out")
        self.spec["title"] = "Новый заголовок"
        second = self.api.sources(self.spec, "out2")
        xml = Path(first["xml"])
        data = xml.read_bytes()
        self.assertTrue(data.startswith(b"\xef\xbb\xbf"))
        self.assertNotIn(b"\n", data.replace(b"\r\n", b""))
        meta = parse(data)[0]
        self.assertEqual(meta.get("uuid"), parse(Path(second["xml"]).read_bytes())[0].get("uuid"))
        self.assertEqual(
            meta.findtext("Properties/DefaultForm"), "ExternalDataProcessor.Расчет.Form.Форма"
        )
        self.assertEqual(meta.find("Properties/Synonym")[0][1].text, 'Цена "с НДС" & налог')
        with self.assertRaises(FileExistsError):
            self.api.sources(self.spec, "out")

    def test_main_attribute_injected_only_on_default(self):
        layout = 'Процедура Макет(Форма) Экспорт\nФорма.Заголовок = "Пример";\nКонецПроцедуры'
        spec = {
            "name": "Заказ",
            "forms": [{"name": n, "layout": layout} for n in ("Еще", "Главная")],
            "default_form": "Главная",
        }
        self.api.sources(spec, "xml")
        forms = self.root / "xml/Заказ/Forms"
        main = read_form((forms / "Главная/Ext/Form.xml").read_bytes())
        self.assertEqual(main.findtext("Attributes/Attribute/MainAttribute"), "true")
        self.assertIn(
            "cfg:ExternalDataProcessorObject.Заказ",
            (forms / "Главная/Ext/Form.xml").read_text("utf-8-sig"),
        )
        self.assertIsNone(
            read_form((forms / "Еще/Ext/Form.xml").read_bytes()).find("Attributes/Attribute")
        )

    def test_names_and_duplicates(self):
        for name in ("", "a/b", "Заказ-1", "1Объект", "CON", "COM1", ".."):
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.api.check(dict(self.spec, name=name))
        forms = self.spec["forms"]
        with self.assertRaisesRegex(ValueError, "Повтор"):
            self.api.check(dict(self.spec, forms=forms + [dict(forms[0], name="фОрма")]))
        with self.assertRaisesRegex(ValueError, "основная форма"):
            self.api.check(dict(self.spec, default_form="Нет"))

    def test_rejects_bad_bindings_and_missing_procedure(self):
        form = self.spec["forms"][0]
        original = form["layout"]
        for before, after in [
            ('ПутьКДанным = "Цена"', 'ПутьКДанным = "Ошибка"'),
            ('ИмяКоманды = "Сформировать"', 'ИмяКоманды = "Ошибка"'),
            ("ВнешняяОбработкаОбъект.Расчет", "ВнешняяОбработкаОбъект.Ошибка"),
        ]:
            form["layout"] = original.replace(before, after)
            with self.subTest(before=before), self.assertRaises(ValueError):
                self.api.check(self.spec)
        form["layout"] = original
        form["module"] = "// Процедура ПоказатьРасчет(Команда)"
        with self.assertRaisesRegex(ValueError, "ПоказатьРасчет"):
            self.api.check(self.spec)

    def test_template_conversion_and_warnings(self):
        doc = document_from_dict(self.spec["templates"][0]["document"])
        for suffix in ("mxl", "xml"):
            write_document(doc, self.root / ("test." + suffix))
        (self.root / "test.md").write_text("# Заказ [Номер]\n", encoding="utf-8")
        self.spec["templates"] = [
            {"name": "Из" + s, "source": "test." + s} for s in ("mxl", "xml", "md")
        ]
        report = self.api.check(self.spec)
        self.assertEqual(report["templates"]["Изmxl"], report["templates"]["Изxml"])
        self.assertEqual(report["templates"]["Изmd"]["parameters"], ["Номер"])
        self.assertIn("Расчет", report["warnings"][0])

    def test_bad_template(self):
        self.spec["templates"][0]["document"] = {}
        with self.assertRaisesRegex(ValueError, "Макет Расчет"):
            self.api.check(self.spec)

    def test_boundaries(self):
        for task in (
            lambda: self.api.init("../проект", "Счет"),
            lambda: self.api.inspect("../вне.epf"),
            lambda: self.api.build(self.spec, "../заказ.epf"),
            lambda: self.api.build(self.spec, "run.cmd"),
            lambda: self.api.sources(self.spec, "../исходники"),
            lambda: self.api.check("../project.json"),
        ):
            with self.assertRaises(ValueError):
                task()
        self.spec["forms"][0].pop("module")
        self.spec["forms"][0]["module_file"] = "../обработчик.bsl"
        with self.assertRaisesRegex(ValueError, "за пределами"):
            self.api.check(self.spec)

    def test_preserve_old_epf_on_failure(self):
        old = self.root / "result.epf"
        old.write_bytes(b"old")
        with patch.object(self.api.platform, "execute", side_effect=ValueError("test")) as call:
            with self.assertRaises(FileExistsError):
                self.api.build(self.spec, "result.epf")
            call.assert_not_called()
            with self.assertRaisesRegex(ValueError, "test"):
                self.api.build(self.spec, "result.epf", force=True, backend="ibcmd")
        self.assertEqual(old.read_bytes(), b"old")
        self.assertEqual(list(self.root.iterdir()), [old])

    def test_publication_is_atomic_and_refuses_races(self):
        private = self.root / "private"
        private.mkdir(mode=0o700)
        source = private / "result.epf"
        source.write_bytes(b"first")
        dest = self.root / "output.epf"
        publish(source, dest, False)
        source.write_bytes(b"second")
        with self.assertRaises(FileExistsError):
            publish(source, dest, False)
        self.assertEqual(dest.read_bytes(), b"first")
        publish(source, dest, True)
        self.assertEqual(dest.read_bytes(), b"second")
        self.assertFalse(list(self.root.glob(".epf_*")))

    def test_archive_detects_changed_module(self):
        spec = Path(self.api.sources(self.spec, "src")["xml"])
        root = spec.with_suffix("")
        with ZipFile(self.root / "dump.zip", "w") as archive:
            archive.write(spec, ".xml")
            for path in root.rglob("*"):
                if path.is_file():
                    archive.write(path, path.relative_to(root).as_posix())
        with ZipFile(self.root / "dump.zip") as archive:
            self.assertEqual(archive_info(archive, root)["name"], "Расчет")
            (root / "Ext/ObjectModule.bsl").write_text("Другое", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "изменился модуль"):
                archive_info(archive, root)

    def test_clients(self):
        claude = json.loads(config("claude", self.root))["mcpServers"]["1conf-konstruktor"]
        opencode = json.loads(config("opencode", self.root))["mcp"]["servers"]["1conf-konstruktor"]
        argv = [claude["command"], *claude["args"]]
        self.assertEqual(opencode["command"], argv)
        self.assertIn(self.root.as_posix(), config("codex", self.root))
        self.assertTrue(Path(argv[0]).exists())

    def test_cli_json_stdin_from_other_cwd(self):
        cmd = [sys.executable, "-I", "-m", "konstruktor", "check", "-"]
        for payload, expected in ((self.spec, 0), ({"name": "Неполный"}, 1)):
            run = subprocess.run(
                cmd,
                input=json.dumps(payload).encode(),
                capture_output=True,
                cwd=self.root,
                timeout=30,
                check=False,
            )
            self.assertEqual(run.returncode, expected, run.stderr)
            if expected:
                self.assertIn("error", json.loads(run.stderr))
                self.assertFalse(run.stdout)
            else:
                self.assertTrue(json.loads(run.stdout)["checked"])
