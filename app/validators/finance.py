"""Walidatory finansowe: IBAN/NRB oraz numery kart płatniczych (algorytm Luhna)."""
from __future__ import annotations

import re

from .polish import char_value, result

# Kody najpopularniejszych banków (pierwsze 4 cyfry numeru rozliczeniowego).
BANKS = {
    "1020": "PKO Bank Polski",
    "1050": "ING Bank Śląski",
    "1090": "Santander Bank Polska",
    "1140": "mBank",
    "1160": "Bank Millennium",
    "1240": "Bank Pekao",
    "1870": "Nest Bank",
    "1940": "Credit Agricole",
    "2490": "Alior Bank",
    "1750": "BNP Paribas",
}

SORT_CODE_WEIGHTS = (3, 9, 7, 1, 3, 9, 7)

IBAN_LENGTHS = {"PL": 28, "DE": 22, "GB": 22, "FR": 27, "ES": 24, "IT": 27, "NL": 18, "CZ": 24, "SK": 24}


def luhn_check_digit(partial: str) -> int:
    """Cyfra kontrolna Luhna dla numeru bez ostatniej cyfry."""
    total = 0
    for i, c in enumerate(reversed(partial)):
        d = int(c)
        if i % 2 == 0:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return (10 - total % 10) % 10


def luhn_valid(number: str) -> bool:
    return luhn_check_digit(number[:-1]) == int(number[-1])


def card_brand(number: str) -> str:
    if number.startswith("4"):
        return "Visa"
    if re.match(r"5[1-5]", number) or (number[:4].isdigit() and 2221 <= int(number[:4]) <= 2720):
        return "Mastercard"
    if re.match(r"3[47]", number):
        return "American Express"
    return "nieznany"


CARD_LENGTHS = {"Visa": (13, 16, 19), "Mastercard": (16,), "American Express": (15,)}


def validate_card(value: str) -> dict:
    v = re.sub(r"[\s-]", "", value.strip())
    if not re.fullmatch(r"\d{12,19}", v):
        return result(False, ["Numer karty musi mieć od 12 do 19 cyfr."])
    brand = card_brand(v)
    errors = []
    if brand in CARD_LENGTHS and len(v) not in CARD_LENGTHS[brand]:
        allowed = " lub ".join(map(str, CARD_LENGTHS[brand]))
        errors.append(f"Karta {brand} powinna mieć {allowed} cyfr, a ma {len(v)}.")
    if not luhn_valid(v):
        errors.append("Numer nie przechodzi testu Luhna (błędna cyfra kontrolna).")
    return result(not errors, errors, wystawca=brand)


def sort_code_check_digit(first7: str) -> int:
    s = sum(w * int(d) for w, d in zip(SORT_CODE_WEIGHTS, first7))
    return (10 - s % 10) % 10


def iban_mod97(iban: str) -> int:
    rearranged = iban[4:] + iban[:4]
    return int("".join(str(char_value(c)) for c in rearranged)) % 97


def iban_check_digits(country: str, bban: str) -> str:
    return f"{98 - iban_mod97(country + '00' + bban):02d}"


def validate_iban(value: str) -> dict:
    v = re.sub(r"\s", "", value.strip().upper())
    if re.fullmatch(r"\d{26}", v):  # sam NRB – traktujemy jak polski IBAN
        v = "PL" + v
    if not re.fullmatch(r"[A-Z]{2}\d{2}[A-Z0-9]{10,30}", v):
        return result(False, ["Nieprawidłowy format. Oczekiwano IBAN (np. PL + 26 cyfr) albo 26-cyfrowego NRB."])
    country = v[:2]
    errors = []
    expected_len = IBAN_LENGTHS.get(country)
    if expected_len and len(v) != expected_len:
        errors.append(f"IBAN dla kraju {country} powinien mieć {expected_len} znaków, a ma {len(v)}.")
    if iban_mod97(v) != 1:
        errors.append("Błędne cyfry kontrolne IBAN (test modulo 97 nie przechodzi).")
    info = {"kraj": country}
    if country == "PL" and len(v) == 28:
        sort_code = v[4:12]
        info["numer_rozliczeniowy"] = sort_code
        info["bank"] = BANKS.get(sort_code[:4], "nieznany (spoza listy popularnych)")
        if sort_code_check_digit(sort_code[:7]) != int(sort_code[7]):
            errors.append("Błędna cyfra kontrolna numeru rozliczeniowego banku (cyfry 5-12).")
    return result(not errors, errors, **info)
