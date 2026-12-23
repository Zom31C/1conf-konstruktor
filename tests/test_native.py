"""Проверки автономного режима без платформы. TEST_IBCMD добавляет контрольный экспорт."""

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from bsl_trans_form.xmlio import read_form

from konstruktor import native
from konstruktor.clients import config
from konstruktor.container import pack, unpack
from konstruktor.layout import bsl_to_xml
from konstruktor.project import example
from konstruktor.service import Service

TABLE = """
Процедура Разметка(Ф) Экспорт
    Р = Новый Массив;
    Р.Добавить(Новый РеквизитФормы("Строки", Новый ОписаниеТипов("ТаблицаЗначений")));
    Р.Добавить(Новый РеквизитФормы("Цена", Новый ОписаниеТипов("Число"), "Строки"));
    Р.Добавить(Новый РеквизитФормы("День", Новый ОписаниеТипов("Дата")));
    Ф.ИзменитьРеквизиты(Р);
    Г = Ф.Элементы.Добавить("Данные", Тип("ГруппаФормы"));
    К = Ф.Элементы.Добавить("Календарь", Тип("ПолеФормы"), Г);
    К.Вид = ВидПоляФормы.ПолеКалендаря;
    К.ПутьКДанным = "День";
    Т = Ф.Элементы.Добавить("Строки", Тип("ТаблицаФормы"), Г);
    Т.ПутьКДанным = "Строки";
    Э = Ф.Элементы.Добавить("Цена", Тип("ПолеФормы"), Т);
    Э.ПутьКДанным = "Строки.Цена";
    Э.УстановитьДействие("ПриИзменении", "ЦенаПриИзменении");
КонецПроцедуры
"""
TABLE_FORM = {
    "name": "Детали",
    "layout": TABLE,
    "module": "&НаКлиенте\nПроцедура ЦенаПриИзменении(Элемент)\nКонецПроцедуры\n",
}


class NativeTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(prefix="epf автономно ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.api = Service(self.root, backend="native")
        self.spec = example("Расчет", 'Услуги "Б" & С')

    def test_no_platform_repeatable(self):
        with (
            patch("konstruktor.platform.Platform.executable", side_effect=AssertionError),
            patch("subprocess.Popen", side_effect=AssertionError),
        ):
            self.assertTrue(self.api.doctor()["ready"])
            first = self.api.build(self.spec)
            second = self.api.build(self.spec, "second.epf")
            info = self.api.inspect(first["epf"])
        self.assertEqual(first["sha256"], second["sha256"])
        self.assertEqual(first["forms"], info["forms"])
        self.assertEqual(first["templates"], info["templates"])
        self.assertEqual(
            first["modules"], ["Ext/ObjectModule.bsl", "Forms/Форма/Ext/Form/Module.bsl"]
        )
        self.assertFalse(first["platform_verified"])
        self.assertTrue(first["verified"])
        self.assertEqual(first["backend"], "native")
        self.assertIn("root", unpack(Path(first["epf"]).read_bytes()))

    def test_auto_and_explicit(self):
        auto = Service(self.root)
        with (
            patch.dict(os.environ, {"IBCMD": ""}),
            patch.object(auto.platform, "executable", side_effect=ValueError("нет платформы")),
        ):
            self.assertEqual(auto.doctor()["backend"], "native")
            self.assertEqual(auto.build(self.spec)["backend"], "native")
            with self.assertRaisesRegex(ValueError, "нет платформы"):
                auto.build(self.spec, "other.epf", backend="ibcmd")
        with self.assertRaisesRegex(ValueError, "--cf"):
            Service(self.root, cf="base.cf").build(self.spec, "cf.epf", backend="native")
        with self.assertRaisesRegex(ValueError, "режим"):
            self.api.build(self.spec, "locked.epf", backend="ibcmd")
        with (
            patch.object(auto.platform, "executable", return_value="ibcmd"),
            patch.object(auto.platform, "execute", side_effect=ValueError("ошибка импорта")),
            self.assertRaisesRegex(ValueError, "ошибка импорта"),
        ):
            auto.build(self.spec, "error.epf")
        self.assertFalse((self.root / "error.epf").exists())

    def test_skd_multiple_forms_and_calendar(self):
        self.spec["forms"].insert(0, TABLE_FORM)
        self.spec["default_form"] = "Форма"
        schema = {
            "name": "СКД",
            "skd": {"query": "ВЫБРАТЬ 1 КАК Номер", "variants": [{"name": "А"}, {"name": "Б"}]},
        }
        self.spec["templates"].append(schema)
        built = self.api.build(self.spec)
        self.assertEqual(built["default_form"], "Форма")
        self.assertEqual(built["templates"]["СКД"]["variants"], ["А", "Б"])
        self.assertEqual(built["forms"]["Детали"]["fields"], ["День", "Строки", "Строки.Цена"])
        self.assertEqual(built["forms"]["Детали"]["events"], ["ЦенаПриИзменении"])
        self.assertTrue(
            any(b"00010101000000" in v for v in unpack(Path(built["epf"]).read_bytes()).values())
        )
        if os.environ.get("TEST_IBCMD") == "1":
            exported = Service(self.root, backend="ibcmd").inspect(built["epf"])
            for key in ("forms", "templates", "default_form", "modules"):
                self.assertEqual(exported[key], built[key])

    def test_table_selection_and_footer(self):
        layout = TABLE.replace(
            'Т.ПутьКДанным = "Строки";',
            """Т.ПутьКДанным = "Строки";
    Т.РежимВыбора = Истина;
    Т.МножественныйВыбор = Истина;
    Т.ВысотаШапки = 3;
    Т.ГоризонтальныеЛинии = Ложь;
    Т.РазрешитьПеретаскивание = Истина;
    Т.ОтображатьКорень = Ложь;
    Т.РежимВыделенияСтроки = "Row";
    Т.Подвал = Истина;
    Г.Свернута = Истина;""",
        ).replace(
            'Э.ПутьКДанным = "Строки.Цена";',
            """Э.ПутьКДанным = "Строки.Цена";
    Э.ТекстПодвала = "Итого";
    Э.ЦветТекста = "#004488";
    Э.ЦветФонаЗаголовка = "#E8F0FF";
    Э.ОтображатьВПодвале = Истина;""",
        )
        self.spec["forms"] = [dict(TABLE_FORM, layout=layout)]
        built = self.api.build(self.spec)
        code = self.api.form_to_bsl(built["epf"])["bsl"]
        root = read_form(bsl_to_xml(code))
        table = next(root.iter("Table"))
        for key, value in {
            "ChoiceMode": "true",
            "MultipleChoice": "true",
            "HeaderHeight": "3",
            "HorizontalLines": "false",
            "EnableDrag": "true",
            "ShowRoot": "false",
            "Footer": "true",
        }.items():
            self.assertEqual(table.findtext(key), value, key)
        self.assertEqual(next(root.iter("UsualGroup")).findtext("Collapsed"), "true")
        field = next(table.iter("InputField"))
        self.assertEqual(field.findtext("TextColor"), "#004488")
        self.assertEqual(field.findtext("TitleBackColor"), "#E8F0FF")
        self.assertEqual(table.findtext("RowSelectionMode"), "Row")
        self.assertIn("Итого", code)
        self.spec["forms"][0]["layout"] = code
        self.assertEqual(self.api.build(self.spec, "повтор.epf")["sha256"], built["sha256"])

    def test_unknown_type_and_invalid_file(self):
        self.spec["forms"] = [
            dict(TABLE_FORM, layout=TABLE.replace('"Дата"', '"СправочникСсылка.Клиенты"'))
        ]
        with self.assertRaisesRegex(ValueError, "Клиенты"):
            self.api.build(self.spec, "bad.epf")
        self.assertFalse((self.root / "bad.epf").exists())
        for data in (
            b"invalid",
            pack({"version": b"{{216,0,{80325,0}}}"}),
            pack({"root": b"{1}"})[:-1],
        ):
            (self.root / "test.epf").write_bytes(data)
            with self.assertRaises(ValueError):
                self.api.inspect("test.epf")

    def test_preserve_file_after_failed_readback(self):
        dest = self.root / "old.epf"
        dest.write_bytes(b"old")
        original = native.assemble

        def damaged(path):
            files = unpack(original(path))
            for key, value in files.items():
                if value.startswith(b"\xff\xff\xff\x7f"):
                    files[key] = pack(
                        {"info": native.encode([3, 1, 0, "", 0]), "text": b"changed"},
                        compress=False,
                    )
            return pack(files)

        with (
            patch("konstruktor.native.assemble", damaged),
            self.assertRaisesRegex(ValueError, "изменился модуль"),
        ):
            self.api.build(self.spec, "old.epf", force=True)
        self.assertEqual(dest.read_bytes(), b"old")
        self.assertEqual(list(self.root.iterdir()), [dest])

    def test_cli_and_mcp_settings(self):
        cfg = json.loads(config("json", self.root, "native"))["mcpServers"]["1conf-konstruktor"]
        self.assertEqual(cfg["args"][-2:], ["--backend", "native"])
        args = [sys.executable, "-I", "-X", "utf8", "-m", "konstruktor"]
        for cmd in (
            ["build", "-", "--native"],
            ["inspect", "out/Расчет.epf", "--backend", "native"],
        ):
            run = subprocess.run(
                args + cmd,
                input=json.dumps(self.spec).encode(),
                capture_output=True,
                cwd=self.root,
                timeout=30,
                check=False,
            )
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertEqual(json.loads(run.stdout)["backend"], "native")
