@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo.
echo  === Rob Run Traductor: poner el token del bot ===
echo.
echo  Pega aqui el token del bot (clic derecho para pegar) y pulsa Enter.
echo  No se lo ensenes a nadie: quien lo tenga controla el bot.
echo.
set /p TOKEN=Token:
if "%TOKEN%"=="" (
  echo No has pegado nada. Vuelve a intentarlo.
  pause
  exit /b 1
)
> .env echo DISCORD_TOKEN=%TOKEN%
echo.
echo  Token guardado en .env. Ya puedes abrir iniciar.bat
echo.
pause
