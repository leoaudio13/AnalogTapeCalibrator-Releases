@echo off
REM AnalogTapeCalibrator - Windows build (double-click this file)
REM Result: AnalogTapeCalibrator-<version>-Windows-Setup.exe next to this file (double-click = installed, with uninstaller)
REM Clarity Productions - Engineered for Clarity.
setlocal
set "SRC=%~dp0"
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
REM pushd (not cd) also works from a shared/network folder such as \\Mac\Home\... (Parallels)
REM where cd falls back to C:\Windows.
pushd "%SRC%" || goto :nocd
echo.
echo === AnalogTapeCalibrator - Windows build ===
echo.
REM Build on a local copy when the project is on a network/shared folder or a read-only place:
REM Python environments and PyInstaller are slow or fail on network drives.
set "LOCAL="
if "%SRC:~0,2%"=="\\" set "LOCAL=1"
copy nul ".write_test" >nul 2>&1 && (del ".write_test" >nul 2>&1) || set "LOCAL=1"
if not defined LOCAL goto :here
set "WORK=%USERPROFILE%\AnalogTapeCalibrator-build"
echo Project is on a shared/network folder - copying it to %WORK% ...
robocopy "%CD%" "%WORK%" /MIR /XD .venv-win .venv-mac .venv-mac-intel .venv-universal .python-arm64 .python-x86_64 .python-universal .wheels-x86_64 dist build __pycache__ .git /XF *.dmg *.zip *.spec *.exe *.log /NFL /NDL /NJH /NJS /NP >nul
if errorlevel 8 goto :nocopy
popd
pushd "%WORK%" || goto :nocd
:here
echo     Folder: %CD%
echo.
echo [1/7] Looking for Python 3.13 / 3.12 / 3.11...
set "PY="
py -3.13 -c "import sys" >nul 2>&1 && set "PY=py -3.13"
if not defined PY py -3.12 -c "import sys" >nul 2>&1 && set "PY=py -3.12"
if not defined PY py -3.11 -c "import sys" >nul 2>&1 && set "PY=py -3.11"
if not defined PY python -c "import sys; sys.exit(0 if (3,11) <= sys.version_info[:2] <= (3,13) else 1)" >nul 2>&1 && set "PY=python"
if not defined PY goto :nopython
echo     %PY%

echo [2/7] Virtual environment...
set "VPY=.venv-win\Scripts\python.exe"
"%VPY%" -c "import sys" >nul 2>&1 || (
  if exist .venv-win rmdir /s /q .venv-win
  %PY% -m venv .venv-win
)
"%VPY%" -c "import sys" >nul 2>&1 || goto :novenv
for /f "delims=" %%v in ('%VPY% -c "from atc import VERSION; print(VERSION)"') do set "VERSION=%%v"
set "APP=AnalogTapeCalibrator"
echo     %APP% %VERSION%

echo [3/7] Installing libraries - first time takes a few minutes...
"%VPY%" -m pip install -q --upgrade pip
"%VPY%" -m pip install -q --only-binary=numpy,PySide6-Essentials,shiboken6 -r requirements.txt pyinstaller
if errorlevel 1 goto :nolibs

echo [4/7] Self-test...
"%VPY%" tests\test_core.py > "%TEMP%\atc_selftest.log" 2>&1
if errorlevel 1 goto :testfail
echo     all tests passed
set "QT_QPA_PLATFORM=offscreen"
"%VPY%" tests\test_gui_smoke.py > "%TEMP%\atc_guitest.log" 2>&1
set "QT_QPA_PLATFORM="
if errorlevel 1 goto :guifail
echo     GUI start-up test passed

echo [5/7] Building "%APP%.exe" %VERSION% - 1 to 3 minutes...
if exist build rmdir /s /q build
if exist dist rmdir /s /q dist
"%VPY%" tools\version_file.py "%TEMP%\atc_version_info.txt"
"%VPY%" -m PyInstaller --noconfirm --clean --windowed --name "%APP%" ^
  --icon assets\icon.ico --version-file "%TEMP%\atc_version_info.txt" --add-data "assets;assets" --collect-binaries _sounddevice_data --collect-data _sounddevice_data ^
  --exclude-module tkinter --log-level WARN main.py
if errorlevel 1 goto :buildfail
if exist "%APP%.spec" del "%APP%.spec"
if exist build rmdir /s /q build

echo [6/7] Making the installer...
set "INSTALL=%LOCALAPPDATA%\Programs\%APP%"
set "SETUP=AnalogTapeCalibrator-%VERSION%-Windows-Setup.exe"
if defined CI goto :ci_setup
REM old Desktop shortcut from earlier builds (pointed into the build folder)
for %%f in ("%USERPROFILE%\Desktop\AnalogTapeCalibrator*.lnk") do del "%%f" >nul 2>&1
call tools\make_setup.bat "%CD%\dist\%APP%" %VERSION% "%SRC%"
if errorlevel 1 goto :nosetup
echo     Installing on this PC (Setup opens the app when it is done)...
"%TEMP%\AnalogTapeCalibrator-setup\%SETUP%" /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /CLOSEAPPLICATIONS
if not exist "%INSTALL%\%APP%.exe" goto :nosetup
if exist dist rmdir /s /q dist

echo [7/7] Done!
echo.
echo  =============================================================
echo   Installer:  %SRC%%SETUP%
echo               double-click = installed (no admin rights needed),
echo               Desktop + Start menu shortcuts, uninstall from
echo               Settings - Apps - AnalogTapeCalibrator.
echo   Installed on this PC:  %INSTALL%
echo   Engineered for Clarity.
echo  =============================================================
echo.
if not defined CI pause
exit /b 0

:ci_setup
REM GitHub Actions: the installer goes to release\ for the publish job (nothing is installed on the runner)
if not exist release mkdir release
call tools\make_setup.bat "%CD%\dist\%APP%" %VERSION% "%CD%\release\"
if errorlevel 1 exit /b 1
if not exist "release\%SETUP%" exit /b 1
REM the packaged app must start (windowed .exe: the result is written to a file)
set "ATC_SELFTEST_OUT=%TEMP%\atc_app_selftest.txt"
del /q "%ATC_SELFTEST_OUT%" >nul 2>&1
start "" /wait "dist\%APP%\%APP%.exe" --selftest
set "RC=%errorlevel%"
type "%ATC_SELFTEST_OUT%"
if not "%RC%"=="0" exit /b 1
echo [7/7] Done: release\%SETUP%
exit /b 0

:nosetup
echo     (No installer - making a zip instead and a Desktop shortcut to the build folder)
if exist "AnalogTapeCalibrator-%VERSION%-Windows.zip" del "AnalogTapeCalibrator-%VERSION%-Windows.zip"
powershell -NoProfile -Command "Compress-Archive -Path 'dist\%APP%' -DestinationPath 'AnalogTapeCalibrator-%VERSION%-Windows.zip'"
if defined LOCAL copy /y "AnalogTapeCalibrator-%VERSION%-Windows.zip" "%SRC%" >nul 2>&1 && echo     Copied the zip back to %SRC%
set "TARGET=%cd%\dist\%APP%\%APP%.exe"
powershell -NoProfile -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Desktop')+'\%APP%.lnk'); $s.TargetPath='%TARGET%'; $s.WorkingDirectory='%cd%\dist\%APP%'; $s.IconLocation='%TARGET%'; $s.Save()"
echo [7/7] Done (without installer - see build_setup.log).
echo     Engineered for Clarity.
start "" "%TARGET%"
if not defined CI pause
exit /b 0

:nocd
echo Cannot open the project folder: %SRC%
echo Copy the AnalogTapeCalibrator folder to the Desktop and run this file again.
if not defined CI pause
exit /b 1
:nocopy
echo Could not copy the project to %WORK%.
if not defined CI pause
exit /b 1

:nopython
echo Python 3.13 not found. Install it from https://www.python.org/downloads/windows/
echo Tick "Add python.exe to PATH" during setup, then run this file again.
if not defined CI pause
exit /b 1
:novenv
echo Could not create the virtual environment.
if not defined CI pause
exit /b 1
:nolibs
echo Library install failed - check the internet connection and the messages above.
if not defined CI pause
exit /b 1
:testfail
type "%TEMP%\atc_selftest.log"
echo Self-test failed - build stopped.
if not defined CI pause
exit /b 1
:guifail
type "%TEMP%\atc_guitest.log"
echo GUI start-up test failed - build stopped.
if not defined CI pause
exit /b 1
:buildfail
echo Build failed - see the messages above.
if not defined CI pause
exit /b 1
