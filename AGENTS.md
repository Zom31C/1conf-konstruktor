# 1conf-konstruktor

Для создания внешней обработки 1С открой [инструкцию агента](skills/1conf-konstruktor/SKILL.md). Проекты для локального MCP находятся в `work/`. При отсутствии сервера используй `1conf-konstruktor.cmd` из корня проекта.

При изменении самого конструктора проверяй его командой `.\.venv\Scripts\python.exe -X utf8 -m unittest discover -s tests -v`. Для проверки реальной сборки и чтения EPF установи в процессе теста `TEST_IBCMD=1`.
