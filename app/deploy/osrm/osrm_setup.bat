@echo off
REM ============================================================
REM  OSRM road routing for RecoverIQ in-app navigation (FREE, self-hosted, OpenStreetMap roads)
REM  Needs Docker Desktop running.  Default region: ALL INDIA.
REM
REM    osrm_setup.bat                 -> download + build + start (whole of India)
REM    osrm_setup.bat south           -> India Southern Zone only (much less RAM)
REM    osrm_setup.bat update          -> re-download latest India roads and rebuild (run monthly)
REM ============================================================
setlocal
cd /d "%~dp0"
set "REGION=asia/india"
set "NAME=india-latest"
if /I "%1"=="south" ( set "REGION=asia/india/southern-zone" & set "NAME=southern-zone-latest" )
set "IMG=ghcr.io/project-osrm/osrm-backend"
if not exist data mkdir data

docker version >nul 2>nul || ( echo  Docker Desktop is not running. Start it and run this again. & goto :end )

if /I "%1"=="update" ( del /q "data\*.osrm*" 2>nul & del /q "data\%NAME%.osm.pbf" 2>nul )
if not exist "data\%NAME%.osm.pbf" (
  echo  Downloading %REGION% roads from Geofabrik ...
  curl -L -o "data\%NAME%.osm.pbf" "https://download.geofabrik.de/%REGION%-latest.osm.pbf" || goto :fail
)
if not exist "data\%NAME%.osrm.mldgr" (
  echo  Building the road graph - this takes a while the first time ...
  docker run --rm -t -v "%cd%\data:/data" %IMG% osrm-extract -p /opt/car.lua /data/%NAME%.osm.pbf || goto :fail
  docker run --rm -t -v "%cd%\data:/data" %IMG% osrm-partition /data/%NAME%.osrm || goto :fail
  docker run --rm -t -v "%cd%\data:/data" %IMG% osrm-customize /data/%NAME%.osrm || goto :fail
)
docker rm -f recoveriq-osrm >nul 2>nul
docker run -d --name recoveriq-osrm --restart unless-stopped -p 127.0.0.1:5000:5000 -v "%cd%\data:/data" %IMG% osrm-routed --algorithm mld --max-table-size 200 /data/%NAME%.osrm || goto :fail
echo.
echo  OSRM is running on http://localhost:5000
echo  In RecoverIQ: Services - Field visits ^& GPS tracking - Road-routing server URL = http://localhost:5000
echo  (that is already the default) - press Test to confirm.
goto :end
:fail
echo.
echo  Something failed - usually not enough RAM for the build step. See OSRM_SETUP.md.
:end
echo.
pause
