@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist .venv (
    echo Tworzenie srodowiska wirtualnego...
    python -m venv .venv || goto :error
)
echo Instalacja zaleznosci...
.venv\Scripts\python -m pip install -q -r requirements-dev.txt || goto :error
echo.
echo  Generator danych testowych: http://localhost:8000
echo  Dokumentacja API:           http://localhost:8000/docs
echo  Zatrzymanie: Ctrl+C
echo.
start "" http://localhost:8000
.venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
goto :eof
:error
echo Blad uruchamiania. Sprawdz, czy zainstalowany jest Python 3.11+.
pause
