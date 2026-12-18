@echo off
cd /d "%~dp0"
powershell -NoProfile -Command "if (-not (Get-NetTCPConnection -State Listen -LocalPort 8765 -ErrorAction SilentlyContinue)) { Start-Process -WindowStyle Hidden -FilePath python -ArgumentList 'scripts\jobs_server.py' -WorkingDirectory '%~dp0.'; Start-Sleep -Seconds 2 }; Start-Process 'http://127.0.0.1:8765/'"
