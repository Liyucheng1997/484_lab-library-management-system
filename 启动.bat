@echo off
chcp 65001 >nul
cd /d "%~dp0"
python -c "import flask" 2>nul || (
  echo 第一次运行，正在安装依赖...
  python -m pip install -r requirements.txt || (echo 依赖安装失败，请确认已安装 Python 并且可以联网。 & pause & exit /b 1)
)
python app.py
pause
