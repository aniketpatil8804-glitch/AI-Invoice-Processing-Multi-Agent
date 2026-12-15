@echo off
cd /d "%~dp0"
echo ==========================================================
echo Starting AI Invoice Processing Dashboard on Localhost...
echo ==========================================================

if exist .venv\Scripts\python.exe (
    set "PYTHON_CMD=.venv\Scripts\python.exe"
) else (
    set "PYTHON_CMD=python"
)

echo.
echo Launching Streamlit on http://localhost:8501...
echo (Streamlit will open the dashboard in your default browser)
echo.
%PYTHON_CMD% -m streamlit run app.py --server.headless false --server.port 8501
if %ERRORLEVEL% neq 0 (
    echo.
    echo Application stopped with error code %ERRORLEVEL%.
)
pause
