#!/usr/bin/env bash
# OSRM road routing for RecoverIQ in-app navigation (free, self-hosted, OpenStreetMap roads).
#   ./osrm_setup.sh            → whole of India (default)
#   ./osrm_setup.sh south      → India Southern Zone only (AP, Telangana, Karnataka, TN, Kerala, Puducherry)
#   ./osrm_setup.sh update     → re-download the latest roads and rebuild (run monthly, e.g. from cron)
set -euo pipefail
cd "$(dirname "$0")"
REGION="asia/india"; NAME="india-latest"
if [ "${1:-}" = "south" ]; then REGION="asia/india/southern-zone"; NAME="southern-zone-latest"; fi
IMG="ghcr.io/project-osrm/osrm-backend"
mkdir -p data
[ "${1:-}" = "update" ] && rm -f data/*.osrm* data/*.osm.pbf
[ -f "data/$NAME.osm.pbf" ] || curl -L -o "data/$NAME.osm.pbf" "https://download.geofabrik.de/$REGION-latest.osm.pbf"
if [ ! -f "data/$NAME.osrm.mldgr" ]; then
  docker run --rm -t -v "$PWD/data:/data" $IMG osrm-extract -p /opt/car.lua "/data/$NAME.osm.pbf"
  docker run --rm -t -v "$PWD/data:/data" $IMG osrm-partition "/data/$NAME.osrm"
  docker run --rm -t -v "$PWD/data:/data" $IMG osrm-customize "/data/$NAME.osrm"
fi
docker rm -f recoveriq-osrm >/dev/null 2>&1 || true
docker run -d --name recoveriq-osrm --restart unless-stopped -p 127.0.0.1:5000:5000 -v "$PWD/data:/data" \
  $IMG osrm-routed --algorithm mld --max-table-size 200 "/data/$NAME.osrm"
echo "OSRM running on http://localhost:5000 — in RecoverIQ: Services → Field visits & GPS tracking → Road-routing server URL (default http://localhost:5000; use http://osrm:5000 when the API itself runs in docker compose). Press Test."
