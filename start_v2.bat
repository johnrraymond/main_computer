@echo off
setlocal EnableExtensions

rem Experimental v2 launcher. It force-stops current app processes before launching.
rem It is intentionally location-aware:
rem   * source/dev checkout: uses python from PATH and source defaults
rem   * installed tree: uses runtime\start_stop\main-computer-launcher.json
rem     when the Python installer prepared one

cd /d "%~dp0"
set "MC_ROOT=%CD%"
set "MC_START_STOP=%MC_ROOT%\scripts\main-computer-start-stop.ps1"

rem The applications/Coolify core stack must have exactly one Docker Compose
rem project name. Do not let an old shell-level Coolify publish project leak
rem into start_v2 and create a second stack.
set "MAIN_COMPUTER_APPLICATIONS_COMPOSE_PROJECT=main-computer-applications"
set "MAIN_COMPUTER_COOLIFY_PROJECT="
set "COOLIFY_COMPOSE_PROJECT="
set "COMPOSE_PROJECT_NAME="

set "MC_CLI_ONLY=0"
set "MC_TERMINAL_ARGS="
set "MC_OPEN_BROWSER=0"
set "MC_NO_DEV_HUB=0"
set "MC_NO_SLH_HUB=0"
set "MC_NANOJEV_MANAGED=1"
set "MC_NANOJEV_IDLE_SECONDS=300"
set "MC_UNKNOWN_ARG="

:mc_parse_args
if "%~1"=="" goto mc_args_done
if /I "%~1"=="-restart-terminal-server" goto mc_restart_terminal_flag
if /I "%~1"=="--restart-terminal-server" goto mc_restart_terminal_flag
if /I "%~1"=="-cli" goto mc_enable_cli_only
if /I "%~1"=="--cli" goto mc_enable_cli_only
if /I "%~1"=="-OpenBrowser" goto mc_enable_open_browser
if /I "%~1"=="--open-browser" goto mc_enable_open_browser
if /I "%~1"=="/OpenBrowser" goto mc_enable_open_browser
if /I "%~1"=="--no-dev-hub" goto mc_disable_dev_hub
if /I "%~1"=="-NoDevHub" goto mc_disable_dev_hub
if /I "%~1"=="/NoDevHub" goto mc_disable_dev_hub
if /I "%~1"=="--no-slh-hub" goto mc_disable_slh_hub
if /I "%~1"=="-NoSLHHub" goto mc_disable_slh_hub
if /I "%~1"=="/NoSLHHub" goto mc_disable_slh_hub
if /I "%~1"=="--nanojev-managed" goto mc_enable_nanojev_managed
if /I "%~1"=="-NanoJevManaged" goto mc_enable_nanojev_managed
if /I "%~1"=="/NanoJevManaged" goto mc_enable_nanojev_managed
if /I "%~1"=="--nanojev-direct" goto mc_disable_nanojev_managed
if /I "%~1"=="-NanoJevDirect" goto mc_disable_nanojev_managed
if /I "%~1"=="/NanoJevDirect" goto mc_disable_nanojev_managed
if /I "%~1"=="--nanojev-idle-seconds" goto mc_set_nanojev_idle
set "MC_UNKNOWN_ARG=%~1"
goto mc_args_done

:mc_restart_terminal_flag
set "MC_TERMINAL_ARGS=-RestartTerminalServer"
shift
goto mc_parse_args

:mc_enable_cli_only
set "MC_CLI_ONLY=1"
shift
goto mc_parse_args

:mc_enable_open_browser
set "MC_OPEN_BROWSER=1"
shift
goto mc_parse_args

:mc_disable_dev_hub
set "MC_NO_DEV_HUB=1"
shift
goto mc_parse_args

:mc_disable_slh_hub
set "MC_NO_SLH_HUB=1"
shift
goto mc_parse_args

:mc_enable_nanojev_managed
set "MC_NANOJEV_MANAGED=1"
shift
goto mc_parse_args

:mc_disable_nanojev_managed
set "MC_NANOJEV_MANAGED=0"
shift
goto mc_parse_args

:mc_set_nanojev_idle
shift
if "%~1"=="" (
  echo Missing value for --nanojev-idle-seconds
  exit /b 2
)
set "MC_NANOJEV_IDLE_SECONDS=%~1"
shift
goto mc_parse_args

:mc_args_done
if defined MC_UNKNOWN_ARG (
  echo Unknown argument: %MC_UNKNOWN_ARG%
  echo Usage: start_v2.bat [-OpenBrowser] [--no-dev-hub] [--no-slh-hub] [--nanojev-managed^|--nanojev-direct] [--nanojev-idle-seconds SECONDS] [-cli] [-restart-terminal-server]
  exit /b 2
)

if not exist "%MC_START_STOP%" (
  echo Missing startup helper:
  echo   %MC_START_STOP%
  exit /b 1
)

rem CLI-only mode bypasses every full-start, status and browser step.
if "%MC_CLI_ONLY%"=="1" goto mc_restart_cli

set "MC_NANOJEV_ARGS="
if "%MC_NANOJEV_MANAGED%"=="1" set "MC_NANOJEV_ARGS=-NanoJevManaged -NanoJevIdleSeconds %MC_NANOJEV_IDLE_SECONDS%"

rem Each opt-out flag controls only its own service. Compose the PowerShell
rem switches independently so the four startup combinations are supported.
set "MC_HUB_START_ARGS="
if "%MC_NO_DEV_HUB%"=="1" set "MC_HUB_START_ARGS=%MC_HUB_START_ARGS% -NoDevHub"
if "%MC_NO_SLH_HUB%"=="1" set "MC_HUB_START_ARGS=%MC_HUB_START_ARGS% -NoSLHHub"

echo Force-stopping current Main Computer app processes before launch; Docker stacks are left alone...
powershell -NoProfile -ExecutionPolicy Bypass -File "%MC_START_STOP%" -Action start -Root "%MC_ROOT%" -StartedBy "start_v2.bat" %MC_TERMINAL_ARGS% %MC_HUB_START_ARGS% %MC_NANOJEV_ARGS%
if errorlevel 1 (
  echo Failed to launch Main Computer app control/supervisor.
  exit /b %ERRORLEVEL%
)

set "MC_STARTUP_RC=0"
echo Waiting briefly for startup status...
powershell -NoProfile -ExecutionPolicy Bypass -File "%MC_START_STOP%" -Action status -Root "%MC_ROOT%" -StartedBy "start_v2.bat" %MC_NANOJEV_ARGS%
if errorlevel 1 (
  echo Startup was requested, but status did not report cleanly.
  set "MC_STARTUP_RC=%ERRORLEVEL%"
  goto mc_skip_open_browser
)

rem Ordinary restarts stay headless unless explicitly requested. A fresh
rem hardened authority leaves only non-secret eligibility metadata here.
set "MC_FIRST_INSTALL_ONLY="
if not "%MC_OPEN_BROWSER%"=="1" if not exist "%LOCALAPPDATA%\MainComputer\AuthBootstrap\first-install.json" goto mc_skip_open_browser
if not "%MC_OPEN_BROWSER%"=="1" set "MC_FIRST_INSTALL_ONLY=-FirstInstallOnly"

set "MC_OPEN_BROWSER_HELPER=%MC_ROOT%\scripts\open-main-computer-browser.ps1"
if not exist "%MC_OPEN_BROWSER_HELPER%" (
  echo Missing browser helper:
  echo   %MC_OPEN_BROWSER_HELPER%
  set "MC_STARTUP_RC=1"
  goto mc_skip_open_browser
)

echo.
echo Waiting for Main Computer to answer before opening the browser...
powershell -NoProfile -ExecutionPolicy Bypass -File "%MC_OPEN_BROWSER_HELPER%" -Root "%MC_ROOT%" -TimeoutSeconds 120 %MC_FIRST_INSTALL_ONLY%
if errorlevel 1 (
  echo Main Computer started, but browser open/wait failed.
  set "MC_STARTUP_RC=%ERRORLEVEL%"
  goto mc_skip_open_browser
)

:mc_skip_open_browser

rem Final app liveness check, even when the status or browser wait failed.
powershell -NoProfile -ExecutionPolicy Bypass -File "%MC_START_STOP%" -Action diagnose-app -Root "%MC_ROOT%" -StartedBy "start_v2.bat"
if errorlevel 1 exit /b %ERRORLEVEL%
if not "%MC_STARTUP_RC%"=="0" exit /b %MC_STARTUP_RC%

echo.
echo Refresh status by running .\start_v2.bat again.
echo Stop everything started by this script with:
echo   .\stop_v2.bat
echo Detailed supervisor JSON is available through the resolved Python:
echo   powershell -NoProfile -ExecutionPolicy Bypass -File "%MC_START_STOP%" -Action status -Root "%MC_ROOT%"
echo.

exit /b 0

:mc_restart_cli
powershell -NoProfile -ExecutionPolicy Bypass -File "%MC_START_STOP%" -Action restart-cli -Root "%MC_ROOT%" -StartedBy "start_v2.bat" %MC_TERMINAL_ARGS%
exit /b %ERRORLEVEL%
