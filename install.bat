@echo off
chcp 65001 >nul
rem Первичная установка воркера: venv, зависимости, .env
cd /d %~dp0

py -3.11 -m venv .venv || py -3 -m venv .venv
call .venv\Scripts\activate.bat

python -m pip install --upgrade pip
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements.txt

if not exist .env (
    copy .env.example .env
    echo.
    echo Создан .env - открой его и впиши AMQP_URL и COMFY_URL.
)
echo.
echo Готово. Запуск: run.bat
pause
