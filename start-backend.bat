@echo off
echo Starting TinniTalluGPT Backend...
cd /d "%~dp0backend"
if not exist ".env" (
    echo ERROR: .env file not found. Copy .env.example to .env and add your GROQ_API_KEY.
    pause
    exit /b 1
)
uvicorn app.main:app --reload --port 8000
