@echo off
setlocal
cd /d "%~dp0"
echo ==========================================================
echo   VenoreBot Studio - Atualizacao Online
echo ==========================================================
if exist ".venv\Scripts\python.exe" (
    .venv\Scripts\python.exe updater.py --apply
) else (
    py -3 updater.py --apply
)
if errorlevel 1 (
    echo.
    echo Nao foi possivel atualizar agora. Verifique sua internet.
    pause
    exit /b 1
)
echo.
pause
