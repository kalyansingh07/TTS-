@echo off
chcp 65001 > nul
set PYTHONUTF8=1
python -m uvicorn main:app --port 8000
