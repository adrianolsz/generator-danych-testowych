import pytest

from app.generators import edge_cases
from app.generators.registry import FIELDS, Options, generate_records, generate_values
from app.validators import validate
from app.validators.polish import pesel_decode_date

CHECKED = [("pesel", "pesel"), ("nip", "nip"), ("regon9", "regon"), ("regon14", "regon"), ("iban", "iban"),
           ("nrb", "iban"), ("card_number", "card"), ("id_card", "id_card"), ("passport", "passport")]


@pytest.mark.parametrize("field,vtype", CHECKED)
def test_generated_valid_values_pass(field, vtype):
    values, _ = generate_values(field, 300, False, 123, Options())
    failing = [v["value"] for v in values if not validate(v["value"], vtype)["valid"]]
    assert not failing


@pytest.mark.parametrize("field,vtype", CHECKED)
def test_generated_invalid_values_fail(field, vtype):
    values, _ = generate_values(field, 300, True, 123, Options())
    passing = [v["value"] for v in values if validate(v["value"], vtype)["valid"]]
    assert not passing
    assert all(v["reason"] for v in values)


def test_every_field_generates():
    rows, _ = generate_records([(k, False) for k in FIELDS], 20, 1, Options())
    assert all(all(str(r[k]) != "" for k in FIELDS) for r in rows)


def test_every_invalid_variant_generates():
    keys = [k for k, f in FIELDS.items() if f.invalid]
    rows, _ = generate_records([(k, True) for k in keys], 20, 1, Options())
    assert len(rows) == 20


def test_seed_is_reproducible():
    spec = [(k, False) for k in ["first_name", "pesel", "email", "iban"]]
    a, _ = generate_records(spec, 5, 999, Options())
    b, _ = generate_records(spec, 5, 999, Options())
    assert a == b


def test_record_consistency():
    rows, _ = generate_records([("pesel", False), ("birth_date", False), ("gender", False), ("age", False)], 200, 5,
                               Options(min_age=20, max_age=30))
    for r in rows:
        assert pesel_decode_date(r["pesel"]).isoformat() == r["birth_date"]
        assert (int(r["pesel"][9]) % 2 == 0) == (r["gender"] == "K")
        assert 20 <= r["age"] <= 30


def test_date_format_pl():
    rows, _ = generate_records([("birth_date", False)], 1, 1, Options(date_format="pl"))
    assert rows[0]["birth_date"][2] == "."


def test_unknown_field():
    with pytest.raises(ValueError):
        generate_records([("nope", False)], 1, 1, Options())


@pytest.mark.parametrize("n", [0, 1, 2, 5, 10, 11, 99, 100, 101, 1000])
def test_counterstring(n):
    s = edge_cases.counterstring(n)
    assert len(s) == n
    if n >= 10:
        # gwiazdka na pozycji k jest poprzedzona liczbą k
        last_star = s.rstrip("0123456789").rfind("*")
        num = s[:last_star].split("*")[-1]
        assert int(num) == last_star + 1


def test_string_boundaries():
    cases = edge_cases.string_cases(3, 10)
    lengths = {len(c["value"]) for c in cases if c["category"] == "Długość tekstu"}
    assert {2, 3, 4, 9, 10, 11} <= lengths
