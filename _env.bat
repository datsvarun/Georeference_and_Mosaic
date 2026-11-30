@echo off
rem Finds an OSGeo4W / QGIS install (GDAL + Python) and loads its environment. Set O4W yourself to override.
if defined O4W goto found
for %%P in ("%LOCALAPPDATA%\Programs\OSGeo4W" "C:\OSGeo4W" "C:\OSGeo4W64") do if exist "%%~P\bin\o4w_env.bat" set "O4W=%%~P"
if defined O4W goto found
for /d %%P in ("C:\Program Files\QGIS*") do if exist "%%~P\bin\o4w_env.bat" set "O4W=%%~P"
if defined O4W goto found
echo OSGeo4W / QGIS not found. Install QGIS, or run:  set O4W=C:\path\to\OSGeo4W  and try again.
exit /b 1
:found
call "%O4W%\bin\o4w_env.bat"
