@echo off
setlocal EnableExtensions
cd /d "%~dp0"
echo ==========================================================
echo   VenoreBot Studio V2.0 - Instalador Automatico (1-Clique)
echo ==========================================================
echo.

REM --- [1/5] Verificar ou instalar Python 3.12 via winget ---
set "PY_CMD="
py -3.12 --version >nul 2>nul && set "PY_CMD=py -3.12"
if not defined PY_CMD (
    py -3 --version >nul 2>nul && set "PY_CMD=py -3"
)
if not defined PY_CMD (
    python --version >nul 2>nul && set "PY_CMD=python"
)
if not defined PY_CMD (
    echo [1/5] Python nao encontrado. Instalando Python 3.12 automaticamente via winget...
    where winget >nul 2>nul || (
        echo ERRO: winget nao disponivel. Instale Python 3.12 manualmente em https://www.python.org/downloads/
        pause
        exit /b 1
    )
    winget install --id Python.Python.3.12 -e --source winget --accept-package-agreements --accept-source-agreements
    if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" (
        set "PY_CMD=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
    ) else (
        set "PY_CMD=py -3"
    )
) else (
    echo [1/5] Python encontrado (%PY_CMD%).
)

REM --- [2/5] Verificar ou instalar Tesseract OCR via winget ---
set "TESS_OK="
if exist "C:\Program Files\Tesseract-OCR\tesseract.exe" set "TESS_OK=1"
if exist "%LOCALAPPDATA%\Programs\Tesseract-OCR\tesseract.exe" set "TESS_OK=1"
where tesseract >nul 2>nul && set "TESS_OK=1"
if not defined TESS_OK (
    echo [2/5] Tesseract OCR nao encontrado. Instalando automaticamente via winget...
    where winget >nul 2>nul && (
        winget install --id UB-Mannheim.TesseractOCR -e --source winget --accept-package-agreements --accept-source-agreements
    ) || (
        echo AVISO: Instale o Tesseract OCR manualmente: https://github.com/UB-Mannheim/tesseract/wiki
    )
) else (
    echo [2/5] Tesseract OCR encontrado.
)

REM --- [3/5] Baixar idioma Portugues (por.traineddata) localmente (sem precisar de Admin!) ---
if not exist "tessdata\por.traineddata" (
    echo [3/5] Baixando pacote de idioma Portugues (por.traineddata) para tessdata\...
    if not exist "tessdata" mkdir "tessdata"
    curl -fsSL -o "tessdata\por.traineddata" "https://github.com/tesseract-ocr/tessdata_fast/raw/main/por.traineddata"
    if errorlevel 1 (
        echo AVISO: Nao foi possivel baixar por.traineddata automaticamente. Confira sua conexao.
    )
) else (
    echo [3/5] Idioma Portugues (tessdata\por.traineddata) ja instalado.
)

REM --- [4/5] Criar ambiente virtual e instalar dependencias Python ---
echo [4/5] Configurando ambiente Python (.venv) e bibliotecas...
if not exist ".venv\Scripts\python.exe" (
    %PY_CMD% -m venv .venv || goto erro
)
.venv\Scripts\python.exe -m pip install --upgrade pip >nul 2>nul
.venv\Scripts\python.exe -m pip install -r requirements.txt || goto erro

REM --- [5/5] Garantir navegador Chromium caso nao exista Google Chrome ---
echo [5/5] Garantindo suporte ao navegador em 2o plano...
if not exist "C:\Program Files\Google\Chrome\Application\chrome.exe" (
    if not exist "C:\Program Files (x86)\Google\Chrome\Application\chrome.exe" (
        .venv\Scripts\python.exe -m playwright install chromium
    )
)

echo.
echo ==========================================================
echo   Instalacao concluida com sucesso!
echo   Agora basta clicar duas vezes em ABRIR.bat
echo ==========================================================
pause
exit /b 0

:erro
echo.
echo ERRO: Falha durante a instalacao. Verifique sua internet e tente novamente.
pause
exit /b 1
