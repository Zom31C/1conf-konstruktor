"""Один запрос для выгруженных, встроенных и двоичных источников."""

import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile

from bsl_trans_form import bsl_to_xml
from mxlbuilder import document_from_dict
from skd_builder import Schema

from konstruktor.project import example
from konstruktor.service import Service

DETAILS = """
Процедура Разметка(Ф) Экспорт
    Р = Новый Массив;
    Р.Добавить(Новый РеквизитФормы("Строки", Новый ОписаниеТипов("ТаблицаЗначений")));
    Р.Добавить(Новый РеквизитФормы("Сумма", Новый ОписаниеТипов("Число", , Новый КвалификаторыЧисла(15, 2)), "Строки"));
    Р.Добавить(Новый РеквизитФормы("Признак", Новый ОписаниеТипов("Булево")));
    Ф.ИзменитьРеквизиты(Р);
    Г = Ф.Элементы.Добавить("Шапка", Тип("ГруппаФормы"));
    Г.ОтображатьЗаголовок = Ложь;
    П = Ф.Элементы.Добавить("Признак", Тип("ПолеФормы"), Г);
    П.Вид = ВидПоляФормы.ПолеФлажка;
    П.ПутьКДанным = "Признак";
    П.УстановитьДействие("ПриИзменении", "Изменение");
    Т = Ф.Элементы.Добавить("Строки", Тип("ТаблицаФормы"));
    Т.ПутьКДанным = "Строки";
    Э = Ф.Элементы.Добавить("СтрокиСумма", Тип("ПолеФормы"), Т);
    Э.ПутьКДанным = "Строки.Сумма";
    Э.Ширина = 20;
КонецПроцедуры
"""


class ExtractTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(prefix="тест чтения ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.api = Service(self.root, backend="native")
        self.spec = example("Заказ")
        self.spec["forms"].insert(
            0,
            {
                "name": "Подробно",
                "layout": DETAILS,
                "module": "Процедура Изменение(Элемент)\nКонецПроцедуры",
            },
        )
        self.spec["default_form"] = "Форма"
        self.schema = {
            "name": "Продажи",
            "skd": {"query": "ВЫБРАТЬ &Сумма КАК Сумма", "parameters": {"Сумма": 10}},
        }
        self.spec["templates"].append(self.schema)

    def test_extract_and_rebuild(self):
        api = Service(self.root)
        with (
            patch("subprocess.Popen", side_effect=AssertionError),
            patch.object(api.platform, "executable", side_effect=AssertionError),
        ):
            binary = self.api.build(self.spec)
            selected = api.form_to_bsl(binary["epf"])
            self.assertEqual(selected["name"], "Форма")
            self.assertIn("ПоказатьРасчет", selected["bsl"])
            self.assertEqual(selected["available"], ["Подробно", "Форма"])
            second = api.form_to_bsl(binary["epf"], "Форма.подробно")
            self.assertIn("Строки.Сумма", second["bsl"])
            self.assertIn("КвалификаторыЧисла(15, 2)", second["bsl"])
            self.assertIn("Изменение", second["bsl"])
            self.assertIn("Ширина = 20", second["bsl"])
            self.spec["forms"][0]["layout"] = second["bsl"]
            self.spec["forms"][1]["layout"] = selected["bsl"]
            rebuilt = self.api.build(self.spec, "повтор.epf")
            self.assertEqual(binary["sha256"], rebuilt["sha256"])
            self.assertEqual(
                api.schema_from(binary["epf"]).inspect("parameters")["items"][0]["value"], 10
            )

    def test_all_xml_paths_zip_and_renamed_binary(self):
        root = self.api.sources(self.spec, "xml")["xml"]
        dump = self.root / "xml"
        (self.root / "любой.dat").write_bytes(Path(self.api.build(self.spec)["epf"]).read_bytes())
        with ZipFile(self.root / "архив.zip", "w") as z:
            for path in dump.rglob("*"):
                if path.is_file():
                    z.write(path, path.relative_to(dump).as_posix())
        group = "xml/Заказ/Forms/Форма"
        direct = group + "/Ext/Form.xml"
        xml = (self.root / direct).read_text("utf-8-sig")
        expected = self.api.form_to_bsl(xml)["bsl"]
        for source in [
            root,
            "xml",
            "xml/Заказ",
            "xml/Заказ/Forms",
            group,
            group + ".xml",
            direct,
            "архив.zip",
            "любой.dat",
            self.spec,
        ]:
            with self.subTest(source=str(source)[:50]):
                self.assertEqual(self.api.form_to_bsl(source)["bsl"], expected)
        for source in (
            "архив.zip",
            root,
            "xml/Заказ/Templates/Расчет.xml",
            "xml/Заказ/Templates/Расчет/Ext/Template.xml",
        ):
            self.assertIn("Шапка", self.api.template_read(source)["document"]["areas"])

    def test_report_and_formats(self):
        self.spec.update(kind="erf", main_schema="Продажи")
        layout = self.spec["forms"][1]["layout"]
        self.spec["forms"][1]["layout"] = layout.replace(
            "ВнешняяОбработкаОбъект.", "ВнешнийОтчетОбъект."
        )
        path = self.api.build(self.spec)["erf"]
        self.assertIn("ВнешнийОтчетОбъект.Заказ", self.api.form_to_bsl(path)["bsl"])
        result = self.api.template_read(path)
        self.assertEqual(result["name"], "Продажи")
        self.assertIn("ВЫБРАТЬ", result["bsl"])
        self.assertEqual(
            Schema().apply(result["bsl"]).inspect("parameters")["items"][0]["value"], 10
        )
        self.assertEqual(self.api.mxl_to_json(path)["name"], "Расчет")
        for suffix in ("mxl", "json", "bsl", "xml"):
            saved = self.api.template_read(path, output="выход/Результат." + suffix)
            self.assertNotIn("bsl", saved)
            self.assertNotIn("document", saved)
            if suffix in ("mxl", "json"):
                self.assertEqual(saved["name"], "Расчет")
                model = self.api.mxl_to_json(saved["output"], mode="full")["document"]
                self.assertIn("Сумма", document_from_dict(model).parameters())
            else:
                self.assertEqual(saved["name"], "Продажи")
                self.assertIn("ВЫБРАТЬ", self.api.template_read(saved["output"])["bsl"])

    def test_native_fallback_only_for_unsupported_records(self):
        api = Service(self.root)
        binary = self.api.build(self.spec)["epf"]
        self.api.sources(self.spec, "dump")

        def export(work, path):
            dest = work / "dump.zip"
            with ZipFile(dest, "w") as z:
                z.write(self.root / "dump/Заказ.xml", ".xml")
                for file in (self.root / "dump/Заказ").rglob("*"):
                    if file.is_file():
                        z.write(file, file.relative_to(self.root / "dump/Заказ").as_posix())
            return "ibcmd", dest

        with (
            patch.object(api.platform, "executable", return_value="ibcmd"),
            patch.object(api.platform, "export", side_effect=export) as call,
        ):
            with self.assertRaisesRegex(ValueError, "Подробно"):
                api.form_to_bsl(binary, "Пропуск")
            call.assert_not_called()
            with patch("konstruktor.extract.form_xml", side_effect=ValueError("новая версия")):
                self.assertIn("ПоказатьРасчет", api.form_to_bsl(binary)["bsl"])
                call.assert_called_once()
                with self.assertRaisesRegex(ValueError, "новая версия"):
                    self.api.form_to_bsl(binary)

    def test_no_form_and_boundaries(self):
        report = {"name": "Отчет", "kind": "erf", "templates": [self.schema]}
        path = self.api.build(report)["erf"]
        with self.assertRaisesRegex(ValueError, "стандартной"):
            self.api.form_to_bsl(path)
        with self.assertRaisesRegex(ValueError, "пределами"):
            self.api.form_to_bsl("../вне.xml")
        with self.assertRaisesRegex(ValueError, "пределами"):
            self.api.template_read(path, output="../схема.xml")
        self.api.sources(self.spec, "выгрузка")
        source = self.root / "выгрузка/Заказ.xml"
        hacked = source.read_text("utf-8-sig").replace("<Form>Форма</Form>", "<Form>../вне</Form>")
        source.write_text(hacked, encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Недопустимое имя"):
            self.api.form_to_bsl(source)
        with self.assertRaisesRegex(ValueError, "DTD"):
            self.api.form_to_bsl("<!DOCTYPE Form><Form/>")
        with self.assertRaises(ValueError):
            self.api.form_to_bsl(path, output="x.xml")

    def test_file_output_and_cli(self):
        self.api.init("тест", "Заказ")
        form = self.api.form_to_bsl("тест", output="Код.bsl")
        code = Path(form["output"]).read_text("utf-8-sig")
        self.assertIn("Form.Command.", bsl_to_xml(code))
        with self.assertRaises(FileExistsError):
            self.api.form_to_bsl("тест", output="Код.bsl")
        self.assertEqual(code, Path(form["output"]).read_text("utf-8-sig"))
        args = [sys.executable, "-I", "-X", "utf8", "-m", "konstruktor"]
        for cmd in (
            ["form_to_bsl", "-", "--native"],
            ["template_read", "тест"],
            ["mxl_to_json", "тест/Template.json"],
        ):
            run = subprocess.run(
                args + cmd,
                input=bsl_to_xml(code).encode(),
                capture_output=True,
                check=False,
                cwd=self.root,
                timeout=30,
            )
            self.assertEqual(run.returncode, 0, run.stderr)
            result = json.loads(run.stdout)
            self.assertIn("bsl" if cmd[0] == "form_to_bsl" else "document", result)
