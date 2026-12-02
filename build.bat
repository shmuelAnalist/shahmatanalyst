@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ==================================================
echo   ShahmatAnalyst - build the Windows program
echo ==================================================
set PY=python
where python >nul 2>nul || set PY=py
py -3.12 --version >nul 2>nul && set PY=py -3.12
echo Using: %PY%
%PY% --version >nul 2>nul || (
  echo Python was not found. Install Python 3.12 from https://www.python.org and run this again.
  pause
  exit /b 1
)
echo.
echo [1/4] Installing build tools ...
%PY% -m pip install --upgrade chess "pyinstaller==6.11.1"
if errorlevel 1 ( echo pip install failed. & pause & exit /b 1 )
rem the bootloader is what every exe is made from - antivirus programs sometimes delete it
%PY% -c "import PyInstaller,os,sys;d=os.path.join(os.path.dirname(PyInstaller.__file__),'bootloader','Windows-64bit-intel','runw.exe');sys.exit(0 if os.path.isfile(d) else 1)"
if errorlevel 1 (
  echo    PyInstaller bootloader is missing - reinstalling it ...
  %PY% -m pip install --force-reinstall --no-cache-dir --no-deps "pyinstaller==6.11.1"
  %PY% -c "import PyInstaller,os,sys;d=os.path.join(os.path.dirname(PyInstaller.__file__),'bootloader','Windows-64bit-intel','runw.exe');sys.exit(0 if os.path.isfile(d) else 1)"
  if errorlevel 1 (
    echo.
    echo  =============================================================
    echo   PyInstaller's bootloader files keep disappearing.
    echo   Your antivirus ^(ESET / Windows Security^) is deleting them.
    echo   Pause the antivirus for 10 minutes and run build.bat again.
    echo  =============================================================
    pause
    exit /b 1
  )
)
%PY% -m pip install --upgrade pywebview
%PY% -c "import webview" 2>nul
if errorlevel 1 (
  echo.
  echo  NOTE: pywebview could not be installed for this Python version.
  echo        ShahmatAnalyst will still work, but it will open inside the web browser.
  echo        For its own window, install Python 3.12 and run build again.
  echo.
)
echo.
echo [2/4] Building ShahmatAnalyst ...
rem the program is built as a folder (dist\ShahmatAnalyst) - antivirus programs trust this more than one big exe
if exist "dist\ShahmatAnalyst.exe" del /q "dist\ShahmatAnalyst.exe"
rem a running copy locks the old exe - close it first
taskkill /F /T /IM ShahmatAnalyst.exe >nul 2>nul
taskkill /F /T /IM ChessAnalyst.exe >nul 2>nul
taskkill /F /T /IM Kibitz.exe >nul 2>nul
timeout /t 2 /nobreak >nul
%PY% -m PyInstaller --noconfirm --clean --onedir --windowed --name ShahmatAnalyst --icon icon.ico ^
  --add-data "app.html;." --add-data "openings.tsv;." --add-data "icon.png;." --add-data "icon.ico;." --add-data "pieces;pieces" --add-data "LICENSES.txt;." --collect-all webview --collect-all clr_loader --collect-all pythonnet ^
  shahmatanalyst.py
if errorlevel 1 ( echo Build failed. & pause & exit /b 1 )
rem antivirus programs sometimes delete a freshly built exe right away
timeout /t 3 /nobreak >nul
if not exist "dist\ShahmatAnalyst\ShahmatAnalyst.exe" (
  echo.
  echo  =============================================================
  echo   dist\ShahmatAnalyst\ShahmatAnalyst.exe was built, but it is gone now.
  echo   Most likely Windows Security removed it by mistake
  echo   ^(this happens a lot with programs made with PyInstaller^).
  echo.
  echo   What to do:
  echo    1. Open Windows Security - Virus and threat protection -
  echo       Protection history, find ShahmatAnalyst.exe and Restore it.
  echo    2. In Virus and threat protection settings - Exclusions,
  echo       add this folder:  %~dp0
  echo    3. Run build.bat again.
  echo  =============================================================
  pause
  exit /b 1
)
echo    OK: dist\ShahmatAnalyst\ShahmatAnalyst.exe
echo.
echo [3/4] Moving your existing games into ShahmatAnalyst ...
taskkill /F /T /IM Kibitz.exe >nul 2>nul
taskkill /F /T /IM ChessAnalyst.exe >nul 2>nul
taskkill /F /T /IM ShahmatAnalyst.exe >nul 2>nul
timeout /t 2 /nobreak >nul
for %%N in (ChessAnalyst Kibitz) do (
  if exist "%APPDATA%\%%N" if not exist "%APPDATA%\ShahmatAnalyst" (
    move "%APPDATA%\%%N" "%APPDATA%\ShahmatAnalyst" >nul && echo    Data moved from %%N.
  )
)
if not exist "%APPDATA%\ShahmatAnalyst" mkdir "%APPDATA%\ShahmatAnalyst"
set OLD=
if exist "..\games.db" set OLD=..
if exist "games.db" set OLD=.
if defined OLD (
  if not exist "%APPDATA%\ShahmatAnalyst\games.db" copy /y "%OLD%\games.db" "%APPDATA%\ShahmatAnalyst\games.db" >nul && echo    games copied.
  if exist "%OLD%\engine" if not exist "%APPDATA%\ShahmatAnalyst\engine" xcopy /e /i /q "%OLD%\engine" "%APPDATA%\ShahmatAnalyst\engine" >nul && echo    Stockfish copied.
)
echo.
echo [4/4] Installer ...
set ISCC=
for %%D in ("%ProgramFiles%\Inno Setup 7" "%ProgramFiles(x86)%\Inno Setup 7" "%LOCALAPPDATA%\Programs\Inno Setup 7" "%ProgramFiles(x86)%\Inno Setup 6" "%ProgramFiles%\Inno Setup 6" "%LOCALAPPDATA%\Programs\Inno Setup 6") do (
  if not defined ISCC if exist "%%~D\ISCC.exe" set "ISCC=%%~D\ISCC.exe"
)
rem also look where Windows says Inno Setup was installed, and on the PATH
for %%K in ("HKLM\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall" "HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall" "HKCU\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall") do (
  for %%V in ("Inno Setup 7_is1" "Inno Setup 6_is1") do (
    if not defined ISCC for /f "tokens=2,*" %%A in ('reg query "%%~K\%%~V" /v InstallLocation 2^>nul ^| find "InstallLocation"') do (
      if exist "%%~BISCC.exe" set "ISCC=%%~BISCC.exe"
      if exist "%%~B\ISCC.exe" set "ISCC=%%~B\ISCC.exe"
    )
  )
)
if not defined ISCC for /f "delims=" %%I in ('where ISCC.exe 2^>nul') do if not defined ISCC set "ISCC=%%I"
if defined ISCC echo    Inno Setup: %ISCC%
if defined ISCC (
  "%ISCC%" installer.iss
  echo    Installer created: dist\ShahmatAnalyst-Setup.exe
  rem the same file again under a second name: the in-app update downloads this one, so GitHub counts updates apart from new installs
  copy /y "dist\ShahmatAnalyst-Setup.exe" "dist\ShahmatAnalyst-Update.exe" >nul && echo    Update file created: dist\ShahmatAnalyst-Update.exe
  echo    Upload BOTH files to the GitHub release.
) else (
  echo    Inno Setup was not found - skipping the installer.
  echo    ^(If it is installed, your antivirus may have removed ISCC.exe - reinstall Inno Setup.^)
  echo    The program itself is ready: dist\ShahmatAnalyst\ShahmatAnalyst.exe
)
echo.
echo Done.
pause
