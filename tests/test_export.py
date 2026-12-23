"""Проверка замечаний при переносе форм, модулей и расшифровок."""

import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from bsl_trans_form.xmlio import element

from konstruktor import native, pictures
from konstruktor.project import example
from konstruktor.service import Service


def project():
    spec = example("Контроль", "Проверка обновления")
    form = spec["forms"][0]
    form["layout"] = (
        form["layout"]
        .replace(
            'Добавить("ПоказатьРасчет", Тип("КнопкаФормы"))',
            'Добавить("КнопкаОбновить", Тип("КнопкаФормы"))',
        )
        .replace(
            "КонецПроцедуры",
            """    Кнопка.Картинка = БиблиотекаКартинок.Обновить;
        Кнопка.Отображение = "PictureAndText";
        Команда.Картинка = "StdPicture.Print";
        Название.КартинкаШапки = "StdPicture.Refresh";
    КонецПроцедуры""",
        )
    )
    spec["templates"][0]["document"]["rows"][2]["cells"][0]["detailParameter"] = "Ссылка"
    return spec


class ExportTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(prefix="проект 1С ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.api = Service(self.root, backend="native")
        self.spec = project()

    def test_all_standard_pictures(self):
        self.assertEqual(len(pictures.PICTURES), 292)
        self.assertEqual(len(pictures.BY_ID), len(pictures.PICTURES))
        for name in pictures.PICTURES:
            holder = element("Button")
            pic = element("Picture")
            pic.extend(
                [element("xr:Ref", "StdPicture." + name), element("xr:LoadTransparent", "false")]
            )
            value = pictures.encode(pic)
            self.assertEqual(value[6], 0)
            pictures.restore(holder, value)
            self.assertEqual(holder[0].findtext("xr:Ref"), "StdPicture." + name)
            self.assertEqual(holder[0].findtext("xr:LoadTransparent"), "false")
            if name == "Refresh":
                self.assertEqual(str(value[2][1]), "fc4f29e0-d168-4fe0-8e64-e982fabf2595")
            if name == "Print":
                self.assertEqual(value[2], [-13])

    def test_all_issues_at_once(self):
        form = self.spec["forms"][0]
        form["layout"] = form["layout"].replace(
            "КонецПроцедуры",
            """    Кнопка.ПоложениеКартинки = "Left";
    Кнопка.РазмерКартинки = "Auto";
    Название.РежимВыбораНезаполненного = "Auto";
    Тариф.РежимВыбораНезаполненного = "Auto";
КонецПроцедуры""",
        )
        self.spec["forms"].append(dict(form, name="Другая"))
        self.spec["forms"][1]["layout"] = form["layout"].replace(
            "БиблиотекаКартинок.Обновить", '"CommonPicture.Логотип"'
        )
        auto = Service(self.root)
        with patch.object(auto.platform, "executable", side_effect=ValueError("нет платформы")):
            result = auto.check(self.spec)
        self.assertEqual(result["backend"], "native")
        self.assertFalse(result["checked"])
        self.assertFalse(result["native_forms_ok"])
        self.assertTrue(result["native_templates_ok"])
        self.assertEqual(len(result["native_issues"]), 9)
        self.assertEqual(len(result["warnings"]), 9)
        for func in (auto.check, auto.build):
            with self.assertRaises(ValueError) as err:
                func(self.spec, backend="native")
            self.assertEqual(str(err.exception).splitlines(), result["native_issues"])
        diagnostics = "\n".join(result["warnings"])
        for message in (
            "InputField Услуга",
            "InputField Цена",
            "PictureLocation",
            "PictureSize",
            "Другая: Button КнопкаОбновить",
            "CommonPicture.Логотип",
        ):
            self.assertIn(message, diagnostics)
        self.assertFalse(list(self.root.rglob("*.epf")))
        self.assertTrue(self.api.check(project())["checked"])

    def test_picture_and_detail(self):
        built = self.api.build(self.spec)
        for result in (self.api.check(self.spec), built, self.api.inspect(built["epf"])):
            self.assertEqual(
                result["forms"]["Форма"]["pictures"],
                {
                    "Command.Сформировать": "StdPicture.Print",
                    "Button.КнопкаОбновить": "StdPicture.Refresh",
                    "HeaderPicture.Услуга": "StdPicture.Refresh",
                },
            )
            template = result["templates"]["Расчет"]
            self.assertEqual(template["detail_parameters"], ["Ссылка"])
            self.assertNotIn("Ссылка", template["parameters"])
            self.assertIn("Услуга", template["parameters"])
        self.assertIn('Картинка = "StdPicture.Refresh"', self.api.form_to_bsl(built["epf"])["bsl"])

    def test_keep_source_mxl(self):
        original = self.api.build(self.spec)
        self.api.template_read(original["epf"], output="Исходный.mxl")
        self.spec["templates"] = [{"name": "Расчет", "source": "Исходный.mxl"}]
        with patch("konstruktor.native.write_binary", side_effect=AssertionError):
            self.assertTrue(self.api.check(self.spec)["native_templates_ok"])
            rebuilt = self.api.build(self.spec, "повтор.epf")
        files = native.unpack(Path(rebuilt["epf"]).read_bytes())
        uid = native.catalog(files)[3]["Расчет"][0]
        self.assertEqual(files[str(uid) + ".0"], (self.root / "Исходный.mxl").read_bytes())
        self.assertEqual(rebuilt["templates"]["Расчет"]["detail_parameters"], ["Ссылка"])
        xml = Path(self.api.sources(self.spec, "xml")["xml"]).with_suffix("")
        self.assertTrue((xml / "Templates/Расчет/Ext/Template.xml").is_file())
        self.assertFalse(list(xml.rglob("*.mxl")))

    def test_project_multiple_forms_and_templates(self):
        self.spec["forms"].insert(
            0,
            {
                "name": "Вторая",
                "title": "Ещё одна форма",
                "layout": "Процедура Разметка(Ф) Экспорт\nКонецПроцедуры",
            },
        )
        self.spec["default_form"] = "Форма"
        self.spec["templates"].append({"name": "СКД", "skd": {"query": "ВЫБРАТЬ 1 КАК Номер"}})
        original = self.api.build(self.spec)
        with patch("subprocess.Popen", side_effect=AssertionError):
            exported = self.api.epf_to_project(original["epf"])
        path = Path(exported["project"])
        self.assertTrue(exported["checked"])
        spec = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(spec["default_form"], "Форма")
        self.assertEqual([x["name"] for x in spec["forms"]], ["Вторая", "Форма"])
        self.assertEqual(spec["forms"][0]["title"], "Ещё одна форма")
        for key in [
            "Forms/Форма/Module.bsl",
            "Forms/Вторая/Layout.bsl",
            "Templates/СКД/Template.xml",
            "Templates/Расчет/Template.json",
            "ObjectModule.bsl",
        ]:
            self.assertTrue((path.parent / key).is_file(), key)
        self.assertEqual(original["sha256"], self.api.build(path)["sha256"])
        with self.assertRaises(FileExistsError):
            self.api.epf_to_project(original["epf"])
        with self.assertRaisesRegex(ValueError, "пределами"):
            self.api.epf_to_project(original["epf"], "../вне")
        (self.root / "ошибка.epf").write_bytes(b"bad")
        with self.assertRaises(ValueError):
            self.api.epf_to_project("ошибка.epf", "пусто")
        self.assertFalse((self.root / "пусто").exists())

    @unittest.skipUnless(os.environ.get("TEST_IBCMD") == "1", "Контрольная выгрузка платформой")
    def test_export_designer_form(self):
        original = self.api.build(self.spec)
        imported = Service(self.root, backend="ibcmd").epf_to_project(original["epf"], "выгрузка")
        self.assertTrue(imported["checked"], imported["warnings"])
        rebuilt = self.api.build(imported["project"])
        for field in ("forms", "templates", "modules", "default_form"):
            self.assertEqual(original[field], rebuilt[field])
