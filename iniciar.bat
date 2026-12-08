@echo off
chcp 65001 >nul
cd /d "%~dp0"
title Rob Run Traductor
echo Rob Run Traductor en marcha. Cierra esta ventana para pararlo.
:bucle
".venv\Scripts\python.exe" bot.py
echo El bot se ha parado. Reintentando en 30 segundos...
timeout /t 30 /nobreak >nul
goto bucle
