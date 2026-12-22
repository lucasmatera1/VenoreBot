@echo off
setlocal EnableExtensions
cd /d "%~dp0"

echo ==========================================================
echo   VenoreBot Studio V2.0 - Instalador Automatico (1-Clique)
echo ==========================================================
echo.

if not exist "requirements.txt" (
    echo ERRO: Extraia o arquivo ZIP antes de executar INSTALAR.bat!
    echo Clique com o botao direito no ZIP e escolha "Extrair tudo...".
    echo.
    pause
    exit /b 1
)

REM --- [1/5] Verificar ou instalar Python 3.12 via winget ---
set "PY_CMD="
py -3.12 --version >nul 2>nul
if not errorlevel 1 set "PY_CMD=py -3.12"
if not defined PY_CMD (
    py -3 --version >nul 2>nul
    if not errorlevel 1 set "PY_CMD=py -3"
)
if not defined PY_CMD (
    python --version >nul 2>nul
    if not errorlevel 1 set "PY_CMD=python"
)
if defined PY_CMD goto py_ok

echo [1/5] Python nao encontrado. Instalando Python 3.12 via winget...
where winget >nul 2>nul
if errorlevel 1 (
    echo ERRO: winget nao disponivel. Instale Python 3.12 manualmente em:
    echo https://www.python.org/downloads/release/python-31210/
    echo Marque "Add python.exe to PATH" na instalacao e rode INSTALAR.bat de novo.
    pause
    exit /b 1
)
winget install --id Python.Python.3.12 -e --source winget --accept-package-agreements --accept-source-agreements
if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" (
    set "PY_CMD="%LOCALAPPDATA%\Programs\Python\Python312\python.exe""
) else (
    set "PY_CMD=py -3"
)
goto py_done

:py_ok
echo [1/5] Python encontrado: %PY_CMD%
:py_done

REM --- [2/5] Verificar ou instalar Tesseract OCR via winget ---
set "TESS_OK="
if exist "C:\Program Files\Tesseract-OCR\tesseract.exe" set "TESS_OK=1"
if exist "%LOCALAPPDATA%\Programs\Tesseract-OCR\tesseract.exe" set "TESS_OK=1"
where tesseract >nul 2>nul
if not errorlevel 1 set "TESS_OK=1"
if defined TESS_OK goto tess_ok

echo [2/5] Tesseract OCR nao encontrado. Instalando via winget...
where winget >nul 2>nul
if errorlevel 1 (
    echo AVISO: Instale o Tesseract manualmente:
    echo https://github.com/UB-Mannheim/tesseract/releases/download/v5.4.0.20240606/tesseract-ocr-w64-setup-5.4.0.20240606.exe
    goto tess_done
)
winget install --id UB-Mannheim.TesseractOCR -e --source winget --accept-package-agreements --accept-source-agreements
goto tess_done

:tess_ok
echo [2/5] Tesseract OCR encontrado.
:tess_done

REM --- [3/5] Baixar idioma Portugues por.traineddata localmente sem precisar de Admin ---
if exist "tessdata\por.traineddata" goto por_ok
echo [3/5] Baixando idioma Portugues para tessdata\por.traineddata...
if not exist "tessdata" mkdir "tessdata"
curl -fsSL -o "tessdata\por.traineddata" "https://github.com/tesseract-ocr/tessdata_fast/raw/main/por.traineddata"
if errorlevel 1 (
    echo AVISO: Falha no curl; tentando via PowerShell...
    powershell -NoProfile -Command "Invoke-WebRequest -UseBasicParsing -Uri 'https://github.com/tesseract-ocr/tessdata_fast/raw/main/por.traineddata' -OutFile 'tessdata\por.traineddata'"
)
goto por_done

:por_ok
echo [3/5] Idioma Portugues ja instalado em tessdata\por.traineddata.
:por_done

REM --- [4/5] Criar ambiente virtual e instalar dependencias Python ---
echo [4/5] Configurando ambiente Python .venv e bibliotecas...
if not exist ".venv\Scripts\python.exe" (
    %PY_CMD% -m venv .venv
    if errorlevel 1 goto erro
)
".venv\Scripts\python.exe" -m pip install --upgrade pip >nul 2>nul
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto erro

REM --- [5/5] Garantir navegador Chromium caso nao exista Google Chrome ---
echo [5/5] Verificando navegador para 2o plano...
set "CHROME_OK="
if exist "C:\Program Files\Google\Chrome\Application\chrome.exe" set "CHROME_OK=1"
if exist "C:\Program Files (x86)\Google\Chrome\Application\chrome.exe" set "CHROME_OK=1"
if not defined CHROME_OK (
    echo Instalando Chromium do Playwright...
    ".venv\Scripts\python.exe" -m playwright install chromium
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
