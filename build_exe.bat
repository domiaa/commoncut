@echo off
setlocal
REM ===================================================================
REM  Builds CommonCut.exe.  Double-click this file AFTER unzipping.
REM  Everything is also written to build_log.txt in this folder.
REM ===================================================================
cd /d "%~dp0"
set LOG=%~dp0build_log.txt
echo CommonCut build %date% %time% > "%LOG%"

REM ---- 1. stop if run from inside the zip (Windows temp folder) ----
echo %~dp0 | find /i "\Temp\" >nul
if not errorlevel 1 (
  echo.
  echo  You opened this file from inside the ZIP.
  echo  Right-click the ZIP ^> "Extract All...", open the extracted folder,
  echo  and double-click build_exe.bat there.
  echo Run from zip temp folder >> "%LOG%"
  goto :end
)
if not exist "commoncut_app.py" (
  echo  commoncut_app.py not found next to this file. Extract the whole ZIP first.
  echo commoncut_app.py missing >> "%LOG%"
  goto :end
)

REM ---- 2. find a real Python (py launcher first, then python) ----
set PY=
py -3 -c "import sys; assert sys.version_info >= (3,9)" >nul 2>&1 && set PY=py -3
if not defined PY (
  python -c "import sys; assert sys.version_info >= (3,9)" >nul 2>&1 && set PY=python
)
if not defined PY (
  echo.
  echo  Python 3.9 or newer was NOT found on this PC.
  echo  1. Download it from https://www.python.org/downloads/windows/
  echo  2. In the installer, TICK "Add python.exe to PATH", then Install Now.
  echo  3. Close this window and double-click build_exe.bat again.
  echo  ^(Typing "python" must not open the Microsoft Store.^)
  echo Python not found >> "%LOG%"
  goto :end
)
echo Using: %PY%
%PY% --version >> "%LOG%" 2>&1
%PY% --version

REM ---- 3. install packages ----
echo.
echo [1/3] Installing packages (needs internet, a few minutes)...
%PY% -m pip install --upgrade pip >> "%LOG%" 2>&1
%PY% -m pip install -r requirements.txt pyinstaller >> "%LOG%" 2>&1
if errorlevel 1 (
  echo  Package install FAILED. See build_log.txt ^(internet / proxy?^)
  goto :end
)

REM ---- 4. build ----
echo [2/3] Building CommonCut.exe (1-3 minutes)...
%PY% -m PyInstaller --noconfirm --clean --onefile --windowed --name CommonCut ^
  --collect-submodules ezdxf --collect-data ezdxf commoncut_app.py >> "%LOG%" 2>&1
if not exist "dist\CommonCut.exe" (
  echo  Build FAILED. Send build_log.txt from this folder.
  goto :end
)
copy /Y "examples\commoncut_config.json" "dist\commoncut_config.json" >nul

echo [3/3] Done.
echo.
echo  CommonCut.exe is here:
echo    %~dp0dist\CommonCut.exe
echo  Opening the folder now. You can copy CommonCut.exe (and commoncut_config.json) anywhere.
echo OK: %~dp0dist\CommonCut.exe >> "%LOG%"
explorer "%~dp0dist"

:end
echo.
echo  Log file: %LOG%
pause
