"""Projet OCAD minimal, fabriqué octet par octet, et lecture de ce qu'il contient. Aucun vrai `.ocd` n'entre dans le dépôt."""

from __future__ import annotations

import struct

DEFINITION_NUMBERS = (
    *range(101, 105), *range(205, 209), 300, 400, 500, *range(1001, 1017), *range(2001, 2011), *range(3001, 3012),
    *range(4001, 4011), *range(5001, 5025), 6001, 6002, *range(8001, 8012), 10001, 10002, 11001, *range(12008, 12015),
    *(12000 + 100 * item + way for item in range(1, 8) for way in range(1, 9)), *range(12121, 12129),
)
"""Symboles de définition d'un projet d'OCAD 2020."""


def empty_project(
    *, version=2018, file_type=1, georef="m10000.000000\tg50.0000\tr1\tx500000\ty6829000\ta0.00000000\ti7009",
    background=True, course_symbols=True, definitions=DEFINITION_NUMBERS, strings=(), used_entries=0,
) -> bytes:
    """`used_entries` : entrées d'index déjà prises, par des objets sans rapport avec un parcours."""
    data = bytearray(64)
    struct.pack_into("<HBBH", data, 0, 0x0CAD, file_type, 0, version)

    def put(raw: bytes) -> int:
        data.extend(raw)
        return len(data) - len(raw)

    path = b"C:\\Users\\quelqu-un\\projet.ocd"
    struct.pack_into("<II", data, 36, put(path + bytes(64 - len(path))), 64)

    symbols = [(n, 2, 0) for n in definitions]
    if course_symbols:
        symbols += [(701000, 1, 0), (703000, 1, 1), (706000, 1, 2), (715000, 1, 0)]
    places = [
        put(struct.pack("<iiBBBBBBBBiIHHH", 32, n, 1, 0, 0, 0, 0, role, kind, 0, 400, 0, 0, 1, 52)) for n, role, kind in symbols
    ]
    struct.pack_into("<I", data, 8, _index(put, [struct.pack("<I", p) for p in places], 4))

    body = put(bytes(64))
    other = struct.pack("<4iIIiBBBBhhhBB", 0, 0, 0, 0, body, 64, 104000, 1, 0, 1, 1, 0, 0, 0, 0, 0)
    struct.pack_into("<I", data, 12, _index(put, [other] * used_entries, 40))

    texts = [(1039, "\t" + georef), (1030, "\tx1.000000\ty2.000000\tz0.5"), *strings]
    if background:
        texts.append((8, "carte.ocd\ts1\tr1"))
    entries = []
    for kind, text in texts:
        raw = text.encode() + b"\0"
        entries.append(struct.pack("<IIii", put(raw), len(raw), kind, 0))
    struct.pack_into("<I", data, 32, _index(put, entries, 16))
    return bytes(data)


def _index(put, entries: list[bytes], size: int) -> int:
    following = 0
    for k in reversed(range(0, max(1, len(entries)), 256)):
        block = b"".join(entries[k:k + 256])
        following = put(struct.pack("<I", following) + block + bytes(256 * size - len(block)))
    return following


def _entries(data: bytes, header_at: int, size: int):
    block = struct.unpack_from("<I", data, header_at)[0]
    while block:
        for k in range(256):
            yield block + 4 + size * k
        block = struct.unpack_from("<I", data, block)[0]


def read_strings(data: bytes, kind: int) -> list[str]:
    found = []
    for e in _entries(data, 32, 16):
        at, room, its_kind, _ = struct.unpack_from("<IIii", data, e)
        if at and its_kind == kind:
            found.append(data[at:at + room].split(b"\0")[0].decode())
    return found


def read_objects(data: bytes) -> list[tuple[int, float, float, str]]:
    """Symbole, place en millimètres et texte de chaque objet de parcours."""
    found = []
    for e in _entries(data, 12, 40):
        at, room, symbol = struct.unpack_from("<IIi", data, e + 16)
        if at and symbol >= 700000:
            n_items, _, units = struct.unpack_from("<IHH", data, at + 44)
            assert (n_items, room) == (1, 64 + 8 * units)
            x, y = (v >> 8 for v in struct.unpack_from("<ii", data, at + 56))
            box = struct.unpack_from("<4i", data, e)
            assert (box[0] >> 8) < x < (box[2] >> 8)
            assert (box[1] >> 8) < y < (box[3] >> 8)
            text = data[at + 64:at + room].decode("utf-16-le").split("\0")[0]
            found.append((symbol, x / 100, y / 100, text))
    return found
