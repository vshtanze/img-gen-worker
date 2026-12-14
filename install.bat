@echo off
rem First-time worker setup: venv, dependencies, .env
cd /d %~dp0

py -3.11 -m venv .venv || py -3 -m venv .venv
call .venv\Scripts\activate.bat

python -m pip install --upgrade pip
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements.txt

if not exist .env (
    copy .env.example .env
    echo.
    echo Created .env - open it and set AMQP_URL and COMFY_URL.
)
echo.
echo Done. Start with: run.bat
pause
