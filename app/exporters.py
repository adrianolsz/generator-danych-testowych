"""Eksport rekordów do CSV, JSON, XLSX i SQL."""
from __future__ import annotations

import csv
import io
import json
import re

EXPORT_FORMATS = {
    "csv": ("text/csv; charset=utf-8", "csv"),
    "json": ("application/json", "json"),
    "xlsx": ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "xlsx"),
    "sql": ("application/sql; charset=utf-8", "sql"),
}


def to_csv(rows: list[dict], headers: list[str], keys: list[str], delimiter: str = ";") -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf, delimiter=delimiter, lineterminator="\r\n")
    writer.writerow(headers)
    for r in rows:
        writer.writerow([r[k] for k in keys])
    return ("\N{BYTE ORDER MARK}" + buf.getvalue()).encode("utf-8")  # BOM -> Excel poprawnie pokaże polskie znaki


def to_json(rows: list[dict], headers: list[str], keys: list[str]) -> bytes:
    data = [{h: r[k] for h, k in zip(headers, keys)} for r in rows]
    return json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")


def to_xlsx(rows: list[dict], headers: list[str], keys: list[str]) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font

    wb = Workbook(write_only=False)
    ws = wb.active
    ws.title = "Dane testowe"
    ws.append(headers)
    for cell in ws[1]:
        cell.font = Font(bold=True)
    for r in rows:
        # wszystko jako tekst – Excel nie „zje” wiodących zer w PESEL/KRS ani nie zamieni NRB na 1E+25
        ws.append([str(r[k]) for k in keys])
    for col in ws.columns:
        width = max(len(str(c.value or "")) for c in col[:200])
        ws.column_dimensions[col[0].column_letter].width = min(60, width + 2)
    ws.freeze_panes = "A2"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _sql_ident(name: str) -> str:
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name):
        raise ValueError("Nazwa tabeli może zawierać tylko litery, cyfry i podkreślenia (bez polskich znaków).")
    return name


def _sql_value(v) -> str:
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return str(v)
    return "'" + str(v).replace("'", "''") + "'"


def to_sql(rows: list[dict], keys: list[str], table: str = "test_data") -> bytes:
    table = _sql_ident(table)
    cols = ", ".join(keys)
    lines = [f"INSERT INTO {table} ({cols}) VALUES ({', '.join(_sql_value(r[k]) for k in keys)});" for r in rows]
    return ("\n".join(lines) + "\n").encode("utf-8")


def export(rows: list[dict], keys: list[str], labels: list[str], fmt: str, *,
           use_labels: bool = False, delimiter: str = ";", table: str = "test_data") -> bytes:
    headers = labels if use_labels else keys
    if fmt == "csv":
        return to_csv(rows, headers, keys, delimiter)
    if fmt == "json":
        return to_json(rows, headers, keys)
    if fmt == "xlsx":
        return to_xlsx(rows, headers, keys)
    if fmt == "sql":
        return to_sql(rows, keys, table)
    raise ValueError(f"Nieznany format eksportu: {fmt}")
