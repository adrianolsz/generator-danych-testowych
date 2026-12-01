import base64
import io

import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def client(tmp_path, monkeypatch):
    from app import config, db, main
    test_settings = config.Settings(data_dir=tmp_path)
    monkeypatch.setattr(main, "settings", test_settings)
    monkeypatch.setattr(db, "settings", test_settings)
    with TestClient(main.app) as c:
        yield c


def test_index(client):
    r = client.get("/")
    assert r.status_code == 200 and "Generator danych testowych" in r.text


def test_generate_field(client):
    r = client.get("/api/generate/pesel?count=3&seed=1")
    assert r.status_code == 200
    assert len(r.json()["values"]) == 3
    r = client.get("/api/generate/pesel?invalid=true")
    assert r.json()["values"][0]["reason"]
    assert client.get("/api/generate/first_name?invalid=true").status_code == 400
    assert client.get("/api/generate/nope").status_code == 404


SPEC = {"fields": [{"key": "first_name"}, {"key": "pesel"}, {"key": "nip", "invalid": True}], "count": 5, "seed": 7}


def test_records(client):
    r = client.post("/api/records", json=SPEC)
    body = r.json()
    assert r.status_code == 200 and len(body["rows"]) == 5 and body["seed"] == 7


@pytest.mark.parametrize("fmt", ["csv", "json", "xlsx", "sql"])
def test_export(client, fmt):
    r = client.post("/api/export", json={**SPEC, "format": fmt, "headers": "labels"})
    assert r.status_code == 200
    assert "attachment" in r.headers["content-disposition"]
    if fmt == "xlsx":
        import openpyxl
        ws = openpyxl.load_workbook(io.BytesIO(r.content)).active
        assert ws["B1"].value == "PESEL" and ws.max_row == 6
    if fmt == "sql":
        assert r.text.count("INSERT INTO test_data") == 5


def test_export_bad_table_name(client):
    r = client.post("/api/export", json={**SPEC, "format": "sql", "table": "x; DROP"})
    assert r.status_code == 400


def test_record_limit(client):
    assert client.post("/api/records", json={**SPEC, "count": 10_001}).status_code == 400


def test_edge_cases(client):
    assert client.get("/api/edge-cases/strings?min_length=2&max_length=20").status_code == 200
    assert client.get("/api/edge-cases/numbers?min_value=1&max_value=10&decimals=2").status_code == 200
    assert client.get("/api/edge-cases/dates?age_limit=18").status_code == 200


def test_validate(client):
    r = client.post("/api/validate", json={"value": "44051401359"})
    assert r.json()["valid"] and r.json()["type"] == "pesel"


def test_file_download(client):
    r = client.get("/api/files/generate?format=pdf&size=1&unit=MB&filename=zażółć test.pdf")
    assert r.status_code == 200 and len(r.content) == 1024 * 1024
    assert "filename*=UTF-8''za%C5%BC" in r.headers["content-disposition"]
    assert client.get("/api/files/generate?format=pdf&size=10&unit=B").status_code == 400
    assert client.get("/api/files/generate?format=pdf&size=101&unit=MB").status_code == 400


def test_templates_crud(client):
    saved = client.post("/api/templates", json={"name": "Klient", "config": SPEC}).json()
    assert client.get("/api/templates").json()[0]["name"] == "Klient"
    client.post("/api/templates", json={"name": "Klient", "config": {**SPEC, "count": 9}})  # nadpisanie
    assert client.get("/api/templates").json()[0]["config"]["count"] == 9
    assert client.delete(f"/api/templates/{saved['id']}").status_code == 200
    assert client.get("/api/templates").json() == []


def test_basic_auth(tmp_path, monkeypatch):
    from app import config, db, main
    test_settings = config.Settings(data_dir=tmp_path, auth_user="tester", auth_password="tajne")
    monkeypatch.setattr(main, "settings", test_settings)
    monkeypatch.setattr(db, "settings", test_settings)
    with TestClient(main.app) as c:
        assert c.get("/").status_code == 401
        assert c.get("/health").status_code == 200
        token = base64.b64encode(b"tester:tajne").decode()
        assert c.get("/", headers={"Authorization": f"Basic {token}"}).status_code == 200
        bad = base64.b64encode(b"tester:zle").decode()
        assert c.get("/", headers={"Authorization": f"Basic {bad}"}).status_code == 401


# ------------------------------------------------------------------ /api/person/sync
def _sync(client, **body):
    r = client.post("/api/person/sync", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def test_person_sync_age_gives_matching_birth_and_pesel(client):
    from datetime import date
    from app.generators.registry import age_of
    from app.validators.polish import pesel_decode_date
    for age in (0, 18, 30, 80, 120):
        for _ in range(20):
            out = _sync(client, change="age", gender="M", age=age)
            birth = date.fromisoformat(out["birth_date"])
            assert age_of(birth) == age
            assert pesel_decode_date(out["pesel"]) == birth
            assert int(out["pesel"][9]) % 2 == 1


def test_person_sync_birth_updates_age_and_pesel(client):
    out = _sync(client, change="birth_date", gender="K", birth_date="2000-02-29", date_format="pl")
    assert out["pesel"].startswith("00222")
    assert int(out["pesel"][9]) % 2 == 0
    assert isinstance(out["age"], int)


def test_person_sync_gender_updates_pesel_and_names(client):
    out = _sync(client, change="gender", gender="K", birth_date="1990-05-17", first_name="Jan", last_name="Nowak")
    assert out["pesel"].startswith("900517") and int(out["pesel"][9]) % 2 == 0
    assert out["full_name"] == f'{out["first_name"]} {out["last_name"]}'
    assert "@" in out["email"] and out["username"]


def test_person_sync_without_birth_draws_valid_one(client):
    out = _sync(client, change="gender", gender="M")
    assert {"birth_date", "age", "pesel"} <= out.keys()


def test_person_sync_validation(client):
    assert client.post("/api/person/sync", json={"change": "x", "gender": "M"}).status_code == 422
    assert client.post("/api/person/sync", json={"change": "age", "gender": "M"}).status_code == 400
