# 🧪 Generator danych testowych

Aplikacja webowa wspierająca testy manualne (i automatyczne przez REST API):

| Zakładka | Co robi |
|---|---|
| **Szybki generator** | Pojedyncze wartości do skopiowania jednym kliknięciem: osoba, adres, firma, finanse i inne. Przełącznik **✗** generuje wartość celowo niepoprawną i pokazuje, co w niej jest nie tak. Pola osoby są powiązane: zmiana płci, daty urodzenia lub wieku przelicza PESEL, imię i pozostałe zależne wartości. |
| **Rekordy i eksport** | Wiele spójnych rekordów (PESEL zgodny z datą urodzenia i płcią, e-mail z imienia i nazwiska) z eksportem do **CSV, XLSX, JSON, SQL INSERT**. Opcja *seed* pozwala odtworzyć te same dane, a zestawy pól można zapisać jako **szablony**. |
| **Wartości brzegowe** | Długości tekstu (min−1 … max+1, *counterstring*), białe i niewidoczne znaki, Unicode, emoji, XSS/SQLi (do sprawdzenia escapowania), liczby graniczne, daty (29 lutego, wiek graniczny 18 lat itd.). |
| **Pliki** | Pliki o **dokładnie zadanym rozmiarze co do bajta**: PDF, DOCX, XLSX, TXT, CSV, JSON, XML, HTML, JPG, PNG, GIF, BMP, WEBP, TIFF, SVG, WAV, ZIP, BIN. Wygenerowane pliki są poprawne i otwierają się w zwykłych programach. |
| **Walidator** | Sprawdza PESEL, NIP, REGON, IBAN/NRB, kartę płatniczą, dowód osobisty i paszport, a w razie błędu wyjaśnia, co jest nie tak. |

Dokumentacja API (Swagger): `http://localhost:8000/docs`.

### Przykłady użycia API
```
GET  /api/generate/pesel?count=5&invalid=true&seed=42     # 5 błędnych PESEL-i, powtarzalnych dzięki seed
GET  /api/files/generate?format=pdf&size=2&unit=MB&filename=raport.pdf
GET  /api/files/generate?format=png&size=500&unit=KB&width=1024&height=768
POST /api/export                                          # rekordy do CSV / XLSX / JSON / SQL
```
Przy generowaniu pliku nagłówek odpowiedzi `X-Note` zawiera ewentualne uwagi (np. zmniejszenie obrazu przy bardzo małym rozmiarze).

## Uruchomienie lokalne (Windows)

Wymagany **Python 3.11+**.

1. Kliknij dwukrotnie **`start.bat`**.
2. Przy pierwszym uruchomieniu zainstalują się zależności, co zajmuje około minuty.
3. Przeglądarka otworzy się sama na `http://localhost:8000`.

Aplikacja nasłuchuje tylko na `127.0.0.1`. Zatrzymujesz ją klawiszami `Ctrl+C` w oknie konsoli. Na Linuksie i macOS zamiast `start.bat` użyj `./start.sh`.

### Testy automatyczne
Testy (pytest) obejmują generatory, walidatory, pliki i API. Zależności testowe są w `requirements-dev.txt`, a `start.bat` instaluje je automatycznie.
```
.venv\Scripts\python -m pytest
```

## Wdrożenie na VPS (Docker)

Wymagania: serwer z Dockerem i Docker Compose oraz domena (rekord A wskazujący na IP serwera).
Otwarte muszą być porty 80 i 443.

```bash
# 1. Skopiuj katalog projektu na serwer (git clone / scp)
# 2. Konfiguracja
cp .env.example .env
nano .env            # ustaw DOMAIN, APP_USER, APP_PASSWORD
# 3. Start
docker compose up -d --build
```

Po chwili aplikacja jest dostępna pod `https://twoja-domena`. Certyfikat HTTPS pobiera i odnawia automatycznie Caddy.

- **Logowanie:** gdy w `.env` ustawione są `APP_USER` i `APP_PASSWORD`, przeglądarka poprosi o login i hasło. Na VPS ustaw je zawsze.
- **Aktualizacja:** `git pull && docker compose up -d --build`
- **Logi:** `docker compose logs -f app`
- **Kopia zapasowa szablonów:** wolumen `app-data` (plik `app.db`), np.
  `docker compose cp app:/data/app.db ./backup-app.db`

## Konfiguracja (zmienne środowiskowe)

| Zmienna | Domyślnie | Opis |
|---|---|---|
| `APP_USER`, `APP_PASSWORD` | puste | włączają logowanie (Basic Auth) |
| `MAX_RECORDS` | 10000 | maks. liczba rekordów w jednym eksporcie |
| `MAX_FILE_MB` | 100 | maks. rozmiar generowanego pliku |
| `DATA_DIR` | `./data` (w Dockerze `/data`) | katalog bazy SQLite z szablonami |
| `DOMAIN` | brak | domena dla Caddy (tylko wdrożenie na VPS, w `.env`) |

## Jak działa dokładny rozmiar pliku

Najpierw powstaje prawdziwy plik z przykładową treścią (tekst, tabela, obraz z opisem). Brakujące bajty trafiają
w miejsce, które programy pomijają przy wyświetlaniu:

| Format | Gdzie trafia wypełnienie |
|---|---|
| XML, HTML, SVG, DOCX, XLSX | komentarz XML |
| PDF | nieużywany strumień danych |
| PNG | dodatkowy chunk |
| JPG | segment komentarza |
| GIF | blok komentarza |
| ZIP | nieskompresowany plik `losowe.bin` |

Dzięki temu rozmiar zgadza się co do bajta, a plik nadal jest poprawny.

**Ograniczenia:**
- Maksymalny rozmiar ogranicza `MAX_FILE_MB`. Wymiary obrazów mieszczą się w zakresie 16–8000 px.
- Dla bardzo małych rozmiarów aplikacja ogranicza treść, a obrazy zmniejsza i informuje o tym.
- WEBP musi mieć parzystą liczbę bajtów, bo wymaga tego format RIFF.

## Dane – zastrzeżenia

Wszystkie dane są **fikcyjne**:
- Numery PESEL, NIP, REGON, IBAN i kart mają poprawne sumy kontrolne, ale są losowe.
- E-maile używają zarezerwowanych domen `example.*`.
- Numery kart to wyłącznie numery do testów walidacji formularzy, a nie prawdziwe karty.

## Struktura projektu

```
app/
  main.py               # FastAPI: UI + REST API, logowanie
  config.py, db.py      # konfiguracja, szablony w SQLite
  exporters.py          # CSV / JSON / XLSX / SQL
  generators/
    identifiers.py      # PESEL, NIP, REGON, KRS, dowód, paszport, IBAN, karty (poprawne i błędne)
    registry.py         # rejestr pól i spójne rekordy
    edge_cases.py       # wartości brzegowe
  validators/           # algorytmy sum kontrolnych i walidacja
  files/generator.py    # pliki o zadanym rozmiarze (18 formatów)
  templates/, static/   # interfejs (HTML + czysty JS, bez budowania)
tests/                  # pytest (API, generatory, walidatory, pliki)
deploy/Caddyfile        # reverse proxy z HTTPS
Dockerfile, docker-compose.yml, .env.example   # wdrożenie na VPS
start.bat, start.sh     # uruchomienie lokalne
requirements.txt, requirements-dev.txt
```
