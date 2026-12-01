from datetime import date

import pytest

from app.validators import detect_type, validate
from app.validators.finance import validate_card, validate_iban
from app.validators.polish import (
    pesel_decode_date,
    pesel_encode_date,
    validate_id_card,
    validate_nip,
    validate_passport,
    validate_pesel,
    validate_regon,
)


# Znane, publicznie używane przykładowe numery
@pytest.mark.parametrize("value", ["44051401359", "02070803628"])
def test_pesel_valid(value):
    assert validate_pesel(value)["valid"]


def test_pesel_info():
    r = validate_pesel("44051401359")
    assert r["info"] == {"plec": "mężczyzna", "data_urodzenia": "1944-05-14"}


@pytest.mark.parametrize("value", ["44051401358", "4405140135", "4405140135A", "44133101359"])
def test_pesel_invalid(value):
    assert not validate_pesel(value)["valid"]


@pytest.mark.parametrize("d", [date(1850, 3, 1), date(1999, 12, 31), date(2000, 1, 1), date(2024, 2, 29), date(2150, 6, 6)])
def test_pesel_date_roundtrip(d):
    assert pesel_decode_date(pesel_encode_date(d) + "00000") == d


@pytest.mark.parametrize("value", ["5260250274", "526-025-02-74", "PL5260250274", "526 025 02 74"])
def test_nip_valid(value):
    assert validate_nip(value)["valid"]


@pytest.mark.parametrize("value", ["5260250275", "526025027", "ABCDEFGHIJ"])
def test_nip_invalid(value):
    assert not validate_nip(value)["valid"]


@pytest.mark.parametrize("value", ["123456785", "12345678512347"])
def test_regon_valid(value):
    assert validate_regon(value)["valid"]


@pytest.mark.parametrize("value", ["123456786", "12345678512348", "1234567"])
def test_regon_invalid(value):
    assert not validate_regon(value)["valid"]


def test_id_card():
    assert validate_id_card("ABA300000")["valid"]
    assert validate_id_card("aba 300000")["valid"]
    assert not validate_id_card("ABA400000")["valid"]


def test_passport():
    assert validate_passport("ZS0000177")["valid"]
    assert not validate_passport("ZS0000178")["valid"]


def test_iban():
    assert validate_iban("PL61 1090 1014 0000 0712 1981 2874")["valid"]
    assert validate_iban("61109010140000071219812874")["valid"]  # sam NRB
    assert validate_iban("DE89370400440532013000")["valid"]
    assert not validate_iban("PL62109010140000071219812874")["valid"]
    assert validate_iban("PL61109010140000071219812874")["info"]["bank"] == "Santander Bank Polska"


def test_card():
    assert validate_card("4111 1111 1111 1111")["valid"]
    assert validate_card("5500005555555559")["valid"]
    assert validate_card("378282246310005")["valid"]
    assert not validate_card("4111111111111112")["valid"]
    assert not validate_card("411111111111111")["valid"]  # Visa z 15 cyframi


@pytest.mark.parametrize("value,expected", [
    ("44051401359", "pesel"), ("5260250274", "nip"), ("123456785", "regon"), ("ABA300000", "id_card"),
    ("ZS0000177", "passport"), ("PL61109010140000071219812874", "iban"), ("4111111111111111", "card"), ("xyz", None),
])
def test_detect(value, expected):
    assert detect_type(value) == expected


def test_validate_unknown():
    assert validate("???")["valid"] is False
