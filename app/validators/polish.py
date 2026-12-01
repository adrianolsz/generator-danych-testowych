"""Algorytmy i walidatory polskich identyfikatorów: PESEL, NIP, REGON, dowód osobisty, paszport."""
from __future__ import annotations

import re
from datetime import date

PESEL_WEIGHTS = (1, 3, 7, 9, 1, 3, 7, 9, 1, 3)
NIP_WEIGHTS = (6, 5, 7, 2, 3, 4, 5, 6, 7)
REGON9_WEIGHTS = (8, 9, 2, 3, 4, 5, 6, 7)
REGON14_WEIGHTS = (2, 4, 8, 5, 0, 9, 7, 3, 6, 1, 2, 4, 8)
# Wagi dla pełnego numeru (z cyfrą kontrolną); poprawny numer ma sumę ważoną podzielną przez 10.
ID_CARD_WEIGHTS = (7, 3, 1, 9, 7, 3, 1, 7, 3)   # AAA C DDDDD  - cyfra kontrolna na pozycji 4
PASSPORT_WEIGHTS = (7, 3, 9, 1, 7, 3, 1, 7, 3)  # AA C DDDDDD  - cyfra kontrolna na pozycji 3

# przesunięcie miesiąca -> stulecie
PESEL_MONTH_OFFSETS = {80: 1800, 0: 1900, 20: 2000, 40: 2100, 60: 2200}
PESEL_CENTURY_OFFSETS = {v // 100: k for k, v in PESEL_MONTH_OFFSETS.items()}


def result(valid: bool, errors: list[str] | None = None, **info) -> dict:
    return {"valid": valid, "errors": errors or [], "info": info}


def _digits(s: str) -> list[int]:
    return [int(c) for c in s]


def char_value(c: str) -> int:
    """Cyfra -> jej wartość, litera A-Z -> 10-35."""
    return int(c) if c.isdigit() else ord(c) - ord("A") + 10


# ---------------------------------------------------------------- PESEL
def pesel_check_digit(first10: str) -> int:
    s = sum(w * d for w, d in zip(PESEL_WEIGHTS, _digits(first10)))
    return (10 - s % 10) % 10


def pesel_encode_date(d: date) -> str:
    offset = PESEL_CENTURY_OFFSETS[d.year // 100]
    return f"{d.year % 100:02d}{d.month + offset:02d}{d.day:02d}"


def pesel_decode_date(pesel: str) -> date | None:
    yy, mm, dd = int(pesel[0:2]), int(pesel[2:4]), int(pesel[4:6])
    for offset, century in PESEL_MONTH_OFFSETS.items():
        if offset < mm <= offset + 12:
            try:
                return date(century + yy, mm - offset, dd)
            except ValueError:
                return None
    return None


def validate_pesel(value: str) -> dict:
    v = value.strip()
    if not re.fullmatch(r"\d{11}", v):
        return result(False, [f"PESEL musi mieć dokładnie 11 cyfr (podano {len(v)} znaków)."])
    errors = []
    birth = pesel_decode_date(v)
    if birth is None:
        errors.append("Nieprawidłowa data urodzenia zakodowana w numerze (cyfry 1-6).")
    expected = pesel_check_digit(v[:10])
    if expected != int(v[10]):
        errors.append(f"Błędna cyfra kontrolna: jest {v[10]}, powinna być {expected}.")
    gender = "kobieta" if int(v[9]) % 2 == 0 else "mężczyzna"
    info = {"plec": gender}
    if birth:
        info["data_urodzenia"] = birth.isoformat()
    return result(not errors, errors, **info)


# ---------------------------------------------------------------- NIP
def nip_check_digit(first9: str) -> int:
    """Zwraca cyfrę kontrolną; 10 oznacza, że z tych 9 cyfr nie da się zbudować poprawnego NIP."""
    return sum(w * d for w, d in zip(NIP_WEIGHTS, _digits(first9))) % 11


def normalize_nip(value: str) -> str:
    v = value.strip().upper()
    if v.startswith("PL"):
        v = v[2:]
    return re.sub(r"[\s-]", "", v)


def validate_nip(value: str) -> dict:
    v = normalize_nip(value)
    if not re.fullmatch(r"\d{10}", v):
        return result(False, [f"NIP musi mieć 10 cyfr (po usunięciu myślników i spacji jest {len(v)} znaków)."])
    expected = nip_check_digit(v[:9])
    if expected == 10:
        return result(False, ["Suma kontrolna z pierwszych 9 cyfr wynosi 10 – taki NIP nie może istnieć."])
    if expected != int(v[9]):
        return result(False, [f"Błędna cyfra kontrolna: jest {v[9]}, powinna być {expected}."])
    return result(True, urzad_skarbowy_kod=v[:3])


# ---------------------------------------------------------------- REGON
def regon9_check_digit(first8: str) -> int:
    return sum(w * d for w, d in zip(REGON9_WEIGHTS, _digits(first8))) % 11 % 10


def regon14_check_digit(first13: str) -> int:
    return sum(w * d for w, d in zip(REGON14_WEIGHTS, _digits(first13))) % 11 % 10


def validate_regon(value: str) -> dict:
    v = re.sub(r"[\s-]", "", value.strip())
    if not re.fullmatch(r"\d{9}|\d{14}", v):
        return result(False, [f"REGON musi mieć 9 albo 14 cyfr (podano {len(v)} znaków)."])
    errors = []
    expected9 = regon9_check_digit(v[:8])
    if expected9 != int(v[8]):
        errors.append(f"Błędna cyfra kontrolna części 9-cyfrowej: jest {v[8]}, powinna być {expected9}.")
    if len(v) == 14:
        expected14 = regon14_check_digit(v[:13])
        if expected14 != int(v[13]):
            errors.append(f"Błędna cyfra kontrolna REGON-14: jest {v[13]}, powinna być {expected14}.")
    return result(not errors, errors, typ=f"REGON {len(v)}-cyfrowy")


# ---------------------------------------------------------------- dowód osobisty / paszport
def weighted_check(value: str, weights: tuple[int, ...], check_pos: int) -> int:
    """Wylicza cyfrę kontrolną (pozycja check_pos) tak, by suma ważona była podzielna przez 10."""
    s = sum(w * char_value(c) for i, (w, c) in enumerate(zip(weights, value)) if i != check_pos)
    # waga pozycji kontrolnej to 9 ≡ -1 (mod 10), więc cyfra = suma % 10
    return s % 10


def _validate_document(value: str, pattern: str, weights, check_pos: int, name: str, fmt: str) -> dict:
    v = re.sub(r"\s", "", value.strip().upper())
    if not re.fullmatch(pattern, v):
        return result(False, [f"{name} musi mieć format {fmt}."])
    expected = weighted_check(v, weights, check_pos)
    if expected != int(v[check_pos]):
        return result(False, [f"Błędna cyfra kontrolna (pozycja {check_pos + 1}): jest {v[check_pos]}, powinna być {expected}."])
    return result(True, seria=v[:3] if check_pos == 3 else v[:2])


def validate_id_card(value: str) -> dict:
    return _validate_document(value, r"[A-Z]{3}\d{6}", ID_CARD_WEIGHTS, 3, "Numer dowodu osobistego", "AAA999999 (3 litery + 6 cyfr)")


def validate_passport(value: str) -> dict:
    return _validate_document(value, r"[A-Z]{2}\d{7}", PASSPORT_WEIGHTS, 2, "Numer paszportu", "AA9999999 (2 litery + 7 cyfr)")
