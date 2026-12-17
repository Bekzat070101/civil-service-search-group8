@echo off
setlocal
cd /d "%~dp0"
if exist "%ProgramFiles%\MySQL\MySQL Server 8.0\bin\mysqld.exe" set "PATH=%ProgramFiles%\MySQL\MySQL Server 8.0\bin;%PATH%"
if not exist ".venv\Scripts\python.exe" (
    echo Setting up Python 3.13 ...
    py -3.13 -m venv .venv || goto failed
)
fc /b requirements.txt .venv\installed.txt >nul 2>&1
if errorlevel 1 (
    .venv\Scripts\python.exe -m pip install --disable-pip-version-check -r requirements.txt || goto failed
    copy /y requirements.txt .venv\installed.txt >nul
)
.venv\Scripts\python.exe -B -u -m ops.demo %* || goto failed
exit /b 0
:failed
echo Check Python 3.13, MySQL Server 8.0 and the error above.
if /i not "%~1"=="--check" pause
exit /b 1
