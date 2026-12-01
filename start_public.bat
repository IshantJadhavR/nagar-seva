@echo off
rem Starts Nagar Seva and a free public https link (Cloudflare Quick Tunnel). Double-click this file.
rem Before the first run: install cloudflared once ->  winget install --id Cloudflare.cloudflared
cd /d "%~dp0"

if not exist frontend\dist\index.html (
  echo Building the website, this takes a minute...
  pushd frontend
  call npm install
  call npm run build
  popd
)

rem If you use PostgreSQL from docker compose, start it first
rem docker compose up -d

echo Starting the server in a new window...
start "Nagar Seva server" cmd /k ".venv\Scripts\activate && uvicorn backend.app.main:app --host 0.0.0.0 --port 8000"
timeout /t 8 /nobreak >nul

echo.
echo ================================================================
echo  Look below for a link like  https://something.trycloudflare.com
echo  Open that link on your phone. Keep BOTH windows open.
echo ================================================================
echo.
cloudflared tunnel --url http://localhost:8000
pause
