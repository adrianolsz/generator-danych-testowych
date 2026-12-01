import io
import json
import zipfile

import pytest
from PIL import Image

from app.files.generator import FORMATS, FileRequest, TooSmall, generate_file

SIZES = [4096, 10_000, 100_001, 1_048_576, 3 * 1024 * 1024 + 7]


@pytest.mark.parametrize("fmt", [f for f in FORMATS if f != "webp"])
@pytest.mark.parametrize("size", SIZES)
def test_exact_size_and_valid(fmt, size):
    data = generate_file(FileRequest(fmt, size, 400, 300, seed=1)).data
    assert len(data) == size
    if FORMATS[fmt].image and fmt != "svg":
        img = Image.open(io.BytesIO(data))
        img.load()
    elif fmt in ("docx", "xlsx", "zip"):
        assert zipfile.ZipFile(io.BytesIO(data)).testzip() is None
    elif fmt == "json":
        json.loads(data)
    elif fmt == "pdf":
        assert data.startswith(b"%PDF-") and data.rstrip().endswith(b"%%EOF")


@pytest.mark.parametrize("size", [10_000, 100_002, 2_000_000])
def test_webp_even_sizes(size):
    data = generate_file(FileRequest("webp", size, 400, 300, seed=1)).data
    assert len(data) == size
    Image.open(io.BytesIO(data)).load()


def test_webp_odd_size_rejected():
    with pytest.raises(ValueError):
        generate_file(FileRequest("webp", 100_001, 400, 300))


def test_xlsx_readable_by_openpyxl():
    import openpyxl
    data = generate_file(FileRequest("xlsx", 50_000, seed=1)).data
    wb = openpyxl.load_workbook(io.BytesIO(data))
    assert wb.active["A1"].value == "ID"


def test_small_image_is_downscaled():
    result = generate_file(FileRequest("png", 2000, 1920, 1080, seed=1))
    assert len(result.data) == 2000
    assert result.notes


def test_empty_files():
    for fmt in ("txt", "bin"):
        assert generate_file(FileRequest(fmt, 0)).data == b""


def test_too_small():
    with pytest.raises(TooSmall):
        generate_file(FileRequest("pdf", 50))
