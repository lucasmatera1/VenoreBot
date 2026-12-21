@echo off
setlocal
cd /d "%~dp0"
echo ==========================================================
echo   VenoreBot Studio - Publicar Nova Versao no GitHub
echo ==========================================================
echo.
echo Dica: antes de publicar, atualize VERSION em diagnostics.py (ex: "2.1").
echo.
set /p NOTES="Descricao curta da atualizacao (Enter para padrao): "
if "%NOTES%"=="" (
    .venv\Scripts\python.exe release.py --publish
) else (
    .venv\Scripts\python.exe release.py --publish --notes "%NOTES%"
)
if errorlevel 1 (
    echo.
    echo ERRO ao publicar release. Confira os logs acima.
    pause
    exit /b 1
)
echo.
echo Release publicada! Todos os amigos ja podem clicar em "Atualizar".
pause
