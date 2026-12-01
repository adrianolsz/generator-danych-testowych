"""Generator plików testowych o dokładnie zadanym rozmiarze (co do bajta).

Każdy format jest poprawnym plikiem (otwiera się w typowych programach), a „nadmiar” rozmiaru
wypełniany jest w miejscu ignorowanym przez czytniki: komentarzu XML, osobnym strumieniu PDF,
dodatkowym chunku PNG, segmencie komentarza JPEG, nieskompresowanym pliku w archiwum ZIP itp.
"""
from __future__ import annotations

import io
import json
import math
import random
import struct
import zipfile
import zlib
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Callable
from xml.sax.saxutils import escape

from faker import Faker

UNITS = {"B": 1, "KB": 1024, "MB": 1024**2, "GB": 1024**3}
_ALNUM = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789"
_TEXT_TABLE = bytes(_ALNUM[i % len(_ALNUM)] for i in range(256))


class TooSmall(ValueError):
    def __init__(self, minimum: int, fmt: str):
        super().__init__(f"Najmniejszy możliwy plik {fmt.upper()} przy tych ustawieniach ma {minimum} B.")
        self.minimum = minimum


@dataclass
class FileRequest:
    fmt: str
    size: int                  # bajty
    width: int = 800
    height: int = 600
    seed: int | None = None
    compact: bool = False      # mniej treści – pozwala uzyskać mniejsze pliki


@dataclass
class FormatInfo:
    key: str
    label: str
    mime: str
    group: str
    build: Callable[["FileRequest", random.Random], bytes]
    image: bool = False


# ------------------------------------------------------------------ pomocnicze
def random_bytes(rng: random.Random, n: int) -> bytes:
    return rng.randbytes(n) if n > 0 else b""


def random_text(rng: random.Random, n: int) -> bytes:
    """Losowe znaki alfanumeryczne ASCII (bezpieczne w komentarzach XML, JSON, PDF)."""
    return random_bytes(rng, n).translate(_TEXT_TABLE)


def fit(build: Callable[[int, int], bytes], size: int, fmt: str) -> bytes:
    """Dobiera długość wypełnienia `pad` tak, by len(build(pad, extra)) == size.
    `extra` to drobna korekta (np. dodatkowe spacje) dla formatów, w których rozmiar nie rośnie liniowo."""
    base = len(build(0, 0))
    if base > size:
        raise TooSmall(base, fmt)
    pad = size - base
    for _ in range(6):
        data = build(pad, 0)
        if len(data) == size:
            return data
        pad = max(0, pad - (len(data) - size))
    for p in range(pad, max(-1, pad - 32), -1):
        length = len(build(p, 0))
        if length <= size:
            data = build(p, size - length)
            if len(data) == size:
                return data
    raise ValueError(f"Nie udało się dopasować rozmiaru pliku {fmt}.")


def _sample_people(rng: random.Random, n: int = 50) -> list[dict]:
    fake = Faker("pl_PL")
    fake.seed_instance(rng.randint(0, 2**31))
    return [{"id": i + 1, "imie": fake.first_name(), "nazwisko": fake.last_name(),
             "email": f"user{i + 1}@example.com", "miasto": fake.city()} for i in range(n)]


def _header_text(req: FileRequest) -> str:
    return f"Plik testowy {req.fmt.upper()} – rozmiar {req.size} B – wygenerowano {datetime.now():%Y-%m-%d %H:%M:%S}"


# ------------------------------------------------------------------ tekstowe
def build_txt(req: FileRequest, rng: random.Random) -> bytes:
    if req.size == 0:
        return b""
    fake = Faker("pl_PL")
    fake.seed_instance(rng.randint(0, 2**31))
    block = ("\n".join([_header_text(req), ""] + [fake.paragraph(nb_sentences=6) for _ in range(40)]) + "\n").encode("utf-8")
    data = (block * (req.size // len(block) + 1))[:req.size]
    try:
        data.decode("utf-8")
    except UnicodeDecodeError as e:  # ucięty znak wielobajtowy na końcu
        data = data[:e.start] + b" " * (req.size - e.start)
    return data


def build_bin(req: FileRequest, rng: random.Random) -> bytes:
    return random_bytes(rng, req.size)


def build_csv(req: FileRequest, rng: random.Random) -> bytes:
    people = _sample_people(rng)
    header = "\N{BYTE ORDER MARK}id;imie;nazwisko;email;miasto;uwagi\r\n".encode("utf-8")
    if len(header) + 20 > req.size:
        raise TooSmall(len(header) + 20, "csv")
    chunks, total, i = [header], len(header), 0
    while True:
        p = people[i % len(people)]
        line = f'{i + 1};{p["imie"]};{p["nazwisko"]};user{i + 1}@example.com;{p["miasto"]};\r\n'.encode("utf-8")
        if total + len(line) > req.size:
            break
        chunks.append(line)
        total += len(line)
        i += 1
    remaining = req.size - total
    if i == 0:  # brak miejsca na pełny wiersz – jeden wiersz z samą kolumną uwag
        chunks.append(b";;;;;" + b"x" * (remaining - 7) + b"\r\n")
    else:
        chunks[-1] = chunks[-1][:-2] + random_text(rng, remaining) + b"\r\n"
    return b"".join(chunks)


def build_json(req: FileRequest, rng: random.Random) -> bytes:
    people = _sample_people(rng)
    head = '{\n  "opis": "' + _header_text(req) + '",\n  "rekordy": [\n'
    tail_fmt = '\n  ],\n  "wypelnienie": "{pad}"\n}}\n'
    base = len(head.encode()) + len(tail_fmt.format(pad="").encode())
    if base > req.size:
        raise TooSmall(base, "json")
    items, total, i = [], base, 0
    while True:
        p = dict(people[i % len(people)], id=i + 1, email=f"user{i + 1}@example.com")
        item = ("    " + json.dumps(p, ensure_ascii=False)).encode("utf-8")
        sep = 2 if items else 0  # ",\n"
        if total + len(item) + sep > req.size or i > 200_000:
            break
        items.append(item)
        total += len(item) + sep
        i += 1
    pad = random_text(rng, req.size - total).decode()
    return head.encode() + b",\n".join(items) + tail_fmt.format(pad=pad).encode()


def _xml_like(prefix: bytes, suffix: bytes, size: int, fmt: str, rng: random.Random) -> bytes:
    """Wypełnienie jako komentarz <!-- ... --> (lub same znaki nowej linii, gdy brakuje < 10 B)."""
    remaining = size - len(prefix) - len(suffix)
    if remaining < 0:
        raise TooSmall(len(prefix) + len(suffix), fmt)
    if remaining < 10:
        return prefix + b"\n" * remaining + suffix
    return prefix + b"<!-- " + random_text(rng, remaining - 10) + b" -->\n" + suffix


def build_xml(req: FileRequest, rng: random.Random) -> bytes:
    people = _sample_people(rng, 2 if req.compact else 10)
    rows = "".join(
        f'  <osoba id="{p["id"]}">\n    <imie>{escape(p["imie"])}</imie>\n    <nazwisko>{escape(p["nazwisko"])}</nazwisko>\n'
        f'    <email>{p["email"]}</email>\n    <miasto>{escape(p["miasto"])}</miasto>\n  </osoba>\n' for p in people)
    prefix = f'<?xml version="1.0" encoding="UTF-8"?>\n<!-- {_header_text(req)} -->\n<osoby>\n{rows}'.encode()
    return _xml_like(prefix, b"</osoby>\n", req.size, "xml", rng)


def build_html(req: FileRequest, rng: random.Random) -> bytes:
    people = _sample_people(rng, 2 if req.compact else 10)
    rows = "".join(f"<tr><td>{p['id']}</td><td>{escape(p['imie'])}</td><td>{escape(p['nazwisko'])}</td>"
                   f"<td>{p['email']}</td><td>{escape(p['miasto'])}</td></tr>\n" for p in people)
    prefix = ('<!doctype html>\n<html lang="pl">\n<head><meta charset="utf-8"><title>Plik testowy</title></head>\n<body>\n'
              f"<h1>{escape(_header_text(req))}</h1>\n<table border=\"1\">\n"
              "<tr><th>ID</th><th>Imię</th><th>Nazwisko</th><th>E-mail</th><th>Miasto</th></tr>\n"
              f"{rows}</table>\n").encode()
    return _xml_like(prefix, b"</body>\n</html>\n", req.size, "html", rng)


def build_svg(req: FileRequest, rng: random.Random) -> bytes:
    w, h = req.width, req.height
    prefix = (f'<?xml version="1.0" encoding="UTF-8"?>\n<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">\n'
              f'<defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#3b82f6"/><stop offset="1" stop-color="#a855f7"/></linearGradient></defs>\n'
              f'<rect width="{w}" height="{h}" fill="url(#g)"/>\n'
              f'<text x="50%" y="50%" font-family="sans-serif" font-size="{max(12, w // 25)}" fill="#fff" text-anchor="middle">TEST SVG {w}×{h}</text>\n').encode()
    return _xml_like(prefix, b"</svg>\n", req.size, "svg", rng)


# ------------------------------------------------------------------ PDF
def build_pdf(req: FileRequest, rng: random.Random) -> bytes:
    line1 = "Plik testowy PDF"
    line2 = f"Rozmiar: {req.size} B ({req.size / 1024 / 1024:.2f} MB)"
    line3 = f"Wygenerowano: {datetime.now():%Y-%m-%d %H:%M:%S}"
    content = (f"BT /F1 28 Tf 72 760 Td ({line1}) Tj ET\n"
               f"BT /F1 14 Tf 72 720 Td ({line2}) Tj ET\n"
               f"BT /F1 14 Tf 72 700 Td ({line3}) Tj ET\n").encode("latin-1")
    pad_cache: dict[int, bytes] = {}

    def build(pad: int, extra: int) -> bytes:
        if pad not in pad_cache:
            pad_cache.clear()
            pad_cache[pad] = random_bytes(rng, pad)
        objects = [
            b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
            b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
        ]
        if pad:  # nieużywany strumień z wypełnieniem – czytniki go pomijają
            objects.append(b"<< /Length %d >>\nstream\n" % pad + pad_cache[pad] + b"\nendstream")
        out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
        offsets = []
        for n, obj in enumerate(objects, 1):
            offsets.append(len(out))
            out += b"%d 0 obj\n" % n + obj + b"\nendobj\n"
        xref = len(out)
        out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
        for off in offsets:
            out += b"%010d 00000 n \n" % off
        out += b"trailer\n<< /Size %d /Root 1 0 R >>\n" % (len(objects) + 1)
        out += b" " * extra
        out += b"startxref\n%d\n%%%%EOF\n" % xref
        return bytes(out)

    return fit(build, req.size, "pdf")


# ------------------------------------------------------------------ obrazy
def _base_image(req: FileRequest, rng: random.Random):
    from PIL import Image, ImageDraw, ImageFont

    w, h = req.width, req.height
    hue = rng.randint(0, 255)
    gradient = Image.linear_gradient("L").resize((w, h))
    img = Image.merge("RGB", (gradient, Image.new("L", (w, h), hue), gradient.transpose(Image.Transpose.FLIP_LEFT_RIGHT)))
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.load_default(size=max(10, min(w, h) // 10))
    except TypeError:
        font = ImageFont.load_default()
    label = f"TEST {req.fmt.upper()}\n{w}×{h}\n{_human(req.size)}"
    draw.multiline_text((w / 2, h / 2), label, fill="white", font=font, anchor="mm", align="center",
                        stroke_width=2, stroke_fill="black")
    return img


def _human(n: int) -> str:
    for unit in ("GB", "MB", "KB"):
        if n >= UNITS[unit]:
            return f"{n / UNITS[unit]:.2f} {unit}"
    return f"{n} B"


def _encode(img, fmt: str) -> bytes:
    from PIL import Image

    buf = io.BytesIO()
    if fmt == "jpg":
        img.save(buf, "JPEG", quality=85)
    elif fmt == "gif":
        img.convert("P", palette=Image.Palette.ADAPTIVE, colors=64).save(buf, "GIF")
    elif fmt == "tiff":
        img.save(buf, "TIFF", compression="tiff_deflate")
    elif fmt == "webp":
        exif = Image.Exif()
        exif[0x010E] = "Plik testowy"  # EXIF wymusza rozszerzony format VP8X, który dopuszcza dodatkowe chunki
        img.save(buf, "WEBP", quality=80, exif=exif.tobytes())
    else:
        img.save(buf, fmt.upper())
    return buf.getvalue()


def _png_pad(base: bytes, pad: int, rng: random.Random) -> bytes:
    if pad == 0:
        return base
    iend = base.rindex(b"IEND") - 4
    if pad < 12:  # za mało na chunk – dopisujemy po IEND (czytniki ignorują)
        return base + random_bytes(rng, pad)
    data = random_bytes(rng, pad - 12)
    ctype = b"paDd"  # prywatny chunk pomocniczy – czytniki go pomijają
    chunk = struct.pack(">I", len(data)) + ctype + data + struct.pack(">I", zlib.crc32(ctype + data) & 0xFFFFFFFF)
    return base[:iend] + chunk + base[iend:]


def _jpg_pad(base: bytes, pad: int, rng: random.Random) -> bytes:
    if pad == 0:
        return base
    if pad < 4:
        return base + random_bytes(rng, pad)
    n = math.ceil(pad / 65537)
    sizes = [pad // n] * n
    for i in range(pad % n):
        sizes[i] += 1
    segments = b"".join(b"\xff\xfe" + struct.pack(">H", s - 2) + random_text(rng, s - 4) for s in sizes)
    return base[:2] + segments + base[2:]  # zaraz po SOI


def _gif_pad(base: bytes, pad: int, rng: random.Random) -> bytes:
    if pad == 0:
        return base
    s = pad - 3  # 0x21 0xFE ... 0x00
    if s < 0 or s == 1:
        return base + random_bytes(rng, pad)  # za mało miejsca na blok komentarza
    k, r = divmod(s, 256)
    blocks = [255] * k
    if r == 1:
        blocks[-1] = 254
        blocks.append(1)
    elif r:
        blocks.append(r - 1)
    body = b"".join(bytes([n]) + random_text(rng, n) for n in blocks)
    return base[:-1] + b"\x21\xfe" + body + b"\x00" + base[-1:]  # przed znacznikiem końca 0x3B


def _bmp_pad(base: bytes, pad: int, rng: random.Random) -> bytes:
    if pad == 0:
        return base
    offset = struct.unpack_from("<I", base, 10)[0]
    out = bytearray(base[:offset] + bytes(pad) + base[offset:])
    struct.pack_into("<I", out, 2, len(out))
    struct.pack_into("<I", out, 10, offset + pad)
    return bytes(out)


def _webp_pad(base: bytes, pad: int, rng: random.Random) -> bytes:
    if pad == 0:
        return base
    if pad % 2:
        raise ValueError("Plik WEBP musi mieć parzystą liczbę bajtów (wymóg formatu RIFF). Podaj rozmiar o 1 B większy lub mniejszy.")
    if pad < 8:
        raise ValueError(f"WEBP: najbliższe możliwe rozmiary to {len(base)} B lub {len(base) + 8} B i więcej.")
    out = base + b"PADD" + struct.pack("<I", pad - 8) + random_bytes(rng, pad - 8)
    return out[:4] + struct.pack("<I", len(out) - 8) + out[8:]


IMAGE_PADDERS = {"png": _png_pad, "jpg": _jpg_pad, "gif": _gif_pad, "bmp": _bmp_pad, "webp": _webp_pad,
                 "tiff": lambda b, p, r: b + random_bytes(r, p)}


def build_image(req: FileRequest, rng: random.Random) -> bytes:
    base = _encode(_base_image(req, rng), req.fmt)
    if len(base) > req.size:
        raise TooSmall(len(base), req.fmt)
    return IMAGE_PADDERS[req.fmt](base, req.size - len(base), rng)


# ------------------------------------------------------------------ audio
def build_wav(req: FileRequest, rng: random.Random) -> bytes:
    """WAV 8-bit mono 8 kHz z tonem 440 Hz – długość dźwięku wynika z rozmiaru."""
    n = req.size - 44
    if n < 1:
        raise TooSmall(45, "wav")
    rate = 8000
    period = bytes(int(128 + 100 * math.sin(2 * math.pi * 440 * i / rate)) for i in range(rate))
    data = (period * (n // rate + 1))[:n]
    header = b"RIFF" + struct.pack("<I", 36 + n) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 1, rate, rate, 1, 8)
    return header + b"data" + struct.pack("<I", n) + data


# ------------------------------------------------------------------ archiwa i Office
_FIXED_DATE = (2024, 1, 1, 0, 0, 0)


def _zip(entries: list[tuple[str, bytes, bool]]) -> bytes:
    """entries: (nazwa, dane, kompresuj?)."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, data, compress in entries:
            info = zipfile.ZipInfo(name, _FIXED_DATE)
            info.compress_type = zipfile.ZIP_DEFLATED if compress else zipfile.ZIP_STORED
            zf.writestr(info, data)
    return buf.getvalue()


def build_zip(req: FileRequest, rng: random.Random) -> bytes:
    readme = (_header_text(req) + "\nArchiwum zawiera przykładowe pliki tekstowe i plik losowych danych.\n").encode()
    sample = json.dumps(_sample_people(rng, 5), ensure_ascii=False, indent=2).encode()
    fixed = [("README.txt", readme, True), ("dane/osoby.json", sample, True)]
    return _fit_optional(lambda p, e: _zip(fixed + ([("dane/losowe.bin", random_bytes(rng, p + e - 1), False)] if p else [])),
                         req.size, "zip")


def _ooxml_comment(pad: int, rng: random.Random, enabled: bool) -> bytes:
    return (b"<!-- " + random_text(rng, pad) + b" -->") if enabled else b""


DOCX_CT = b'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>'''
DOCX_RELS = b'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>'''


def build_docx(req: FileRequest, rng: random.Random) -> bytes:
    fake = Faker("pl_PL")
    fake.seed_instance(rng.randint(0, 2**31))

    def para(text: str, bold: bool = False, size: int | None = None) -> str:
        rpr = "<w:rPr>" + ("<w:b/>" if bold else "") + (f'<w:sz w:val="{size}"/>' if size else "") + "</w:rPr>"
        return f'<w:p><w:r>{rpr}<w:t xml:space="preserve">{escape(text)}</w:t></w:r></w:p>'

    body = para("Dokument testowy", bold=True, size=40) + para(_header_text(req)) + "".join(
        para(fake.paragraph(nb_sentences=5)) for _ in range(1 if req.compact else 5))
    head = b'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
    doc = ('<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
           + body + '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/></w:sectPr></w:body></w:document>').encode()

    def build(pad: int, extra: int) -> bytes:
        document = head + _ooxml_comment(pad - 1 + extra, rng, pad > 0) + doc
        return _zip([("[Content_Types].xml", DOCX_CT, True), ("_rels/.rels", DOCX_RELS, True),
                     ("word/document.xml", document, False)])
    return _fit_optional(build, req.size, "docx")


XLSX_CT = b'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/><Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/></Types>'''
XLSX_RELS = b'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>'''
XLSX_WORKBOOK = b'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Dane" sheetId="1" r:id="rId1"/></sheets></workbook>'''
XLSX_WB_RELS = b'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/><Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>'''
XLSX_STYLES = b'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><fonts count="1"><font><sz val="11"/><name val="Calibri"/></font></fonts><fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills><borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders><cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs><cellXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/></cellXfs></styleSheet>'''


def build_xlsx(req: FileRequest, rng: random.Random) -> bytes:
    people = _sample_people(rng, 3 if req.compact else 30)
    cols = ["id", "imie", "nazwisko", "email", "miasto"]

    def cell(ref: str, value) -> str:
        if isinstance(value, int):
            return f'<c r="{ref}"><v>{value}</v></c>'
        return f'<c r="{ref}" t="inlineStr"><is><t>{escape(str(value))}</t></is></c>'

    rows = ['<row r="1">' + "".join(cell(f"{'ABCDE'[i]}1", c) for i, c in enumerate(["ID", "Imię", "Nazwisko", "E-mail", "Miasto"])) + "</row>"]
    for r, p in enumerate(people, 2):
        rows.append(f'<row r="{r}">' + "".join(cell(f"{'ABCDE'[i]}{r}", p[c]) for i, c in enumerate(cols)) + "</row>")
    head = b'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
    sheet = ('<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
             + "".join(rows) + "</sheetData></worksheet>").encode()

    def build(pad: int, extra: int) -> bytes:
        return _zip([("[Content_Types].xml", XLSX_CT, True), ("_rels/.rels", XLSX_RELS, True),
                     ("xl/workbook.xml", XLSX_WORKBOOK, True), ("xl/_rels/workbook.xml.rels", XLSX_WB_RELS, True),
                     ("xl/styles.xml", XLSX_STYLES, True),
                     ("xl/worksheets/sheet1.xml", head + _ooxml_comment(pad - 1 + extra, rng, pad > 0) + sheet, False)])
    return _fit_optional(build, req.size, "xlsx")


def _fit_optional(build: Callable[[int, int], bytes], size: int, fmt: str) -> bytes:
    """build(0, 0) = plik bez elementu wypełniającego; build(p >= 1, e) = z elementem o rozmiarze zależnym od p.
    Element ma stały narzut (nagłówek wpisu ZIP, znaczniki komentarza), więc najmniejszy plik z nim
    jest większy od pliku bez niego – rozmiary pomiędzy są nieosiągalne."""
    plain = build(0, 0)
    if len(plain) == size:
        return plain
    minimum = len(build(1, 0))
    if size < minimum:
        if size < len(plain):
            raise TooSmall(len(plain), fmt)
        raise ValueError(f"{fmt.upper()}: możliwe rozmiary to {len(plain)} B albo co najmniej {minimum} B.")
    return fit(lambda p, e: build(p + 1, e), size, fmt)


# ------------------------------------------------------------------ katalog formatów
FORMATS: dict[str, FormatInfo] = {f.key: f for f in [
    FormatInfo("pdf", "PDF", "application/pdf", "Dokumenty", build_pdf),
    FormatInfo("docx", "Word (DOCX)", "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "Dokumenty", build_docx),
    FormatInfo("xlsx", "Excel (XLSX)", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "Dokumenty", build_xlsx),
    FormatInfo("txt", "Tekst (TXT)", "text/plain; charset=utf-8", "Dokumenty", build_txt),
    FormatInfo("csv", "CSV", "text/csv; charset=utf-8", "Dane", build_csv),
    FormatInfo("json", "JSON", "application/json", "Dane", build_json),
    FormatInfo("xml", "XML", "application/xml", "Dane", build_xml),
    FormatInfo("html", "HTML", "text/html; charset=utf-8", "Dane", build_html),
    FormatInfo("jpg", "JPG", "image/jpeg", "Obrazy", build_image, image=True),
    FormatInfo("png", "PNG", "image/png", "Obrazy", build_image, image=True),
    FormatInfo("gif", "GIF", "image/gif", "Obrazy", build_image, image=True),
    FormatInfo("bmp", "BMP", "image/bmp", "Obrazy", build_image, image=True),
    FormatInfo("webp", "WEBP", "image/webp", "Obrazy", build_image, image=True),
    FormatInfo("tiff", "TIFF", "image/tiff", "Obrazy", build_image, image=True),
    FormatInfo("svg", "SVG", "image/svg+xml", "Obrazy", build_svg, image=True),
    FormatInfo("wav", "WAV (dźwięk)", "audio/wav", "Inne", build_wav),
    FormatInfo("zip", "ZIP", "application/zip", "Inne", build_zip),
    FormatInfo("bin", "BIN (losowe bajty)", "application/octet-stream", "Inne", build_bin),
]}


@dataclass
class GeneratedFile:
    data: bytes
    notes: list[str]


def generate_file(req: FileRequest) -> GeneratedFile:
    """Generuje plik; gdy zadany rozmiar jest za mały, najpierw ogranicza treść, a w obrazach zmniejsza wymiary."""
    if req.fmt not in FORMATS:
        raise ValueError(f"Nieobsługiwany format: {req.fmt}")
    if req.size < 0:
        raise ValueError("Rozmiar nie może być ujemny.")
    info = FORMATS[req.fmt]
    notes: list[str] = []
    attempts = [req, replace(req, compact=True)]
    if info.image:
        w, h = req.width, req.height
        while w > 16 and h > 16:
            w, h = max(16, w // 2), max(16, h // 2)
            attempts.append(replace(req, width=w, height=h, compact=True))
    smallest: TooSmall | None = None
    for attempt in attempts:
        try:
            data = info.build(attempt, random.Random(req.seed))
        except TooSmall as e:
            if smallest is None or e.minimum < smallest.minimum:
                smallest = e
            continue
        if info.image and (attempt.width, attempt.height) != (req.width, req.height):
            notes.append(f"Wymiary zmniejszone do {attempt.width}×{attempt.height}, aby zmieścić się w zadanym rozmiarze.")
        elif attempt.compact:
            notes.append("Ograniczono przykładową treść, aby zmieścić się w zadanym rozmiarze.")
        assert len(data) == req.size, f"{req.fmt}: {len(data)} != {req.size}"
        return GeneratedFile(data, notes)
    raise smallest  # type: ignore[misc]
