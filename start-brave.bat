@echo off
rem Optional: the server starts the connector browser by itself (auto_launch).
rem This opens the same separate Brave by hand: dedicated profile + debugging port.
rem Your everyday Brave keeps running; Chromium 136+ ignores the port on the default profile.
set "BRAVE=%ProgramFiles%\BraveSoftware\Brave-Browser\Application\brave.exe"
if not exist "%BRAVE%" set "BRAVE=%LocalAppData%\BraveSoftware\Brave-Browser\Application\brave.exe"
start "" "%BRAVE%" --remote-debugging-port=9222 --remote-debugging-address=127.0.0.1 --user-data-dir="%LocalAppData%\BraveConnector\profile" --no-first-run --no-default-browser-check
