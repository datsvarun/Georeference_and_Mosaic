@echo off
rem Render a project's jigsaw to one web-map COG.   render_cog.bat "D:\path\to\project" [--res 0.5] [--threads 6]
rem Short on RAM?  set COG_THREADS=6  before running.
setlocal
call "%~dp0_env.bat" || ( pause & exit /b 1 )
python "%~dp0georef_app\render_cog.py" %*
pause
