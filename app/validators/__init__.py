"""Walidatory – wspólny punkt wejścia z autodetekcją typu."""
from __future__ import annotations

import re

from .finance import validate_card, validate_iban
from .polish import validate_id_card, validate_nip, validate_passport, validate_pesel, validate_regon

VALIDATORS = {
    "pesel": ("PESEL", validate_pesel),
    "nip": ("NIP", validate_nip),
    "regon": ("REGON", validate_regon),
    "iban": ("IBAN / NRB", validate_iban),
    "card": ("Karta płatnicza", validate_card),
    "id_card": ("Dowód osobisty", validate_id_card),
    "passport": ("Paszport", validate_passport),
}


def detect_type(value: str) -> str | None:
    v = re.sub(r"[\s-]", "", value.strip().upper())
    if re.fullmatch(r"[A-Z]{3}\d{6}", v):
        return "id_card"
    if re.fullmatch(r"[A-Z]{2}\d{7}", v):
        return "passport"
    if re.fullmatch(r"[A-Z]{2}\d{2}[A-Z0-9]{10,30}", v) or re.fullmatch(r"\d{26}", v):
        return "iban"
    if v.startswith("PL") and re.fullmatch(r"PL\d{10}", v):
        return "nip"
    if re.fullmatch(r"\d{11}", v):
        return "pesel"
    if re.fullmatch(r"\d{10}", v):
        return "nip"
    if re.fullmatch(r"\d{9}|\d{14}", v):
        return "regon"
    if re.fullmatch(r"\d{12,19}", v):
        return "card"
    return None


def validate(value: str, type_: str = "auto") -> dict:
    if type_ == "auto":
        detected = detect_type(value)
        if detected is None:
            return {"type": None, "type_label": "nie rozpoznano", "valid": False,
                    "errors": ["Nie udało się rozpoznać typu. Wybierz typ ręcznie."], "info": {}}
        type_ = detected
    if type_ not in VALIDATORS:
        raise ValueError(f"Nieznany typ: {type_}")
    label, fn = VALIDATORS[type_]
    return {"type": type_, "type_label": label, **fn(value)}
