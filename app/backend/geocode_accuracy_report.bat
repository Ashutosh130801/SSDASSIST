@echo off
REM ============================================================
REM  Geocoding accuracy report (READ-ONLY - changes nothing).
REM  Uses the same .venv and .env (PostgreSQL DATABASE_URL) as run_postgres.bat.
REM  Double-click = this month.  For every month run:  geocode_accuracy_report.bat --all
REM ============================================================
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\activate.bat" (
  echo  .venv not found here. Run run_postgres.bat once first, then run this again.
  goto :end
)
if not exist ".env" (
  echo  .env not found in app\backend - it holds the PostgreSQL DATABASE_URL.
  goto :end
)
call .venv\Scripts\activate.bat
python geocode_accuracy_report.py %*

:end
echo.
pause
