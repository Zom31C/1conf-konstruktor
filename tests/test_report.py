import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from bsl_trans_form.xmlio import parse

from konstruktor.project import example
from konstruktor.service import Service


class ReportTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.service = Service(self.root)
        self.skd = {"name": "Схема", "skd": {"query": "ВЫБРАТЬ 1 КАК Номер"}}
        self.spec = {"name": "Итог", "kind": "erf", "templates": [self.skd]}

    def test_metadata(self):
        result = self.service.sources(self.spec, "xml")
        report = parse(Path(result["xml"]).read_bytes()).find("ExternalReport")
        self.assertEqual(
            report.findtext("Properties/MainDataCompositionSchema"),
            "ExternalReport.Итог.Template.Схема",
        )
        self.assertEqual(result["templates"]["Схема"]["type"], "DataCompositionSchema")
        self.assertTrue((self.root / "xml/Итог/Templates/Схема/Ext/Template.xml").is_file())

    def test_epf_with_skd(self):
        spec = example("Печать")
        spec["templates"].append(self.skd)
        self.assertEqual(self.service.check(spec)["templates"]["Схема"]["counts"]["datasets"], 1)

    def test_native_report_with_empty_variants(self):
        self.skd["skd"]["variants"] = []
        built = self.service.build(self.spec, backend="native")
        self.assertEqual(built["templates"]["Схема"]["variants"], ["Основной"])
        self.assertIn("Основной", built["warnings"][0])
        self.assertEqual(built["modules"], [])
        self.assertEqual(built["forms"], {})

    def test_guards(self):
        with self.assertRaises(ValueError):
            self.service.build(self.spec, "ошибка.epf")
        for value in (
            {"templates": []},
            {"main_schema": "Другая"},
            {"templates": [{"name": "Вне", "skd_source": "../file.xml"}]},
        ):
            with self.assertRaises(ValueError):
                self.service.check({**self.spec, **value})
