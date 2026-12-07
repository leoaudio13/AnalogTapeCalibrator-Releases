@echo off
REM ======================================================================
REM  AnalogTapeCalibrator - make the installer AnalogTapeCalibrator-<ver>-Windows-Setup.exe with Inno Setup.
REM  make_setup.bat "<app folder>" <version> "<destination folder, ending with \>"
REM  Downloads and installs Inno Setup (free, version 7 or 6) for the current user the first time.
REM  Log: <destination>build_setup.log
REM  Clarity Productions - Engineered for Clarity.
REM ======================================================================
setlocal
set "APPSRC=%~1"
set "VER=%~2"
set "DEST=%~3"
set "HERE=%~dp0"
set "LOG=%DEST%build_setup.log"
set "OUT=%TEMP%\AnalogTapeCalibrator-setup"
set "SETUP=AnalogTapeCalibrator-%VER%-Windows-Setup.exe"
if not exist "%OUT%" mkdir "%OUT%"
del /q "%OUT%\%SETUP%" >nul 2>&1
echo AnalogTapeCalibrator %VER% - installer > "%LOG%"
echo App: %APPSRC% >> "%LOG%"

set "ISCC="
call :find
if not defined ISCC call :get
if not defined ISCC (
  echo     [ERROR] Inno Setup not found and could not be downloaded - check the internet connection.
  echo [ERROR] Inno Setup not found / not downloaded >> "%LOG%"
  exit /b 1
)
echo     Inno Setup: %ISCC%
echo Inno Setup: %ISCC% >> "%LOG%"
echo     Compressing the installer (1-3 minutes)...
"%ISCC%" /Q "/DMyAppVersion=%VER%" "/DSrcDir=%APPSRC%" "/O%OUT%" "%HERE%..\installer\AnalogTapeCalibrator.iss" >> "%LOG%" 2>&1
if not exist "%OUT%\%SETUP%" (
  echo     [ERROR] Inno Setup could not make the installer - details:
  type "%LOG%"
  exit /b 1
)
copy /y "%OUT%\%SETUP%" "%DEST%%SETUP%" >nul
echo OK: %DEST%%SETUP% >> "%LOG%"
echo     Installer: %DEST%%SETUP%
exit /b 0

:find
for %%V in (7 6) do for %%R in ("%LOCALAPPDATA%\Programs" "%ProgramFiles%" "%ProgramFiles(x86)%") do if not defined ISCC if exist "%%~R\Inno Setup %%V\ISCC.exe" set "ISCC=%%~R\Inno Setup %%V\ISCC.exe"
exit /b 0

:get
echo     Downloading Inno Setup (free installer builder - first time only)...
set "INN=%TEMP%\innosetup-installer.exe"
del /q "%INN%" >nul 2>&1
powershell -NoProfile -ExecutionPolicy Bypass -Command "$ProgressPreference='SilentlyContinue'; $f=Join-Path $env:TEMP 'innosetup-installer.exe'; foreach($u in @('https://jrsoftware.org/download.php/is.exe','https://github.com/jrsoftware/issrc/releases/download/is-7_1_1/innosetup-7.1.1-x64.exe','https://github.com/jrsoftware/issrc/releases/download/is-6_7_4/innosetup-6.7.4.exe')){ try { Invoke-WebRequest -UseBasicParsing -Uri $u -OutFile $f; if((Get-Item $f).Length -gt 1000000){ Write-Output ('downloaded ' + $u); break } } catch { Write-Output ('download failed: ' + $u + ' - ' + $_.Exception.Message) } }" >> "%LOG%" 2>&1
if not exist "%INN%" exit /b 0
echo     Installing Inno Setup...
start "" /wait "%INN%" /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /CURRENTUSER /SP-
call :find
exit /b 0
