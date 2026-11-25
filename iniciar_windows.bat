@echo off
cd /d "%~dp0"
if not exist venv (
  echo Creando entorno virtual...
  python -m venv venv
)
call venv\Scripts\activate
pip install -r requirements.txt
echo.
echo Abre en tu navegador: http://127.0.0.1:5000
echo Admin: usuario admin  /  clave admin123
python app.py
pause
