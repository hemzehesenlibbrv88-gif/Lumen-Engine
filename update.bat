@echo off
setlocal
cd /d "%~dp0"
set "DEST=D:\Lumen Engine"
if not exist "%DEST%\install.json" set "DEST=C:\Lumen Engine"
if not exist "%DEST%\install.json" (
  echo Lumen Engine kurulumu bulunamadi. apply_update.py icinde kurulum yolunu belirt.
  pause
  exit /b 2
)
set "PYW=%DEST%\runtime\venv\Scripts\pythonw.exe"
if not exist "%PYW%" (
  echo Python ortamı bulunamadı. Tam kurulum paketiyle onarım yap.
  pause
  exit /b 3
)
rem Yükseltme penceresiz olarak arka planda çalışır.
start "" /b "%PYW%" "%~dp0apply_update.py" "%DEST%"
exit /b 0
