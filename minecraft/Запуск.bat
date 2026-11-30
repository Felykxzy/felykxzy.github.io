@echo off
chcp 65001 >nul
setlocal EnableDelayedExpansion
cd /d "%~dp0"
title Zeksi Launcher

rem ---- 1. Есть ли файлы программы рядом? Чего нет, то скачиваем ----
for %%F in (zeksi_qt.py zeksi_i18n.py zeksi_app.py zeksi_launcher.py mc_core.py zeksi_modpack.py launcher-ui\index.html) do (
  if not exist "%%F" (
    echo Не нашёл файл %%F, скачиваю его...
    if not exist "launcher-ui" mkdir "launcher-ui"
    set "U=%%F"
    set "U=!U:\=/!"
    powershell -NoProfile -ExecutionPolicy Bypass -Command "try { [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12; Invoke-WebRequest -UseBasicParsing 'https://raw.githubusercontent.com/Felykxzy/felykxzy.github.io/main/minecraft/!U!' -OutFile '%%F' } catch { exit 1 }"
    if errorlevel 1 (
      echo.
      echo Не получилось скачать. Проверь интернет и запусти этот файл ещё раз.
      pause
      exit /b 1
    )
  )
)

rem ---- 2. Ищем Python ----
call :findpy
if defined PY goto :run

echo Python не найден. Скачиваю и ставлю его сам.
echo Это займёт пару минут, права администратора не нужны.
set "ARCH=amd64"
if /i "%PROCESSOR_ARCHITECTURE%"=="ARM64" set "ARCH=arm64"
set "INST=%TEMP%\python-zeksi-setup.exe"
powershell -NoProfile -ExecutionPolicy Bypass -Command "try { [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12; Invoke-WebRequest -UseBasicParsing 'https://www.python.org/ftp/python/3.12.8/python-3.12.8-!ARCH!.exe' -OutFile '!INST!' } catch { exit 1 }"
if errorlevel 1 goto :manual
echo Ставлю Python...
start /wait "" "!INST!" /quiet InstallAllUsers=0 PrependPath=1 Include_tcltk=1 Include_launcher=1 Include_test=0 Include_doc=0
del "!INST!" >nul 2>&1
call :findpy
if defined PY goto :run

:manual
echo.
echo Не получилось поставить Python сам.
echo Скачай его вручную: https://www.python.org/downloads/
echo При установке поставь галочку "Add python.exe to PATH", потом запусти этот файл снова.
start "" "https://www.python.org/downloads/"
pause
exit /b 1

:run
"%PY%" -c "import PySide6" >nul 2>&1 || (
  echo Ставлю окно приложения ^(PySide6^), один раз, около минуты...
  "%PY%" -m pip install --user PySide6 >nul 2>&1
)
"%PY%" -c "import PySide6" >nul 2>&1 && ( "%PY%" "%~dp0zeksi_qt.py" ) || ( "%PY%" "%~dp0zeksi_app.py" )
pause
exit /b 0

:findpy
set "PY="
for %%C in (py python) do (
  if not defined PY (
    %%C -c "import sys, tkinter; sys.exit(0 if sys.version_info >= (3, 8) else 1)" >nul 2>&1 && set "PY=%%C"
  )
)
if defined PY exit /b 0
rem Только что установленный Python может быть ещё не в PATH этого окна, ищем в его папке
for /d %%D in ("%LOCALAPPDATA%\Programs\Python\Python3*") do (
  if exist "%%D\python.exe" set "PY=%%D\python.exe"
)
exit /b 0
