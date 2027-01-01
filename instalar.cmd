@echo off
rem Instala (o actualiza) blazt desde esta carpeta. Las herramientas tienen que estar en %LOCALAPPDATA%\blazt\msys64
cd /d "%~dp0"
"%LOCALAPPDATA%\blazt\msys64\usr\bin\python3.exe" ./blazt instalar
pause
