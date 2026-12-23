"""32-разрядный контейнер V8. Сжатие применяется к записям внешнего уровня."""

import re
import struct
import zlib

END = 0x7FFFFFFF
PAGE = 512
LIMIT = 256 * 1024**2
HEADER = re.compile(rb"\r\n([0-9a-f]{8}) ([0-9a-f]{8}) ([0-9a-f]{8}) \r\n", re.IGNORECASE)


def _page(data, capacity=0):
    size = len(data)
    capacity = max(capacity, size)
    return f"\r\n{size:08x} {capacity:08x} {END:08x} \r\n".encode("ascii") + data.ljust(
        capacity, b"\0"
    )


def pack(files, *, compress=True):
    """Формируем таблицу адресов и независимые непрерывные блоки без свободных страниц."""
    start = 16 + 31 + max(PAGE, 12 * len(files))
    table = bytearray()
    body = bytearray()
    for name, value in sorted(files.items()):
        address = start + len(body)
        # 01.01.2000, в десятитысячных долях секунды с 01.01.0001.
        timestamp = 730119 * 86400 * 10000
        info = struct.pack("<QQI", timestamp, timestamp, 0) + name.encode("utf-16-le") + bytes(4)
        body.extend(_page(info))
        table.extend(struct.pack("<III", address, start + len(body), END))
        if compress:
            compressor = zlib.compressobj(wbits=-15)
            value = compressor.compress(value) + compressor.flush()
        body.extend(_page(value, PAGE))
    header = struct.pack("<IIII", END, PAGE, len(files), 0)
    return header + _page(table, PAGE) + body


def unpack(data, *, compressed=True):
    """Читаем и многостраничные блоки платформы, оставляя всё в памяти."""
    if len(data) < 47 or data[4:8] != struct.pack("<I", PAGE) or data[12:16] != bytes(4):
        raise ValueError("Ожидается контейнер V8 с 32-разрядными адресами")
    seen = set()
    budget = LIMIT

    def read(offset, limit):
        block = bytearray()
        size = None
        while size is None or len(block) < size:
            header = HEADER.match(data, offset)
            if not header or offset in seen or offset == END:
                raise ValueError("Неверная цепочка страниц V8")
            seen.add(offset)
            length, capacity, offset = (int(x, 16) for x in header.groups())
            if size is None:
                size = length
            if size > limit or not capacity or header.end() + capacity > len(data):
                raise ValueError("Недопустимый размер блока V8")
            block.extend(data[header.end() : header.end() + min(capacity, size - len(block))])
        if offset != END:
            raise ValueError("Неверное окончание цепочки страниц V8")
        return bytes(block)

    table = read(16, 120000)
    if not table or len(table) % 12:
        raise ValueError("Повреждена таблица адресов V8")
    files = {}
    for info_addr, data_addr, marker in struct.iter_unpack("<III", table):
        info = read(info_addr, 2048)
        name = info[20:].decode("utf-16-le").rstrip("\0")
        if not name or name in files or marker != END:
            raise ValueError("Некорректная запись каталога V8")
        value = b""
        if data_addr != END:
            value = read(data_addr, LIMIT)
            if compressed:
                codec = zlib.decompressobj(-15)
                try:
                    value = codec.decompress(value, budget + 1)
                except zlib.error as exc:
                    raise ValueError(f"Ошибка сжатых данных {name}") from exc
                if not codec.eof or codec.unused_data:
                    raise ValueError(f"Повреждён или слишком велик блок {name}")
        budget -= len(value)
        if budget < 0:
            raise ValueError("Размер распакованных записей превышает 256 МиБ")
        files[name] = value
    return files
