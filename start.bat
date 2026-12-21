@echo off
REM LLMTest 控制台启动脚本（双击即可）
cd /d "%~dp0"
python run.py --port 8790
pause
