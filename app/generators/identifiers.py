"""Generatory identyfikatorów – poprawnych i celowo błędnych (z opisem błędu)."""
from __future__ import annotations

import random
import string
from datetime import date

from app.validators.finance import (
    BANKS,
    card_brand,
    iban_check_digits,
    luhn_check_digit,
    sort_code_check_digit,
)
from app.validators.polish import (
    ID_CARD_WEIGHTS,
    PASSPORT_WEIGHTS,
    nip_check_digit,
    pesel_check_digit,
    pesel_encode_date,
    regon9_check_digit,
    regon14_check_digit,
    weighted_check,
)

Invalid = tuple[str, str]  # (wartość, opis błędu)


def digits(rng: random.Random, n: int) -> str:
    return "".join(rng.choice(string.digits) for _ in range(n))


def _wrong_digit(rng: random.Random, correct: str) -> str:
    return str((int(correct) + rng.randint(1, 9)) % 10)


def _replace_random_with_letter(rng: random.Random, value: str) -> str:
    i = rng.randrange(len(value))
    return value[:i] + rng.choice("ABCDEFGHJKLMNPRSTUWXYZ") + value[i + 1:]


def _corrupt_length(rng: random.Random, value: str, name: str) -> Invalid:
    if rng.random() < 0.5:
        return value[:-1], f"{name} za krótki o 1 znak ({len(value) - 1} zamiast {len(value)})"
    return value + rng.choice(string.digits), f"{name} za długi o 1 znak ({len(value) + 1} zamiast {len(value)})"


# ---------------------------------------------------------------- PESEL
def pesel(rng: random.Random, birth: date, gender: str) -> str:
    serial = digits(rng, 3)
    gender_digit = rng.choice("13579" if gender == "M" else "02468")
    first10 = pesel_encode_date(birth) + serial + gender_digit
    return first10 + str(pesel_check_digit(first10))


def pesel_invalid(rng: random.Random, birth: date, gender: str) -> Invalid:
    valid = pesel(rng, birth, gender)
    mode = rng.choice(["checksum", "checksum", "date", "length", "letter"])
    if mode == "checksum":
        return valid[:10] + _wrong_digit(rng, valid[10]), "błędna cyfra kontrolna (data i płeć poprawne)"
    if mode == "date":
        yy = f"{birth.year % 100:02d}"
        mmdd, why = rng.choice([("1310", "miesiąc 13"), ("0230", "30 lutego"), ("0431", "31 kwietnia"), ("0100", "dzień 00")])
        first10 = yy + mmdd + digits(rng, 4)
        return first10 + str(pesel_check_digit(first10)), f"nieistniejąca data urodzenia ({why}), suma kontrolna poprawna"
    if mode == "length":
        return _corrupt_length(rng, valid, "PESEL")
    return _replace_random_with_letter(rng, valid), "litera zamiast cyfry"


# ---------------------------------------------------------------- NIP
def nip(rng: random.Random) -> str:
    while True:
        first9 = str(rng.randint(101, 998)) + digits(rng, 6)
        check = nip_check_digit(first9)
        if check != 10:
            return first9 + str(check)


def nip_invalid(rng: random.Random) -> Invalid:
    valid = nip(rng)
    mode = rng.choice(["checksum", "checksum", "sum10", "length", "letter"])
    if mode == "checksum":
        return valid[:9] + _wrong_digit(rng, valid[9]), "błędna cyfra kontrolna"
    if mode == "sum10":
        while True:
            first9 = str(rng.randint(101, 998)) + digits(rng, 6)
            if nip_check_digit(first9) == 10:
                return first9 + "0", "suma kontrolna = 10 (taki NIP nie może być nadany)"
    if mode == "length":
        return _corrupt_length(rng, valid, "NIP")
    return _replace_random_with_letter(rng, valid), "litera zamiast cyfry"


# ---------------------------------------------------------------- REGON
def regon9(rng: random.Random) -> str:
    first8 = f"{rng.randrange(1, 98, 2):02d}" + digits(rng, 6)  # dwie pierwsze cyfry: kod województwa
    return first8 + str(regon9_check_digit(first8))


def regon14(rng: random.Random) -> str:
    first13 = regon9(rng) + digits(rng, 4)
    return first13 + str(regon14_check_digit(first13))


def regon9_invalid(rng: random.Random) -> Invalid:
    valid = regon9(rng)
    if rng.random() < 0.7:
        return valid[:8] + _wrong_digit(rng, valid[8]), "błędna cyfra kontrolna"
    return _corrupt_length(rng, valid, "REGON")


def regon14_invalid(rng: random.Random) -> Invalid:
    valid = regon14(rng)
    if rng.random() < 0.7:
        return valid[:13] + _wrong_digit(rng, valid[13]), "błędna cyfra kontrolna (14. cyfra)"
    return _corrupt_length(rng, valid, "REGON-14")


def krs(rng: random.Random) -> str:
    return f"{rng.randint(1, 1_200_000):010d}"


def krs_invalid(rng: random.Random) -> Invalid:
    valid = krs(rng)
    if rng.random() < 0.5:
        return valid.lstrip("0") or "1", "brak wiodących zer (KRS ma zawsze 10 cyfr)"
    return _replace_random_with_letter(rng, valid), "litera zamiast cyfry"


# ---------------------------------------------------------------- dokumenty
def _document(rng: random.Random, n_letters: int, n_digits: int, weights, check_pos: int) -> str:
    letters = "".join(rng.choice(string.ascii_uppercase) for _ in range(n_letters))
    tmp = letters + "0" + digits(rng, n_digits - 1)
    check = weighted_check(tmp, weights, check_pos)
    return tmp[:check_pos] + str(check) + tmp[check_pos + 1:]


def id_card(rng: random.Random) -> str:
    return _document(rng, 3, 6, ID_CARD_WEIGHTS, 3)


def passport(rng: random.Random) -> str:
    return _document(rng, 2, 7, PASSPORT_WEIGHTS, 2)


def _document_invalid(rng: random.Random, valid: str, check_pos: int, name: str) -> Invalid:
    mode = rng.choice(["checksum", "checksum", "length", "digit_letter"])
    if mode == "checksum":
        return valid[:check_pos] + _wrong_digit(rng, valid[check_pos]) + valid[check_pos + 1:], "błędna cyfra kontrolna"
    if mode == "length":
        return _corrupt_length(rng, valid, name)
    return str(rng.randint(0, 9)) + valid[1:], "cyfra w miejscu litery serii"


def id_card_invalid(rng: random.Random) -> Invalid:
    return _document_invalid(rng, id_card(rng), 3, "Numer dowodu")


def passport_invalid(rng: random.Random) -> Invalid:
    return _document_invalid(rng, passport(rng), 2, "Numer paszportu")


# ---------------------------------------------------------------- bank
def nrb_compact(rng: random.Random) -> str:
    bank = rng.choice(list(BANKS))
    first7 = bank + digits(rng, 3)
    sort_code = first7 + str(sort_code_check_digit(first7))
    bban = sort_code + digits(rng, 16)
    return iban_check_digits("PL", bban) + bban


def group4(s: str) -> str:
    return " ".join(s[i:i + 4] for i in range(0, len(s), 4))


def format_nrb(nrb: str) -> str:
    return nrb[:2] + " " + group4(nrb[2:])


def iban_invalid(rng: random.Random) -> Invalid:
    valid = "PL" + nrb_compact(rng)
    mode = rng.choice(["checksum", "checksum", "length", "country", "sort"])
    if mode == "checksum":
        cd = f"{(int(valid[2:4]) + rng.randint(1, 50)) % 100:02d}"
        return valid[:2] + cd + valid[4:], "błędne cyfry kontrolne IBAN"
    if mode == "length":
        return _corrupt_length(rng, valid, "IBAN")
    if mode == "country":
        return "XX" + valid[2:], "nieistniejący kod kraju XX"
    # błędny numer rozliczeniowy, ale poprawne cyfry kontrolne IBAN
    bban = valid[4:]
    bad_sort = bban[:7] + _wrong_digit(rng, bban[7])
    bban = bad_sort + bban[8:]
    return "PL" + iban_check_digits("PL", bban) + bban, "błędna cyfra kontrolna numeru rozliczeniowego banku (IBAN mod 97 poprawny)"


def nrb_invalid(rng: random.Random) -> Invalid:
    value, why = iban_invalid(rng)
    if value.startswith("XX"):
        value, why = value[:-1], "NRB za krótki o 1 cyfrę"
    return format_nrb(value[2:]), why


# ---------------------------------------------------------------- karty
CARD_PREFIXES = [("Visa", ["4"], 16), ("Mastercard", ["51", "52", "53", "54", "55", "2221", "2720"], 16),
                 ("American Express", ["34", "37"], 15)]


def card_number(rng: random.Random) -> str:
    _, prefixes, length = rng.choice(CARD_PREFIXES)
    partial = rng.choice(prefixes)
    partial += digits(rng, length - 1 - len(partial))
    return partial + str(luhn_check_digit(partial))


def card_number_invalid(rng: random.Random) -> Invalid:
    valid = card_number(rng)
    if rng.random() < 0.7:
        return valid[:-1] + _wrong_digit(rng, valid[-1]), f"błędna cyfra kontrolna Luhna ({card_brand(valid)})"
    return _corrupt_length(rng, valid, "Numer karty")
