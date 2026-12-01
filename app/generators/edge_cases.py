"""Wartości brzegowe i „trudne” dane do testowania pól formularzy."""
from __future__ import annotations

from datetime import date, timedelta

from .registry import years_ago

MAX_STRING = 100_000


def case(category: str, name: str, value, description: str = "") -> dict:
    return {"category": category, "name": name, "value": str(value), "description": description}


def counterstring(n: int) -> str:
    """Counterstring (J. Bach): '*3*5*7*9*12*' – każda gwiazdka stoi na pozycji równej poprzedzającej liczbie.
    Po obcięciu pola od razu widać, ile znaków zostało przyjętych."""
    parts: list[str] = []
    pos = n
    while pos > 0:
        token = f"{pos}*"
        if len(token) > pos:
            token = "*"[:pos] if pos == 1 else token[-pos:]
        parts.append(token)
        pos -= len(token)
    return "".join(reversed(parts))[:n]


def string_cases(min_len: int, max_len: int) -> list[dict]:
    max_len = max(0, min(max_len, MAX_STRING))
    min_len = max(0, min(min_len, max_len))
    cat = "Długość tekstu"
    out = []
    lengths = sorted({min_len - 1, min_len, min_len + 1, max_len - 1, max_len, max_len + 1} - {-1})
    for n in lengths:
        tag = []
        if n == min_len:
            tag.append("= minimum")
        if n == min_len - 1:
            tag.append("minimum − 1 → powinno być odrzucone")
        if n == min_len + 1:
            tag.append("minimum + 1")
        if n == max_len:
            tag.append("= maksimum")
        if n == max_len - 1:
            tag.append("maksimum − 1")
        if n == max_len + 1:
            tag.append("maksimum + 1 → powinno być odrzucone")
        out.append(case(cat, f"{n} znaków (counterstring)", counterstring(n), ", ".join(tag)))
    out.append(case(cat, f"{max_len} × litera 'a'", "a" * max_len, "= maksimum"))
    out.append(case(cat, f"{max_len} × 'ż' (znaki 2-bajtowe w UTF-8)", "ż" * max_len,
                    f"{max_len * 2} bajtów – sprawdza, czy limit liczony jest w znakach czy w bajtach"))

    cat = "Białe znaki"
    out += [
        case(cat, "Pusty ciąg", "", "pole wymagane?"),
        case(cat, "Jedna spacja", " ", "czy spacja przechodzi jako wartość niepusta?"),
        case(cat, "Same spacje", "     "),
        case(cat, "Spacje na początku i końcu", "  Jan Kowalski  ", "czy wartość jest przycinana (trim)?"),
        case(cat, "Tabulator", "Jan\tKowalski"),
        case(cat, "Znak nowej linii", "Jan\nKowalski", "pole jednowierszowe z \\n"),
        case(cat, "Spacja niełamiąca (NBSP)", "Jan\N{NO-BREAK SPACE}Kowalski", "wygląda jak spacja, ale to U+00A0"),
        case(cat, "Znak o zerowej szerokości", "Jan\N{ZERO WIDTH SPACE}Kowalski", "niewidoczny U+200B w środku"),
    ]

    cat = "Znaki specjalne i Unicode"
    out += [
        case(cat, "Polskie znaki", "Zażółć gęślą jaźń"),
        case(cat, "Polskie wielkie litery", "ZAŻÓŁĆ GĘŚLĄ JAŹŃ"),
        case(cat, "Nazwisko z apostrofem", "O'Connor", "częsty błąd przy zapytaniach SQL"),
        case(cat, "Nazwisko dwuczłonowe", "Nowak-Kowalska"),
        case(cat, "Emoji", "Test 😀👍🏽🇵🇱"),
        case(cat, "Znaki diakrytyczne łączone (NFD)", "Zaz\N{COMBINING DOT ABOVE}o\N{COMBINING ACUTE ACCENT}łc\N{COMBINING ACUTE ACCENT}", "„Zażółć” zapisane jako litera + znak łączący – wygląda tak samo, inne bajty"),
        case(cat, "Pismo od prawej do lewej", "مرحبا שלום", "arabski i hebrajski"),
        case(cat, "Alfabety niełacińskie", "Привет 你好 こんにちは"),
        case(cat, "Znaki specjalne ASCII", "!@#$%^&*()_+-=[]{}|;:'\",.<>/?`~\\"),
        case(cat, "Cudzysłowy typograficzne", "„Test” ‘test’ «test»"),
        case(cat, "Znaki matematyczne/waluty", "€ £ ¥ ± × ÷ ≠ ≤ ≥ ∞ ½"),
    ]

    cat = "Bezpieczeństwo (czy wartość jest escapowana)"
    out += [
        case(cat, "XSS – tag script", "<script>alert('XSS')</script>", "nie powinien się wykonać"),
        case(cat, "XSS – obrazek z onerror", "\"><img src=x onerror=alert(1)>"),
        case(cat, "XSS – link javascript:", "javascript:alert(1)"),
        case(cat, "HTML", "<b>pogrubione</b> <i>kursywa</i>", "czy HTML wyświetla się jako tekst?"),
        case(cat, "SQL injection – OR", "' OR '1'='1", "nie powinno zwrócić wszystkich rekordów"),
        case(cat, "SQL injection – komentarz", "admin'--"),
        case(cat, "SQL injection – DROP", "'; DROP TABLE users;--"),
        case(cat, "Template injection", "{{7*7}} ${7*7} <%= 7*7 %>", "jeśli pojawi się 49 – błąd"),
        case(cat, "Path traversal", "../../../etc/passwd"),
        case(cat, "CSV/Excel injection", "=HYPERLINK(\"http://example.com\",\"klik\")", "groźne po eksporcie do Excela"),
        case(cat, "CSV injection – formuła", "=1+1"),
        case(cat, "Wartości specjalne", "null", "tekst 'null' (np. nazwisko Null)"),
        case(cat, "Wartości specjalne", "undefined"),
        case(cat, "Wartości specjalne", "NaN"),
    ]
    return out


def number_cases(min_val: float, max_val: float, decimals: int = 0) -> list[dict]:
    cat = "Liczby – wartości brzegowe"
    step = 10 ** -decimals if decimals > 0 else 1

    def fmt(x: float) -> str:
        return f"{x:.{decimals}f}" if decimals > 0 else str(int(x))

    out = [
        case(cat, "minimum − krok", fmt(min_val - step), "powinno być odrzucone"),
        case(cat, "minimum", fmt(min_val)),
        case(cat, "minimum + krok", fmt(min_val + step)),
        case(cat, "środek przedziału", fmt((min_val + max_val) / 2)),
        case(cat, "maksimum − krok", fmt(max_val - step)),
        case(cat, "maksimum", fmt(max_val)),
        case(cat, "maksimum + krok", fmt(max_val + step), "powinno być odrzucone"),
    ]
    cat = "Liczby – nietypowe dane"
    out += [
        case(cat, "Zero", "0"),
        case(cat, "Minus zero", "-0"),
        case(cat, "Liczba ujemna", "-1"),
        case(cat, "Przecinek dziesiętny", "1,5", "polski format"),
        case(cat, "Kropka dziesiętna", "1.5"),
        case(cat, "Więcej miejsc po przecinku niż dozwolone", fmt(min_val) + ("1" if decimals else ".001")),
        case(cat, "Notacja wykładnicza", "1e3"),
        case(cat, "Wiodące zera", "007"),
        case(cat, "Spacja jako separator tysięcy", "1 000"),
        case(cat, "Spacje wokół liczby", " 42 "),
        case(cat, "Tekst zamiast liczby", "abc"),
        case(cat, "Max int32", "2147483647"),
        case(cat, "Max int32 + 1", "2147483648", "przepełnienie typu int"),
        case(cat, "Max int64 + 1", "9223372036854775808"),
        case(cat, "Bardzo długa liczba", "9" * 50),
    ]
    return out


def date_cases(age_limit: int | None = None, today: date | None = None) -> list[dict]:
    today = today or date.today()
    iso = lambda d: d.isoformat()  # noqa: E731
    pl = lambda d: d.strftime("%d.%m.%Y")  # noqa: E731
    cat = "Daty – względne"
    out = [
        case(cat, "Dziś", iso(today), pl(today)),
        case(cat, "Wczoraj", iso(today - timedelta(days=1)), pl(today - timedelta(days=1))),
        case(cat, "Jutro", iso(today + timedelta(days=1)), pl(today + timedelta(days=1)) + " – data w przyszłości"),
    ]
    if age_limit:
        exact = years_ago(today, age_limit)
        out += [
            case(f"Wiek graniczny {age_limit} lat", f"Kończy {age_limit} lat dziś", iso(exact), f"{pl(exact)} – powinno przejść"),
            case(f"Wiek graniczny {age_limit} lat", f"Kończy {age_limit} lat jutro", iso(exact + timedelta(days=1)),
                 f"{pl(exact + timedelta(days=1))} – powinno być odrzucone"),
            case(f"Wiek graniczny {age_limit} lat", f"Skończył {age_limit} lat wczoraj", iso(exact - timedelta(days=1)),
                 pl(exact - timedelta(days=1))),
        ]
    cat = "Daty – brzegowe i niepoprawne"
    out += [
        case(cat, "29 lutego w roku przestępnym", "2024-02-29", "29.02.2024 – poprawna"),
        case(cat, "29 lutego w roku nieprzestępnym", "2023-02-29", "29.02.2023 – niepoprawna"),
        case(cat, "29 lutego 1900", "1900-02-29", "1900 nie był przestępny – niepoprawna"),
        case(cat, "29 lutego 2000", "2000-02-29", "2000 był przestępny – poprawna"),
        case(cat, "31 kwietnia", "2024-04-31", "niepoprawna"),
        case(cat, "Miesiąc 13", "2024-13-01", "niepoprawna"),
        case(cat, "Dzień 00", "2024-01-00", "niepoprawna"),
        case(cat, "Ostatni dzień roku", "2024-12-31"),
        case(cat, "Pierwszy dzień roku", "2025-01-01"),
        case(cat, "1 stycznia 1900", "1900-01-01"),
        case(cat, "Przed 1900", "1899-12-31"),
        case(cat, "Epoka Unix", "1970-01-01"),
        case(cat, "Problem roku 2038", "2038-01-19", "koniec 32-bitowego czasu Unix"),
        case(cat, "Maksymalna data", "9999-12-31"),
        case(cat, "Zmiana czasu na letni (PL)", "2025-03-30T02:30:00", "ta godzina nie istnieje w strefie Europe/Warsaw"),
        case(cat, "Format amerykański", "12/31/2024", "MM/DD/RRRR"),
        case(cat, "Format z kropkami", "31.12.2024"),
        case(cat, "Rok dwucyfrowy", "31.12.24"),
        case(cat, "Tekst zamiast daty", "wczoraj"),
    ]
    return out
