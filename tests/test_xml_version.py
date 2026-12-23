"""Версия форм, описаний метаданных и контрольной выгрузки."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile

from bsl_trans_form.xmlio import parse

from konstruktor.layout import bsl_to_xml
from konstruktor.platform import archive_info
from konstruktor.project import example
from konstruktor.service import Service


class XmlVersionTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.api = Service(self.root, backend="native")
        self.spec = example("Версия")
        self.spec["forms"].append(
            {"name": "Еще", "layout": "Процедура Разметка(Ф) Экспорт\nКонецПроцедуры"}
        )

    def assert_tree(self, path, version):
        roots = {}
        for file in path.parent.rglob("*.xml"):
            root = parse(file.read_bytes())
            roots[file.relative_to(path.parent).as_posix()] = root.tag
            if root.tag in ("MetaDataObject", "Form"):
                self.assertEqual(root.get("version"), version, file)
            else:
                self.assertIsNone(root.get("version"), file)
        self.assertIn("Версия/Forms/Еще/Ext/Form.xml", roots)
        self.assertIn("Версия/Templates/Расчет.xml", roots)
        self.assertIn("document", roots.values())

    def archive(self, xml):
        folder = xml.with_suffix("")
        path = self.root / "проверка.zip"
        with ZipFile(path, "w") as archive:
            archive.write(xml, ".xml")
            for file in folder.rglob("*"):
                if file.is_file():
                    archive.write(file, file.relative_to(folder).as_posix())
        return path

    def test_auto_inherits_version_from_extracted_bsl_and_layout_file(self):
        src = Path(self.api.sources(self.spec, "original", xml_version="2.20")["xml"])
        self.assert_tree(src, "2.20")
        archive = self.archive(src)
        with ZipFile(archive) as z:
            self.assertEqual(archive_info(z)["xml_version"], "2.20")
        for item in [src, archive, src.with_suffix("") / "Forms/Форма/Ext/Form.xml"]:
            extracted = self.api.form_to_bsl(item)
            self.assertEqual(extracted["xml_version"], "2.20")
            self.assertEqual(parse(bsl_to_xml(extracted["bsl"])).get("version"), "2.20")
        self.assertEqual(self.api.template_read(archive)["xml_version"], "2.20")
        self.api.form_to_bsl(archive, output="Разметка.bsl")
        form = self.spec["forms"][0]
        del form["layout"]
        form["layout_file"] = "Разметка.bsl"
        self.assertEqual(self.api.check(self.spec)["xml_version"], "2.20")
        self.assertEqual(self.api.form_to_bsl(self.spec, "Еще")["xml_version"], "2.20")
        self.assertEqual(self.api.template_read(self.spec)["xml_version"], "2.20")
        self.assert_tree(Path(self.api.sources(self.spec, "copy")["xml"]), "2.20")
        built = self.api.build(self.spec)
        self.assertEqual(built["source_xml_version"], "2.20")
        self.assertEqual(built["native_xml_version"], "2.19")
        self.assertTrue(built["warnings"])
        code = self.api.form_to_bsl(built["epf"], xml_version="2.20")["bsl"]
        self.assertEqual(parse(bsl_to_xml(code)).get("version"), "2.20")

    def test_project_override_and_report(self):
        self.spec.update(kind="erf", xml_version="2.20")
        self.spec["templates"].append({"name": "Схема", "skd": {"query": "ВЫБРАТЬ 1 КАК Номер"}})
        self.spec["forms"][0]["layout"] = self.spec["forms"][0]["layout"].replace(
            "ВнешняяОбработкаОбъект.", "ВнешнийОтчетОбъект."
        )
        self.assert_tree(Path(self.api.sources(self.spec, "report")["xml"]), "2.20")
        self.assert_tree(Path(self.api.sources(self.spec, "older", "2.19")["xml"]), "2.19")
        self.assertEqual(self.api.check(self.spec)["xml_version"], "2.20")
        self.assertEqual(self.api.build(self.spec)["source_xml_version"], "2.20")
        for value in (2.20, "bad", "2.20.1", ""):
            with self.assertRaises(ValueError):
                self.api.check(dict(self.spec, xml_version=value))

    def test_mixed_versions_and_control_archive(self):
        xml = Path(self.api.sources(self.spec, "mixed")["xml"])
        self.assert_tree(xml, "2.19")
        xml.write_bytes(xml.read_bytes().replace(b'version="2.19"', b'version="2.20"'))
        result = self.api.form_to_bsl(xml)
        self.assertEqual(result["xml_version"], "2.20")
        self.assertTrue(result["warnings"])
        with ZipFile(self.archive(xml)) as z, self.assertRaisesRegex(ValueError, "2.20.*2.19"):
            archive_info(z)

    def test_detect_platform_target_before_import(self):
        platform = self.api.platform
        folder = self.root / "work"
        folder.mkdir()
        src = Path(self.api.sources(self.spec, "work/xml")["xml"])
        document = src.with_suffix("") / "Templates/Расчет/Ext/Template.xml"
        before = document.read_bytes()
        dest = folder / "test.epf"

        def run(exe, work, *args):
            if args[0] == "--version":
                return "другая версия"
            if args[:2] == ("config", "import"):
                self.assert_tree(src, "2.20")
                dest.write_bytes(b"test")

        with (
            patch.object(platform, "executable", return_value="ibcmd"),
            patch("konstruktor.platform.run", side_effect=run),
            patch("konstruktor.platform.probe_version", return_value="2.20") as probe,
        ):
            platform.export(folder, dest, src, auto_xml=True)
            probe.assert_called_once()
        self.assertEqual(document.read_bytes(), before)

    def test_strict_version_mismatch_does_not_replace_file(self):
        api = Service(self.root, backend="ibcmd")
        old = self.root / "старый.epf"
        old.write_bytes(b"original")

        def changed(work, binary, source, **kwargs):
            binary.write_bytes(b"changed")
            self.assertFalse(kwargs["auto_xml"])
            return dict(self.api.check(self.spec), xml_version="2.19", import_xml_version="2.20")

        with (
            patch.object(api.platform, "execute", side_effect=changed),
            self.assertRaisesRegex(ValueError, "2.20.*2.19"),
        ):
            api.build(self.spec, old, force=True, xml_version="2.20")
        self.assertEqual(old.read_bytes(), b"original")
