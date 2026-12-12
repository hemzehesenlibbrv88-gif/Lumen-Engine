@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
if exist "Lumen Engine Setup.exe" (
  start "" "Lumen Engine Setup.exe"
  exit /b 0
)
if exist "dist\Lumen Engine Setup.exe" (
  start "" "dist\Lumen Engine Setup.exe"
  exit /b 0
)
echo Lumen Engine 0.3 tek dosyalik kurulum EXE'si henuz uretilmemis.
echo Once install\build_setup.bat dosyasini Windows bilgisayarinda bir kez calistir.
echo Olusan Lumen Engine Setup.exe dosyasi tek basina kurulabilir.
pause
