"""Замена модуля объекта, чтение формата 8.3.27 и диагностика версии."""

import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import UUID

from konstruktor import native
from konstruktor.container import pack, unpack
from konstruktor.project import example
from konstruktor.service import Service

CODE = 'Процедура НовыйКод() Экспорт\n    Сообщить("Привет");\nКонецПроцедуры\n'


def retag(data, number):
    """Меняем только маркер версии формата, остальные записи сохраняем."""
    files = unpack(data)
    files["version"] = native.encode([[216, 0, [number, 0]]])
    root = native.decode(files["root"])[1]
    files.pop("versions")
    files["versions"] = native.versions(files, UUID(str(root)))
    return pack(files)


class PatchTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(prefix="патч 1С ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.api = Service(self.root, backend="native")
        self.built = self.api.build(example("Обмен", "Обмен с банком"))
        self.epf = Path(self.built["epf"])
        self.original = self.epf.read_bytes()

    def test_patch_module_file_and_text(self):
        (self.root / "Новый.bsl").write_text(CODE, encoding="utf-8")
        result = self.api.patch_module(self.epf, "Новый.bsl")
        dest = Path(result["epf"])
        self.assertEqual(dest.name, "Обмен_patched.epf")
        self.assertEqual(result["format"], "8.3.26")
        self.assertTrue(result["module_verified"])
        self.assertTrue(result["metadata_verified"])
        self.assertEqual(self.epf.read_bytes(), self.original)
        files = unpack(dest.read_bytes())
        _, modules = native.describe(files, ".epf")
        self.assertEqual(modules["Ext/ObjectModule.bsl"], CODE)
        before = unpack(self.original)
        changed = {k for k in before if before[k] != files[k]}
        self.assertEqual(set(before), set(files))
        self.assertEqual(changed, {native.module_entry(before)[0], "versions"})
        self.assertEqual(before["version"], files["version"])
        second = self.api.patch_module(self.epf, CODE, output="Второй.epf")
        self.assertEqual(Path(second["epf"]).read_bytes(), dest.read_bytes())
        with self.assertRaises(FileExistsError):
            self.api.patch_module(self.epf, CODE, output="Второй.epf")
        self.api.patch_module(self.epf, CODE, output="Второй.epf", force=True)
        with self.assertRaisesRegex(ValueError, "отличаться"):
            self.api.patch_module(self.epf, CODE, output="out/Обмен.epf")
        with self.assertRaisesRegex(ValueError, "расширение"):
            self.api.patch_module(self.epf, CODE, output="Второй.erf")

    def test_patch_keeps_format_27(self):
        path = self.root / "Обмен27.epf"
        path.write_bytes(retag(self.original, 80327))
        info = self.api.inspect(path)
        self.assertEqual(info["native_format"], "8.3.27")
        self.assertEqual(info["name"], "Обмен")
        self.assertIn("Ext/ObjectModule.bsl", info["modules"])
        self.assertIn("Форма", info["forms"])
        result = self.api.patch_module(path, CODE)
        self.assertEqual(result["format"], "8.3.27")
        files = unpack(Path(result["epf"]).read_bytes())
        self.assertEqual(native.decode(files["version"]), [[216, 0, [80327, 0]]])
        _, modules = native.describe(files, ".epf")
        self.assertEqual(modules["Ext/ObjectModule.bsl"], CODE)
        self.assertEqual(path.read_bytes(), retag(self.original, 80327))

    def test_format_and_corruption_errors(self):
        unknown = self.root / "НовыйФормат.epf"
        unknown.write_bytes(retag(self.original, 80328))
        with self.assertRaises(ValueError) as err:
            self.api.inspect(unknown)
        message = str(err.exception)
        self.assertIn("8.3.28", message)
        self.assertIn("8.3.26", message)
        self.assertIn("ibcmd", message)
        self.assertNotIn("Повреждён", message)
        with self.assertRaises(ValueError) as err:
            self.api.patch_module(unknown, CODE)
        self.assertIn("8.3.28", str(err.exception))
        broken = self.root / "Битый.epf"
        broken.write_bytes("это не контейнер".encode("utf-8"))
        with self.assertRaisesRegex(ValueError, "Повреждён контейнер"):
            self.api.inspect(broken)
        with self.assertRaisesRegex(ValueError, "Повреждён контейнер"):
            self.api.patch_module(broken, CODE)

    def test_no_object_module(self):
        spec = example("БезМодуля")
        spec.pop("object_module", None)
        spec.pop("object_module_file", None)
        built = self.api.build(spec)
        with self.assertRaisesRegex(ValueError, "нет модуля объекта"):
            self.api.patch_module(built["epf"], CODE)

    def test_cli_stdin(self):
        result = subprocess.run(
            [
                sys.executable, "-I", "-X", "utf8", "-m", "konstruktor",
                "patch_module", str(self.epf), "-", "-o", "Изstdin.epf",
            ],
            input=CODE.encode("utf-8"),
            capture_output=True,
            cwd=self.root,
            timeout=120,
        )
        self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8", "replace"))
        self.assertTrue((self.root / "Изstdin.epf").is_file())


if __name__ == "__main__":
    unittest.main()
