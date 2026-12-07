# 🧭 OSRM — free road routing for in-app navigation (all India)

RecoverIQ's **in-app navigation** (Today's Plan → "Navigate to next") draws the real road route from the
FOS's live position to the customer's pin, shows distance / ETA, and speaks turn instructions. The route
comes from **OSRM**, a free open-source routing engine on your own server using free OpenStreetMap roads
for the **whole of India**. No per-use fees. Without it the app falls back to a straight line.

## RAM / disk (all India)

| | Approx. |
|---|---|
| Download (india-latest.osm.pbf) | ~1.5 GB |
| RAM to **build** (one time, ~30–90 min) | **~8–12 GB free** (give Docker Desktop at least 10–12 GB in Settings → Resources) |
| RAM to **run** (always on) | **~3–4 GB** |
| Disk | ~15–25 GB |

Rough guide — real use depends on the current map size. Short on RAM? Build on a bigger PC and copy
`deploy/osrm/data` over (running needs far less than building), or use `osrm_setup.bat south` for the
Southern Zone only (~3–4 GB to build, ~1–1.5 GB to run).

## Setup — Windows server

1. Install / start **Docker Desktop** (Settings → Resources → Memory ≥ 10 GB for the build).
2. Double-click `app\deploy\osrm\osrm_setup.bat` — downloads the India roads, builds the road graph and starts
   the routing server on `http://localhost:5000` (auto-restarts with Docker).
3. In RecoverIQ (Admin): **⚙️ Services → Field visits & GPS tracking** → *Road-routing server (OSRM) URL* =
   `http://localhost:5000` (already the default) → **Test**. Turn *In-app navigation* on/off there too.

## Setup — docker compose

```
cd app/deploy/osrm && ./osrm_setup.sh && docker rm -f recoveriq-osrm
cd ../.. && docker compose --profile osrm up -d
```
Then in Services set the URL to `http://osrm:5000` (the API reaches it by its service name) → Test.

## Keep roads fresh

Monthly: `osrm_setup.bat update` (or `./osrm_setup.sh update`) — re-downloads India and rebuilds.

## Check by hand

`http://localhost:5000/route/v1/driving/83.2185,17.6868;83.3013,17.7231?overview=false` → `"code":"Ok"`.
