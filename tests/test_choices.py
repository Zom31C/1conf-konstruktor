"""Список выбора проверяется в V8, в извлечённом BSL и через экспорт 1С."""

import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from bsl_trans_form.xmlio import read_form, serialize

from konstruktor.layout import bsl_to_xml, xml_to_bsl
from konstruktor.native import catalog, decode, unpack
from konstruktor.service import Service

LAYOUT = """Процедура Разметка(Ф) Экспорт
    Р = Новый Массив;
    Р.Добавить(Новый РеквизитФормы("Статус", Новый ОписаниеТипов("Строка")));
    Ф.ИзменитьРеквизиты(Р);
    Поле = Ф.Элементы.Добавить("Статус", Тип("ПолеФормы"));
    Поле.ПутьКДанным = "Статус";
    Поле.РежимВыбораИзСписка = Истина;
    Поле.КнопкаСпискаВыбора = Истина;
    Поле.КнопкаВыпадающегоСписка = Истина;
    Поле.ВысотаСпискаВыбора = 10;
    Поле.ШиринаВыпадающегоСписка = 26;
    Поле.РедактированиеТекста = Ложь;
    Поле.СписокВыбора.Добавить("00", "Включен");
    Поле.СписокВыбора.Добавить("01");
    Поле.ЦветТекста = "web:Red";
    Поле.ЦветФона = "#FBFEF1";
    Поле.УстановитьДействие("НачалоВыбораИзСписка", "ВыборСтатуса");
КонецПроцедуры"""
MODULE = """&НаКлиенте
Процедура ВыборСтатуса(Элемент, СтандартнаяОбработка)
КонецПроцедуры
"""


class ChoiceTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.api = Service(self.root, backend="native")
        self.form = {"name": "Основная", "layout": LAYOUT, "module": MODULE}
        self.spec = {"name": "ТестВыбора", "forms": [self.form]}

    def assert_choices(self, xml):
        field = next(read_form(xml).iter("InputField"))
        for key, expected in {
            "ListChoiceMode": "true",
            "ChoiceListButton": "true",
            "DropListButton": "true",
            "ChoiceListHeight": "10",
            "DropListWidth": "26",
            "TextEdit": "false",
            "TextColor": "web:Red",
            "BackColor": "#FBFEF1",
        }.items():
            self.assertEqual(field.findtext(key), expected, key)
        self.assertEqual(field.findtext("Events/Event[@name='StartListChoice']"), "ВыборСтатуса")
        self.assertEqual(
            [
                (i.findtext("xr:Value"), i.findtext("xr:Presentation"))
                for i in field.find("ChoiceList")
            ],
            [("00", "Включен"), ("01", "")],
        )

    def test_mode_without_predefined_values(self):
        self.form["layout"] = LAYOUT.split("    Поле.КнопкаСпискаВыбора")[0] + "КонецПроцедуры"
        built = self.api.build(self.spec)
        self.assertEqual(
            built["forms"]["Основная"]["choice_fields"]["Статус"],
            {"list_choice_mode": True, "items": 0},
        )
        code = self.api.form_to_bsl(built["epf"])["bsl"]
        self.assertIn("РежимВыбораИзСписка = Истина", code)
        self.assertNotIn("СписокВыбора.Добавить", code)

    def test_native_roundtrip(self):
        for alias in (
            "РежимВыбораИзСписка = Истина",
            "ListChoiceMode = True",
            "ListChoiseMode = Истина",
        ):
            with self.subTest(alias=alias):
                self.form["layout"] = LAYOUT.replace("РежимВыбораИзСписка = Истина", alias)
                self.assertTrue(self.api.check(self.spec)["native_forms_ok"])
                built = self.api.build(self.spec, "список.epf", force=True)
                self.assertEqual(
                    built["forms"]["Основная"]["choice_fields"]["Статус"],
                    {"list_choice_mode": True, "items": 2},
                )
                files = unpack(Path(built["epf"]).read_bytes())
                uid = catalog(files)[2]["Основная"]
                options = decode(files[str(uid) + ".0"])[1][25][39]
                self.assertEqual(options[19], 1)
                self.assertEqual(options[1][:6], [3, 2, "Включен", ["S", "00"], "", ["S", "01"]])
                code = self.api.form_to_bsl("список.epf")["bsl"]
                self.assertIn("РежимВыбораИзСписка = Истина", code)
                self.assertIn('СписокВыбора.Добавить("00", "Включен")', code)
                self.assert_choices(bsl_to_xml(code))
                self.form["layout"] = code
                self.assertEqual(
                    self.api.build(self.spec, "повтор.epf", force=True)["sha256"], built["sha256"]
                )

    def test_xml_with_platform_order(self):
        root = read_form(bsl_to_xml(LAYOUT))
        field = next(root.iter("InputField"))
        items = field.find("ChoiceList")
        field.remove(items)
        field.insert(list(field).index(field.find("ListChoiceMode")) + 1, items)
        code = xml_to_bsl(serialize(root))
        self.assertIn('СписокВыбора.Добавить("00", "Включен")', code)
        self.assert_choices(bsl_to_xml(code))

    def test_radio_values_and_false_flag(self):
        extra = """
    Вид = Ф.Элементы.Добавить("Вид", Тип("ПолеФормы"));
    Вид.Вид = ВидПоляФормы.ПолеПереключателя;
    Вид.СписокВыбора.Добавить(-12.5);
    Вид.СписокВыбора.Добавить(Истина, "Да");
    Вид.СписокВыбора.Добавить(Ложь);
    Вид.СписокВыбора.Добавить(Дата(2026, 12, 22));
    Вид.СписокВыбора.Добавить(Неопределено);
    Вид.СписокВыбора.Добавить("Строка ""1""!");
"""
        self.form["layout"] = LAYOUT.replace("ИзСписка = Истина", "ИзСписка = Ложь").replace(
            "КонецПроцедуры", extra + "КонецПроцедуры"
        )
        self.api.build(self.spec, "типы.epf")
        code = self.api.form_to_bsl("типы.epf")["bsl"]
        self.assertIn("СписокВыбора.Добавить(-12.5)", code)
        root = read_form(bsl_to_xml(code))
        self.assertEqual(next(root.iter("InputField")).findtext("ListChoiceMode", "false"), "false")
        radio = next(root.iter("RadioButtonField"))
        values = [x.find("xr:Value") for x in radio.find("ChoiceList")]
        self.assertEqual(
            [x.text for x in values],
            ["-12.5", "true", "false", "2026-12-22T00:00:00", None, 'Строка "1"!'],
        )
        self.assertEqual(values[4].get("xsi:nil"), "true")

    def test_invalid_settings_and_early_diagnostics(self):
        for setting, bad, key in (
            ("ИзСписка = Истина", "ИзСписка = 17", "ListChoiceMode"),
            ("СпискаВыбора = 10", "СпискаВыбора = -1", "ChoiceListHeight"),
            ('Добавить("01")', "Добавить(Переменная)", "списке выбора"),
        ):
            self.form["layout"] = LAYOUT.replace(setting, bad)
            with self.assertRaisesRegex(ValueError, key):
                self.api.check(self.spec)
        self.form["layout"] = LAYOUT.replace(
            'ЦветТекста = "web:Red"', 'РежимВыбораНезаполненного = "Auto"'
        )
        auto = Service(self.root)
        result = auto.check(self.spec)
        self.assertFalse(result["native_forms_ok"])
        self.assertIn("IncompleteChoiceMode", result["native_issues"][0])
        with self.assertRaisesRegex(ValueError, "Основная.*Статус.*IncompleteChoiceMode"):
            auto.check(self.spec, backend="native")
        self.assertEqual(list(self.root.iterdir()), [])

    @unittest.skipUnless(os.environ.get("TEST_IBCMD") == "1", "Контрольная выгрузка платформой")
    def test_platform_export(self):
        self.api.build(self.spec, "проверка.epf")
        _, archive = self.api.platform.export(self.root, self.root / "проверка.epf")
        with ZipFile(archive) as z:
            xml = z.read("Forms/Основная/Ext/Form.xml")
        self.assert_choices(xml)
        code = self.api.form_to_bsl(xml.decode("utf-8-sig"))["bsl"]
        self.assertIn('СписокВыбора.Добавить("00", "Включен")', code)
        self.assert_choices(bsl_to_xml(code))
