"""Дополнение синтаксиса bsl-trans-form без изменения глобальных таблиц библиотеки."""

from copy import copy

from bsl_trans_form import bsl_to_xml as compile_form
from bsl_trans_form import xml_to_bsl as export_form
from bsl_trans_form.compiler import Builder
from bsl_trans_form.exporter import Writer
from bsl_trans_form.names import PROPS
from bsl_trans_form.schema import ordering
from bsl_trans_form.syntax import Parser, Ref
from bsl_trans_form.verify import compare_xml
from bsl_trans_form.xmlio import FormError, ensure, read_form

from . import choices, pictures


class LayoutBuilder(Builder):
    def invoke(self, call, hint):
        owner, sep, tail = call.name.rpartition(".списоквыбора.добавить")
        if sep and not tail:
            node = self.resolve(owner)
            if node.tag not in choices.TAGS:
                raise FormError(f"У {node.tag} нет списка выбора")
            ensure(node, "ChoiceList").append(choices.from_call(call))
            return
        super().invoke(call, hint)

    def assign(self, target, expr, hint):
        owner, sep, key = target.rpartition(".")
        if sep and key in ("listchoicemode", "listchoisemode"):
            target = owner + "." + PROPS["ListChoiceMode"].casefold()
            if isinstance(expr, Ref) and expr.name in ("true", "false"):
                expr = Ref("истина" if expr.name == "true" else "ложь")
        if (
            key in ("картинка", "картинкашапки")
            and isinstance(expr, Ref)
            and expr.name in pictures.BY_NAME
        ):
            expr = pictures.BY_NAME[expr.name]
        super().assign(target, expr, hint)


def bsl_to_xml(source):
    if isinstance(source, bytes):
        source = source.decode("utf-8-sig")
    if not any(
        k in source.casefold()
        for k in (
            "списоквыбора",
            "listchoicemode",
            "listchoisemode",
            "библиотекакартинок.",
            "picturelib.",
            "stdpicture.",
        )
    ):
        return compile_form(source)
    parser = Parser(source)
    builder = LayoutBuilder(*parser.header())
    try:
        for line, target, value, hint in parser.statements():
            try:
                if target:
                    builder.assign(target, value, hint)
                else:
                    builder.invoke(value, hint)
            except (ValueError, OverflowError) as exc:
                raise FormError(f"Строка {line}: {exc}") from exc
        return builder.finish()
    except (TypeError, KeyError, AttributeError, IndexError) as exc:
        raise FormError(f"Повреждены данные формы: {exc}") from exc


class LayoutWriter(Writer):
    choice_owner = None

    def hint(self, node, meta):
        # Порядок свойств в выгрузке платформы может отличаться от схемы библиотеки.
        if node is self.choice_owner and self.choice_order != sorted(
            self.choice_order, key=ordering(node.tag)
        ):
            meta["order"] = self.choice_order
        return super().hint(node, meta)

    def objects(self, node, var, decl, level=1, kind=None):
        items = node.find("ChoiceList")
        if items is None or node.tag not in choices.TAGS:
            return super().objects(node, var, decl, level, kind)
        stripped = copy(node)
        stripped.remove(items)
        self.choice_owner = stripped
        self.choice_order = [child.tag for child in node]
        super().objects(stripped, var, decl, level, kind)
        self.block(choices.statements(items, var), level)


def xml_to_bsl(source):
    if (b"ChoiceList" if isinstance(source, bytes) else "ChoiceList") in source:
        try:
            code = LayoutWriter(False).render(read_form(source))
            # Для нестандартных списков оставляем исходный XML в @data bsl-trans-form.
            compare_xml(source, bsl_to_xml(code))
        except (ValueError, TypeError, IndexError, OverflowError):
            pass
        else:
            return code
    return export_form(source)
