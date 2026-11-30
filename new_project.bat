@echo off
rem Create / extend a project.  Example:
rem   new_project.bat "D:\Projects\My plans" --sources "D:\Scans\Plans" --recursive --epsg 32643 --name "My plans" --boundaries wards.geojson --label-field name
setlocal
call "%~dp0_env.bat" || ( pause & exit /b 1 )
python "%~dp0georef_app\new_project.py" %*
pause
