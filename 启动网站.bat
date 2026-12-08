@echo off
setlocal
cd /d "%~dp0"
set "NODE_EXE="
for /f "delims=" %%N in ('where node.exe 2^>nul') do if not defined NODE_EXE set "NODE_EXE=%%N"
if not defined NODE_EXE if exist "F:\nodejs\node.exe" set "NODE_EXE=F:\nodejs\node.exe"
if not defined NODE_EXE if exist "%ProgramFiles%\nodejs\node.exe" set "NODE_EXE=%ProgramFiles%\nodejs\node.exe"
if not defined NODE_EXE (
  echo Node.js 22.12 or newer is required. Install it from https://nodejs.org/
  pause
  exit /b 1
)
if exist "node_modules\vite\bin\vite.js" goto run
echo Installing project dependencies for the first start...
for %%N in ("%NODE_EXE%") do set "NPM_CMD=%%~dpNnpm.cmd"
call "%NPM_CMD%" install --no-audit --no-fund --package-lock=false
if errorlevel 1 (
  echo Installation failed. Check the network connection and try again.
  pause
  exit /b 1
)
:run
"%NODE_EXE%" "scripts\start.mjs" %*
set "START_EXIT=%ERRORLEVEL%"
if not "%START_EXIT%"=="0" pause
exit /b %START_EXIT%
