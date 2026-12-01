"""Generator danych testowych – aplikacja FastAPI (UI + REST API)."""
from __future__ import annotations

import base64
import secrets
from contextlib import asynccontextmanager
from datetime import date, datetime
from pathlib import Path
from typing import Literal
from urllib.parse import quote

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field

from . import db
from .config import settings
from .exporters import EXPORT_FORMATS, export
from .files.generator import FORMATS, UNITS, FileRequest, TooSmall, generate_file
from .generators import edge_cases
from .generators.registry import FIELDS, Options, field_catalog, generate_records, generate_values, sync_person
from .validators import VALIDATORS, validate

BASE_DIR = Path(__file__).resolve().parent


@asynccontextmanager
async def lifespan(_: FastAPI):
    db.init_db()
    yield


app = FastAPI(
    title="Generator danych testowych",
    description="Dane testowe dla testerów: polskie identyfikatory (PESEL, NIP, REGON, IBAN…), "
                "rekordy do eksportu, wartości brzegowe oraz pliki o zadanym rozmiarze.",
    version="1.0.0",
    lifespan=lifespan,
)
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
templates = Jinja2Templates(directory=BASE_DIR / "templates")


# ------------------------------------------------------------------ logowanie (opcjonalne)
@app.middleware("http")
async def basic_auth(request: Request, call_next):
    if settings.auth_enabled and request.url.path != "/health":
        ok = False
        header = request.headers.get("authorization", "")
        if header.lower().startswith("basic "):
            try:
                user, _, pwd = base64.b64decode(header[6:]).decode("utf-8").partition(":")
                ok = secrets.compare_digest(user, settings.auth_user) & secrets.compare_digest(pwd, settings.auth_password)
            except Exception:  # noqa: BLE001 – zły nagłówek = brak dostępu
                ok = False
        if not ok:
            return Response("Wymagane logowanie", status_code=401,
                            headers={"WWW-Authenticate": 'Basic realm="Generator danych testowych", charset="UTF-8"'})
    return await call_next(request)


def _download(data: bytes, filename: str, mime: str) -> Response:
    ascii_name = filename.encode("ascii", "replace").decode().replace("?", "_").replace('"', "_")
    return Response(data, media_type=mime, headers={
        "Content-Disposition": f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(filename)}",
        "X-File-Size": str(len(data)),
    })


def _bad_request(e: Exception):
    raise HTTPException(status_code=400, detail=str(e)) from e


# ------------------------------------------------------------------ UI
@app.get("/", response_class=HTMLResponse, include_in_schema=False)
def index(request: Request):
    return templates.TemplateResponse(request, "index.html", {
        "max_records": settings.max_records, "max_file_mb": settings.max_file_mb})


@app.get("/health", include_in_schema=False)
def health():
    return {"status": "ok"}


# ------------------------------------------------------------------ pola i generowanie
@app.get("/api/fields", tags=["Dane"], summary="Lista dostępnych pól")
def api_fields():
    return field_catalog()


class OptionsIn(BaseModel):
    min_age: int = Field(18, ge=0, le=120)
    max_age: int = Field(80, ge=0, le=120)
    date_format: Literal["iso", "pl"] = "iso"
    password_length: int = Field(12, ge=4, le=128)

    def to_options(self) -> Options:
        if self.min_age > self.max_age:
            raise HTTPException(400, "Minimalny wiek nie może być większy od maksymalnego.")
        return Options(**self.model_dump())


@app.get("/api/generate/{field}", tags=["Dane"], summary="Wygeneruj wartości jednego pola")
def api_generate(field: str, count: int = Query(1, ge=1, le=1000), invalid: bool = False, seed: int | None = None,
                 date_format: Literal["iso", "pl"] = "iso", min_age: int = 18, max_age: int = 80, password_length: int = 12):
    if field not in FIELDS:
        raise HTTPException(404, f"Nieznane pole: {field}")
    opts = OptionsIn(date_format=date_format, min_age=min_age, max_age=max_age, password_length=password_length).to_options()
    try:
        values, seed = generate_values(field, count, invalid, seed, opts)
    except ValueError as e:
        _bad_request(e)
    return {"field": field, "seed": seed, "values": values}


class PersonSyncIn(BaseModel):
    change: Literal["gender", "birth_date", "age"]
    gender: Literal["K", "M"]
    birth_date: date | None = None   # ISO
    age: int | None = Field(None, ge=0, le=120)
    first_name: str = ""
    last_name: str = ""
    date_format: Literal["iso", "pl"] = "iso"


@app.post("/api/person/sync", tags=["Dane"], summary="Przelicz pola powiązane po zmianie płci / daty urodzenia / wieku")
def api_person_sync(body: PersonSyncIn):
    try:
        return sync_person(body.change, body.gender, body.birth_date, body.age, body.first_name, body.last_name,
                           Options(date_format=body.date_format))
    except ValueError as e:
        _bad_request(e)


class FieldSpec(BaseModel):
    key: str
    invalid: bool = False


class RecordsIn(BaseModel):
    fields: list[FieldSpec] = Field(..., min_length=1)
    count: int = Field(10, ge=1)
    seed: int | None = None
    options: OptionsIn = OptionsIn()


class ExportIn(RecordsIn):
    format: Literal["csv", "json", "xlsx", "sql"] = "csv"
    headers: Literal["keys", "labels"] = "keys"
    delimiter: Literal[";", ",", "\t", "|"] = ";"
    table: str = "test_data"


def _records(body: RecordsIn):
    if body.count > settings.max_records:
        raise HTTPException(400, f"Maksymalna liczba rekordów to {settings.max_records}.")
    try:
        return generate_records([(f.key, f.invalid) for f in body.fields], body.count, body.seed, body.options.to_options())
    except ValueError as e:
        _bad_request(e)


@app.post("/api/records", tags=["Dane"], summary="Wygeneruj rekordy (JSON)")
def api_records(body: RecordsIn):
    rows, seed = _records(body)
    return {"seed": seed, "columns": [{"key": f.key, "label": FIELDS[f.key].label} for f in body.fields], "rows": rows}


@app.post("/api/export", tags=["Dane"], summary="Wygeneruj rekordy i pobierz plik")
def api_export(body: ExportIn):
    rows, seed = _records(body)
    keys = [f.key for f in body.fields]
    try:
        data = export(rows, keys, [FIELDS[k].label for k in keys], body.format,
                      use_labels=body.headers == "labels", delimiter=body.delimiter, table=body.table)
    except ValueError as e:
        _bad_request(e)
    mime, ext = EXPORT_FORMATS[body.format]
    resp = _download(data, f"dane_testowe_{datetime.now():%Y%m%d_%H%M%S}.{ext}", mime)
    resp.headers["X-Seed"] = str(seed)
    return resp


# ------------------------------------------------------------------ wartości brzegowe
@app.get("/api/edge-cases/strings", tags=["Wartości brzegowe"], summary="Teksty: długości, białe znaki, Unicode, bezpieczeństwo")
def api_edge_strings(min_length: int = Query(1, ge=0), max_length: int = Query(50, ge=0, le=edge_cases.MAX_STRING)):
    return edge_cases.string_cases(min_length, max_length)


@app.get("/api/edge-cases/numbers", tags=["Wartości brzegowe"], summary="Liczby: wartości graniczne i nietypowe")
def api_edge_numbers(min_value: float = 0, max_value: float = 100, decimals: int = Query(0, ge=0, le=6)):
    if min_value > max_value:
        raise HTTPException(400, "Minimum nie może być większe od maksimum.")
    return edge_cases.number_cases(min_value, max_value, decimals)


@app.get("/api/edge-cases/dates", tags=["Wartości brzegowe"], summary="Daty: brzegowe, niepoprawne, wiek graniczny")
def api_edge_dates(age_limit: int | None = Query(None, ge=1, le=120)):
    return edge_cases.date_cases(age_limit)


# ------------------------------------------------------------------ walidator
class ValidateIn(BaseModel):
    value: str
    type: str = "auto"


@app.get("/api/validate/types", tags=["Walidator"], summary="Obsługiwane typy")
def api_validate_types():
    return [{"key": k, "label": v[0]} for k, v in VALIDATORS.items()]


@app.post("/api/validate", tags=["Walidator"], summary="Sprawdź poprawność PESEL/NIP/REGON/IBAN/karty/dokumentu")
def api_validate(body: ValidateIn):
    try:
        return validate(body.value, body.type)
    except ValueError as e:
        _bad_request(e)


# ------------------------------------------------------------------ pliki
@app.get("/api/files/formats", tags=["Pliki"], summary="Obsługiwane formaty plików")
def api_file_formats():
    return [{"key": f.key, "label": f.label, "group": f.group, "image": f.image} for f in FORMATS.values()]


@app.get("/api/files/generate", tags=["Pliki"], summary="Wygeneruj plik o dokładnym rozmiarze")
def api_file_generate(format: str, size: float = Query(..., ge=0), unit: Literal["B", "KB", "MB", "GB"] = "KB",
                      width: int = Query(800, ge=16, le=8000), height: int = Query(600, ge=16, le=8000),
                      filename: str | None = None, seed: int | None = None):
    if format not in FORMATS:
        raise HTTPException(404, f"Nieobsługiwany format: {format}")
    size_bytes = round(size * UNITS[unit])
    if size_bytes > settings.max_file_mb * UNITS["MB"]:
        raise HTTPException(400, f"Maksymalny rozmiar pliku to {settings.max_file_mb} MB.")
    try:
        result = generate_file(FileRequest(format, size_bytes, width, height, seed))
    except (TooSmall, ValueError) as e:
        _bad_request(e)
    name = (filename or "").strip() or f"plik_testowy_{size_bytes}B.{format}"
    resp = _download(result.data, name, FORMATS[format].mime)
    if result.notes:
        resp.headers["X-Note"] = quote(" ".join(result.notes))
    return resp


# ------------------------------------------------------------------ szablony
class TemplateIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    config: dict


@app.get("/api/templates", tags=["Szablony"], summary="Lista zapisanych szablonów")
def api_templates():
    return db.list_templates()


@app.post("/api/templates", tags=["Szablony"], summary="Zapisz szablon (nadpisuje o tej samej nazwie)")
def api_template_save(body: TemplateIn):
    return db.save_template(body.name.strip(), body.config)


@app.delete("/api/templates/{template_id}", tags=["Szablony"], summary="Usuń szablon")
def api_template_delete(template_id: int):
    if not db.delete_template(template_id):
        raise HTTPException(404, "Nie ma takiego szablonu.")
    return JSONResponse({"deleted": template_id})
