@echo off
setlocal
set "ROOT=%~dp0..\.."
set "HOME=%ProgramData%\PraxisNotruf\Server"
if not exist "%HOME%" mkdir "%HOME%"
if not exist "%HOME%\data" mkdir "%HOME%\data"
set "PYTHONPATH=%ROOT%"
cd /d "%ROOT%"
:loop
if exist "%ROOT%\runtime\python.exe" (
  "%ROOT%\runtime\python.exe" -m praxisnotruf serve --config "%HOME%\config.json" --data-dir "%HOME%\data"
) else (
  py -3 -m praxisnotruf serve --config "%HOME%\config.json" --data-dir "%HOME%\data"
)
echo Server beendet. Neustart in 3 Sekunden.
timeout /t 3 /nobreak >nul
goto loop
