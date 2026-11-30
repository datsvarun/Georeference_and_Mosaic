@echo off
rem Georeference & Mosaic web app.   start_app.bat "D:\path\to\project"   (or drag the project folder onto this file)
setlocal
if "%~1"=="" ( echo Usage: start_app.bat "D:\path\to\project" & pause & exit /b 1 )
call "%~dp0_env.bat" || ( pause & exit /b 1 )
for /f %%p in ('python -c "import json,sys;print(json.load(open(sys.argv[1]+'/project.json')).get('port',8770))" "%~1"') do set PORT=%%p
start "" http://localhost:%PORT%
python "%~dp0georef_app\server.py" "%~1"
pause
