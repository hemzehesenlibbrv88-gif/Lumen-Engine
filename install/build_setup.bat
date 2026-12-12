@echo off
setlocal EnableExtensions
chcp 65001 >nul
cd /d "%~dp0.."
title Lumen Engine Setup EXE Builder
set "PY="
for %%V in (3.13 3.12 3.11 3.10) do if not defined PY (
  py -%%V -c "import sys" >nul 2>&1 && for /f "delims=" %%P in ('py -%%V -c "import sys;print(sys.executable)"') do set "PY=%%P"
)
if not defined PY (
  echo Python 3.10+ bulunamadi. Python'i kurup tekrar dene.
  pause
  exit /b 1
)
set "BUILD_ENV=%TEMP%\LumenSetupBuildEnv"
if not exist "%BUILD_ENV%\Scripts\python.exe" "%PY%" -m venv "%BUILD_ENV%"
"%BUILD_ENV%\Scripts\python.exe" -m pip install --disable-pip-version-check --upgrade pyinstaller
if errorlevel 1 goto fail
if not exist "dist" mkdir dist
"%BUILD_ENV%\Scripts\python.exe" -m PyInstaller --noconfirm --clean --onefile --windowed --name "Lumen Engine Setup" --icon "payload\assets\logo.ico" --add-data "payload;payload" "setup\standalone_installer.py"
if errorlevel 1 goto fail
if exist "dist\Lumen Engine Setup.exe" (
  echo.
  copy /y "dist\Lumen Engine Setup.exe" "Lumen Engine Setup.exe" >nul
  echo [OK] Tek dosyalik kurulum hazir: Lumen Engine Setup.exe
  echo Bu EXE'yi tek basina baska bilgisayara kopyalayabilirsin.
  pause
  exit /b 0
)
:fail
echo [HATA] Kurulum EXE'si olusturulamadi.
pause
exit /b 1
