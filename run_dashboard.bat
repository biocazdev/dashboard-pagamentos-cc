@echo off
setlocal enabledelayedexpansion
rem =========================================================
rem run_dashboard.bat - Pagamentos por Centro de Custo
rem Instala dependencias (na primeira vez) e abre o dashboard.
rem =========================================================
cd /d %~dp0

echo ============================================================
echo   Pagamentos por Centro de Custo - Biocaz / Protheus
echo ============================================================
echo.

set PY_CMD=
where python >nul 2>nul
if not errorlevel 1 (set PY_CMD=python) else (
    where py >nul 2>nul
    if not errorlevel 1 set PY_CMD=py
)
if "%PY_CMD%"=="" (
    echo [ERRO] Python nao encontrado no PATH. Instale o Python 3.10+.
    pause
    exit /b 1
)

if not exist "venv\Scripts\activate.bat" (
    echo [1/4] Criando ambiente virtual em .\venv ...
    %PY_CMD% -m venv venv || (echo [ERRO] Falha ao criar o venv. & pause & exit /b 1)
) else (
    echo [1/4] Ambiente virtual ja existe.
)
call "venv\Scripts\activate.bat"

if not exist "venv\.deps_ok" (
    echo [2/4] Instalando dependencias...
    python -m pip install --upgrade pip >nul
    pip install -r requirements.txt || (echo [ERRO] Falha no pip install. & pause & exit /b 1)
    echo ok> "venv\.deps_ok"
) else (
    echo [2/4] Dependencias ja instaladas.
)

if not exist ".env" (
    echo [3/4] Criando .env a partir de .env.example ^(modo DEMO^)...
    copy ".env.example" ".env" >nul
) else (
    echo [3/4] Arquivo .env encontrado.
)

echo [4/4] Abrindo o dashboard em http://localhost:8507 ...
streamlit run app.py --server.port 8507 --server.headless false
pause
