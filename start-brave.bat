@echo off
rem Starts Brave with the remote debugging port the server connects to.
rem Close every Brave window first (including the tray icon) or the flag is ignored.
set "BRAVE=%ProgramFiles%\BraveSoftware\Brave-Browser\Application\brave.exe"
if not exist "%BRAVE%" set "BRAVE=%LocalAppData%\BraveSoftware\Brave-Browser\Application\brave.exe"
start "" "%BRAVE%" --remote-debugging-port=9222
