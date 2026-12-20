@echo off
cd /d "%~dp0"
rem start Ollama (the language model) if it is not running
tasklist /fi "imagename eq ollama.exe" | find /i "ollama.exe" >nul || start "" "%LOCALAPPDATA%\Programs\Ollama\ollama app.exe"
echo http://127.0.0.1:8010  (stop: close this window)
start "" http://127.0.0.1:8010
python server.py
pause
