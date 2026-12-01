"""Rejestr pól danych testowych oraz budowanie spójnych rekordów."""
from __future__ import annotations

import random
import string
import uuid
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Callable

from faker import Faker

from . import identifiers as ids

CATEGORIES = ["Osoba", "Kontakt i adres", "Firma", "Finanse", "Inne"]

PL_TRANSLIT = str.maketrans("ąćęłńóśźżĄĆĘŁŃÓŚŹŻ", "acelnoszzACELNOSZZ")
TEST_EMAIL_DOMAINS = ["example.com", "example.org", "example.net", "test.example.com"]
MOBILE_PREFIXES = ["500", "501", "502", "510", "512", "530", "533", "570", "572", "600", "601", "602",
                   "660", "665", "690", "695", "720", "730", "781", "790", "791", "880", "883"]
LANDLINE_AREAS = ["12", "22", "32", "42", "52", "58", "61", "71", "81", "91"]
PLATE_PREFIXES = ["WA", "WI", "WE", "KR", "KK", "PO", "PZ", "GD", "GA", "WR", "DW", "LU", "SZ", "BI", "EL", "TK", "OP", "RZ", "CB", "NO"]
COMPANY_FORMS = ["sp. z o.o.", "S.A.", "sp.j.", "sp.k.", "s.c."]


@dataclass
class Options:
    min_age: int = 18
    max_age: int = 80
    date_format: str = "iso"   # iso -> 2024-12-31, pl -> 31.12.2024
    password_length: int = 12

    def fmt_date(self, d: date) -> str:
        return d.strftime("%d.%m.%Y") if self.date_format == "pl" else d.isoformat()


@dataclass
class Ctx:
    """Kontekst jednego rekordu – leniwie tworzy osobę/firmę, by pola były spójne."""
    fake: Faker
    rng: random.Random
    opts: Options
    _cache: dict = field(default_factory=dict)

    def get(self, key: str, factory: Callable[[], object]):
        if key not in self._cache:
            self._cache[key] = factory()
        return self._cache[key]

    def reset(self) -> None:
        self._cache.clear()

    # --- spójne obiekty bazowe
    @property
    def person(self) -> dict:
        def make():
            gender = self.rng.choice("KM")
            female = gender == "K"
            today = date.today()
            oldest = years_ago(today, self.opts.max_age + 1) + timedelta(days=1)
            youngest = years_ago(today, self.opts.min_age)
            birth = oldest + timedelta(days=self.rng.randint(0, (youngest - oldest).days))
            return {
                "gender": gender,
                "first_name": self.fake.first_name_female() if female else self.fake.first_name_male(),
                "last_name": self.fake.last_name_female() if female else self.fake.last_name_male(),
                "birth_date": birth,
            }
        return self.get("person", make)

    @property
    def nrb(self) -> str:
        return self.get("nrb", lambda: ids.nrb_compact(self.rng))


@dataclass
class Field:
    key: str
    label: str
    category: str
    gen: Callable[[Ctx], object]
    invalid: Callable[[Ctx], ids.Invalid] | None = None
    hint: str = ""


FIELDS: dict[str, Field] = {}


def register(key, label, category, invalid=None, hint=""):
    def deco(fn):
        FIELDS[key] = Field(key, label, category, fn, invalid, hint)
        return fn
    return deco


def years_ago(d: date, years: int) -> date:
    """Data sprzed `years` lat; 29 lutego w roku nieprzestępnym -> 28 lutego."""
    try:
        return d.replace(year=d.year - years)
    except ValueError:
        return d.replace(year=d.year - years, day=28)


def age_of(birth: date, today: date | None = None) -> int:
    today = today or date.today()
    return today.year - birth.year - ((today.month, today.day) < (birth.month, birth.day))


def translit(s: str) -> str:
    return s.translate(PL_TRANSLIT)


# ======================================================================= Osoba
register("first_name", "Imię", "Osoba")(lambda c: c.person["first_name"])
register("last_name", "Nazwisko", "Osoba")(lambda c: c.person["last_name"])
register("full_name", "Imię i nazwisko", "Osoba")(lambda c: f'{c.person["first_name"]} {c.person["last_name"]}')
register("gender", "Płeć", "Osoba", hint="K / M")(lambda c: c.person["gender"])


def _birth_invalid(c: Ctx) -> ids.Invalid:
    today = date.today()
    choice = c.rng.choice(["future", "too_young", "impossible", "too_old"])
    if choice == "future":
        return c.opts.fmt_date(today + timedelta(days=c.rng.randint(1, 365))), "data w przyszłości"
    if choice == "too_young":
        d = years_ago(today, c.opts.min_age) + timedelta(days=1)
        return c.opts.fmt_date(d), f"osoba ma {c.opts.min_age} lat dopiero jutro (poniżej minimalnego wieku)"
    if choice == "too_old":
        return c.opts.fmt_date(date(1899, 12, 31)), "data przed 1900 r."
    y = today.year - 30
    return (f"31.02.{y}" if c.opts.date_format == "pl" else f"{y}-02-31"), "nieistniejąca data (31 lutego)"


register("birth_date", "Data urodzenia", "Osoba", invalid=_birth_invalid)(
    lambda c: c.opts.fmt_date(c.person["birth_date"]))
register("age", "Wiek", "Osoba")(lambda c: age_of(c.person["birth_date"]))
register("pesel", "PESEL", "Osoba", hint="zgodny z datą urodzenia i płcią",
         invalid=lambda c: ids.pesel_invalid(c.rng, c.person["birth_date"], c.person["gender"]))(
    lambda c: c.get("pesel", lambda: ids.pesel(c.rng, c.person["birth_date"], c.person["gender"])))
register("id_card", "Nr dowodu osobistego", "Osoba", invalid=lambda c: ids.id_card_invalid(c.rng))(
    lambda c: ids.id_card(c.rng))
register("passport", "Nr paszportu", "Osoba", invalid=lambda c: ids.passport_invalid(c.rng))(
    lambda c: ids.passport(c.rng))


# ======================================================================= Kontakt
def _email(c: Ctx) -> str:
    p = c.person
    first, last = translit(p["first_name"]).lower(), translit(p["last_name"]).lower().replace(" ", "")
    pattern = c.rng.choice(["{f}.{l}", "{f}{l}", "{f0}{l}", "{f}.{l}{n}", "{l}.{f}"])
    local = pattern.format(f=first, l=last, f0=first[0], n=c.rng.randint(1, 99))
    return f"{local}@{c.rng.choice(TEST_EMAIL_DOMAINS)}"


def _email_invalid(c: Ctx) -> ids.Invalid:
    local, domain = _email(c).split("@")
    return c.rng.choice([
        (f"{local}{domain}", "brak znaku @"),
        (f"{local}@@{domain}", "podwójny znak @"),
        (f"{local.replace('.', ' ')} x@{domain}", "spacja w nazwie użytkownika"),
        (f"{local}@{domain.split('.')[0]}", "brak domeny najwyższego poziomu"),
        (f".{local}@{domain}", "kropka na początku"),
        (f"{local}..x@{domain}", "dwie kropki z rzędu"),
        (f"{local}@", "brak domeny"),
        (f"@{domain}", "brak nazwy użytkownika"),
    ])


register("email", "E-mail", "Kontakt i adres", invalid=_email_invalid, hint="domeny example.*")(_email)


def _mobile(c: Ctx) -> str:
    n = c.rng.choice(MOBILE_PREFIXES) + ids.digits(c.rng, 6)
    return f"+48 {n[:3]} {n[3:6]} {n[6:]}"


def _mobile_invalid(c: Ctx) -> ids.Invalid:
    n = c.rng.choice(MOBILE_PREFIXES) + ids.digits(c.rng, 6)
    return c.rng.choice([
        (f"+48 {n[:3]} {n[3:6]} {n[6:8]}", "za krótki (8 cyfr)"),
        (f"+48 {n[:3]} {n[3:6]} {n[6:]}1", "za długi (10 cyfr)"),
        (f"+48 {n[:3]} {n[3:6]} {n[6:8]}AB", "litery w numerze"),
        (f"+48 000 {n[3:6]} {n[6:]}", "nieistniejący prefiks 000"),
        (f"+4 {n[:3]} {n[3:6]} {n[6:]}", "błędny numer kierunkowy kraju"),
    ])


register("phone_mobile", "Telefon komórkowy", "Kontakt i adres", invalid=_mobile_invalid)(_mobile)
register("phone_landline", "Telefon stacjonarny", "Kontakt i adres")(
    lambda c: f"+48 {c.rng.choice(LANDLINE_AREAS)} {ids.digits(c.rng, 3)} {ids.digits(c.rng, 2)} {ids.digits(c.rng, 2)}")
register("street", "Ulica i numer", "Kontakt i adres")(
    lambda c: c.get("street", lambda: f"{c.fake.street_prefix_short()} {c.fake.street_name()} {c.rng.randint(1, 250)}"
                    + (f"/{c.rng.randint(1, 120)}" if c.rng.random() < 0.6 else "")))


def _postcode_invalid(c: Ctx) -> ids.Invalid:
    d = ids.digits(c.rng, 5)
    return c.rng.choice([
        (d, "brak myślnika"),
        (f"{d[:2]} {d[2:]}", "spacja zamiast myślnika"),
        (f"{d[:1]}-{d[1:]}", "myślnik w złym miejscu"),
        (f"{d[:2]}-{d[2:4]}", "za mało cyfr"),
        (f"AB-{d[2:]}", "litery zamiast cyfr"),
    ])


register("postal_code", "Kod pocztowy", "Kontakt i adres", invalid=_postcode_invalid)(
    lambda c: c.get("postal_code", c.fake.postcode))
register("city", "Miejscowość", "Kontakt i adres")(lambda c: c.get("city", c.fake.city))
register("voivodeship", "Województwo", "Kontakt i adres")(lambda c: c.get("voivodeship", c.fake.administrative_unit).lower())
register("full_address", "Pełny adres", "Kontakt i adres")(
    lambda c: f'{FIELDS["street"].gen(c)}, {FIELDS["postal_code"].gen(c)} {FIELDS["city"].gen(c)}')

# ======================================================================= Firma
register("company_name", "Nazwa firmy", "Firma")(
    lambda c: c.get("company", lambda: f"{c.fake.last_name()} {c.rng.choice(['Consulting', 'Logistyka', 'Serwis', 'Systemy', 'Handel', 'Software', 'Budownictwo', 'Media'])} {c.rng.choice(COMPANY_FORMS)}"))
register("nip", "NIP", "Firma", invalid=lambda c: ids.nip_invalid(c.rng))(lambda c: c.get("nip", lambda: ids.nip(c.rng)))
register("nip_formatted", "NIP z myślnikami", "Firma")(
    lambda c: (lambda n: f"{n[:3]}-{n[3:6]}-{n[6:8]}-{n[8:]}")(FIELDS["nip"].gen(c)))
register("regon9", "REGON (9 cyfr)", "Firma", invalid=lambda c: ids.regon9_invalid(c.rng))(
    lambda c: c.get("regon9", lambda: ids.regon9(c.rng)))
register("regon14", "REGON (14 cyfr)", "Firma", invalid=lambda c: ids.regon14_invalid(c.rng))(
    lambda c: ids.regon14(c.rng))
register("krs", "KRS", "Firma", invalid=lambda c: ids.krs_invalid(c.rng))(lambda c: ids.krs(c.rng))

# ======================================================================= Finanse
register("iban", "IBAN (bez spacji)", "Finanse", invalid=lambda c: ids.iban_invalid(c.rng))(lambda c: "PL" + c.nrb)
register("nrb", "Nr rachunku (NRB)", "Finanse", invalid=lambda c: ids.nrb_invalid(c.rng))(lambda c: ids.format_nrb(c.nrb))
register("bank_name", "Bank", "Finanse")(lambda c: ids.BANKS[c.nrb[2:6]])
register("card_number", "Nr karty płatniczej", "Finanse", invalid=lambda c: ids.card_number_invalid(c.rng),
         hint="Visa / Mastercard / Amex, test Luhna")(lambda c: c.get("card", lambda: ids.card_number(c.rng)))
register("card_brand", "Typ karty", "Finanse")(lambda c: ids.card_brand(FIELDS["card_number"].gen(c)))


def _card_expiry_invalid(c: Ctx) -> ids.Invalid:
    today = date.today()
    return c.rng.choice([
        (f"{today.month:02d}/{(today.year - 1) % 100:02d}", "karta wygasła rok temu"),
        (f"13/{(today.year + 2) % 100:02d}", "miesiąc 13"),
        (f"00/{(today.year + 2) % 100:02d}", "miesiąc 00"),
    ])


register("card_expiry", "Data ważności karty", "Finanse", invalid=_card_expiry_invalid, hint="MM/RR")(
    lambda c: f"{c.rng.randint(1, 12):02d}/{(date.today().year + c.rng.randint(1, 5)) % 100:02d}")
register("cvv", "CVV", "Finanse")(lambda c: ids.digits(c.rng, 4 if ids.card_brand(FIELDS["card_number"].gen(c)) == "American Express" else 3))
register("amount", "Kwota (PLN)", "Finanse")(lambda c: f"{c.rng.randint(1, 1_000_000) / 100:.2f}")

# ======================================================================= Inne
register("uuid", "UUID", "Inne")(lambda c: str(uuid.UUID(int=c.rng.getrandbits(128), version=4)))


def _password(c: Ctx) -> str:
    n = max(4, c.opts.password_length)
    special = "!@#$%^&*()-_=+[]{};:,.?"
    pools = [string.ascii_lowercase, string.ascii_uppercase, string.digits, special]
    chars = [c.rng.choice(p) for p in pools] + [c.rng.choice("".join(pools)) for _ in range(n - 4)]
    c.rng.shuffle(chars)
    return "".join(chars)


def _password_invalid(c: Ctx) -> ids.Invalid:
    pwd = _password(c)
    return c.rng.choice([
        (pwd[:5], "za krótkie (5 znaków)"),
        ("".join(ch for ch in pwd if not ch.isdigit()) or "abcdefgh", "bez cyfr"),
        (pwd.lower(), "bez wielkich liter"),
        ("".join(ch for ch in pwd if ch.isalnum()), "bez znaków specjalnych"),
        (f" {pwd} ", "spacje na początku i końcu"),
    ])


register("password", "Hasło", "Inne", invalid=_password_invalid, hint="małe, wielkie litery, cyfry, znaki specjalne")(_password)
register("username", "Login", "Inne")(
    lambda c: f'{translit(c.person["first_name"]).lower()}_{translit(c.person["last_name"]).lower()[:6]}{c.rng.randint(1, 999)}')
register("plate", "Nr rejestracyjny", "Inne")(
    lambda c: f"{c.rng.choice(PLATE_PREFIXES)} {ids.digits(c.rng, c.rng.choice([4, 5]))}{c.rng.choice(['', 'A', 'C', 'K', 'S'])}")
register("ipv4", "Adres IPv4", "Inne", hint="prywatne / testowe zakresy")(
    lambda c: c.rng.choice([f"192.168.{c.rng.randint(0, 255)}.{c.rng.randint(1, 254)}",
                            f"10.{c.rng.randint(0, 255)}.{c.rng.randint(0, 255)}.{c.rng.randint(1, 254)}",
                            f"203.0.113.{c.rng.randint(1, 254)}"]))
register("date", "Data (ostatnie 2 lata)", "Inne")(
    lambda c: c.opts.fmt_date(date.today() - timedelta(days=c.rng.randint(0, 730))))
register("text", "Tekst (zdanie)", "Inne")(lambda c: c.fake.sentence(nb_words=8))


# ======================================================================= API wewnętrzne
def new_ctx(seed: int | None, opts: Options | None = None) -> tuple[Ctx, int]:
    if seed is None:
        seed = random.SystemRandom().randint(1, 2**31 - 1)
    fake = Faker("pl_PL")
    fake.seed_instance(seed)
    return Ctx(fake=fake, rng=random.Random(seed), opts=opts or Options()), seed


def field_catalog() -> list[dict]:
    return [{"key": f.key, "label": f.label, "category": f.category,
             "supports_invalid": f.invalid is not None, "hint": f.hint} for f in FIELDS.values()]


def generate_values(key: str, count: int, invalid: bool, seed: int | None, opts: Options) -> tuple[list[dict], int]:
    f = FIELDS[key]
    if invalid and f.invalid is None:
        raise ValueError(f"Pole '{f.label}' nie ma wariantu niepoprawnego.")
    ctx, seed = new_ctx(seed, opts)
    out = []
    for _ in range(count):
        ctx.reset()
        if invalid:
            value, reason = f.invalid(ctx)
            out.append({"value": value, "reason": reason})
        else:
            out.append({"value": f.gen(ctx), "reason": None})
    return out, seed


def sync_person(change: str, gender: str, birth: date | None, age: int | None,
                first_name: str, last_name: str, opts: Options) -> dict:
    """Przelicza pola powiązane po zmianie jednego z: gender / birth_date / age.

    Zwraca tylko pola, które zmiana unieważnia (wartości już sformatowane).
    """
    ctx, _ = new_ctx(None, opts)
    today = date.today()
    if change == "age":
        if age is None:
            raise ValueError("Brak wieku.")
        oldest = years_ago(today, age + 1) + timedelta(days=1)
        birth = oldest + timedelta(days=ctx.rng.randint(0, (years_ago(today, age) - oldest).days))
    out: dict = {}
    if birth is None:  # np. obecna data jest celowo niepoprawna – losujemy poprawną
        oldest = years_ago(today, opts.max_age + 1) + timedelta(days=1)
        birth = oldest + timedelta(days=ctx.rng.randint(0, (years_ago(today, opts.min_age) - oldest).days))
        out.update(birth_date=opts.fmt_date(birth), age=age_of(birth))
    if change == "gender":
        female = gender == "K"
        first_name = ctx.fake.first_name_female() if female else ctx.fake.first_name_male()
        last_name = ctx.fake.last_name_female() if female else ctx.fake.last_name_male()
    ctx._cache["person"] = {"gender": gender, "first_name": first_name, "last_name": last_name, "birth_date": birth}
    out["pesel"] = FIELDS["pesel"].gen(ctx)
    if change == "gender":
        out.update(first_name=first_name, last_name=last_name, full_name=f"{first_name} {last_name}",
                   email=_email(ctx), username=FIELDS["username"].gen(ctx))
    elif change == "age":
        out["birth_date"] = opts.fmt_date(birth)
    else:
        out["age"] = age_of(birth)
    return out


def generate_records(spec: list[tuple[str, bool]], count: int, seed: int | None, opts: Options) -> tuple[list[dict], int]:
    """spec: lista (klucz_pola, czy_niepoprawny)."""
    for key, invalid in spec:
        if key not in FIELDS:
            raise ValueError(f"Nieznane pole: {key}")
        if invalid and FIELDS[key].invalid is None:
            raise ValueError(f"Pole '{FIELDS[key].label}' nie ma wariantu niepoprawnego.")
    ctx, seed = new_ctx(seed, opts)
    rows = []
    for _ in range(count):
        ctx.reset()
        row = {}
        for key, invalid in spec:
            f = FIELDS[key]
            row[key] = f.invalid(ctx)[0] if invalid else f.gen(ctx)
        rows.append(row)
    return rows, seed
