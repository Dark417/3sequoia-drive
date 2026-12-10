@echo off
rem Copies the prepared Claude Code config from setup\claude into .claude (settings, hooks, agents).
rem Read the files in setup\claude first: hooks run on your machine every time Claude Code stops or runs a shell command.
setlocal
cd /d "%~dp0.."
if not exist ".claude" mkdir ".claude"
xcopy /E /I /Y "setup\claude\*" ".claude\" >nul
echo Installed into %CD%\.claude :
dir /B /S ".claude\settings.json" ".claude\hooks" ".claude\agents"
echo.
echo Next: open Claude Code in this folder and run /status to confirm "Project settings" is listed.
pause
