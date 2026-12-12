# adsb-kiosk

A lightweight, full-screen live flight map for a wall display, fed by your own ADS-B receiver.

- Clean full-screen map (Leaflet + raster tiles), no WebGL, so it is light enough for a Raspberry Pi 3
- Planes drawn by type (airliner, wide-body, four-engine, regional, business jet, turboprop, light aircraft, helicopter),
  colored by altitude or speed (editable scales and legend), with labels, trails and marked reception gaps
- Smooth motion: planes glide between updates using speed and heading
- New planes pulse on the map when first heard
- Scrolling ticker of recent flights: type, flight number and route (`B738  DL1109  ATL → LGA`),
  with a **NEW** tag on a plane's first pass
- **Alerts**: emergency squawks (7700 / 7600 / 7500) turn red and jump the ticker; an "overhead" banner when a plane passes
  close to home; optional Discord-compatible webhook
- **Watchlist**: presets (Air Force One, SAM, REACH, C-5, C-17, tankers, A380, 747, An-124, Beluga, Dreamlifter, NASA, all US
  military, helicopters…) plus your own callsign / type / registration / hex entries, with wildcards
- **Weather radar** overlay: NEXRAD (US, Iowa Environmental Mesonet) or RainViewer (worldwide, personal use)
- **Airports** and runways from OurAirports, with departures / arrivals counts from tracked routes
- **Day and night** map styles switched automatically at sunset
- **Range rings** and a **coverage outline** of the farthest positions your receiver has heard
- Settings page with a pan-and-zoom view picker, shown at the kiosk's real resolution
- Works with **Plane Finder (pfclient)**, **readsb / tar1090**, or a built-in **demo** mode with simulated traffic

> Status: early but working. Runs on a Raspberry Pi 3B+ (Raspberry Pi OS Lite, 64-bit) or in Docker.

## Install on a Raspberry Pi

Tested on a Pi 3B+ with Raspberry Pi OS Lite (64-bit). Use a Pi with a monitor attached; it can be the same
Pi as your feeder, but a separate one keeps the feeder fast.

```bash
git clone https://github.com/UnheardOTP/adsb-kiosk.git   # or copy the folder over with scp
cd adsb-kiosk
sudo ./install.sh
```

The installer:

- copies the app to `/opt/adsb-kiosk` and keeps settings in `/var/lib/adsb-kiosk`
- runs the server as its own locked-down system user (`adsb-kiosk-server.service`, port 8080)
- shows the map full-screen on the attached monitor with [cog](https://github.com/Igalia/cog) (WPE WebKit)
  drawing straight to the screen (`adsb-kiosk.service`): no desktop, no X, no Chromium, and it comes back
  by itself after a power cut. The map uses no WebGL, so it runs on a Pi 3's graphics chip
- brings over `data/config.json` from the folder if there is one, so settings tuned in Docker carry across

Then open `http://<pi-address>:8080/config` from any computer to set the source and frame the map.
To update, pull or copy the new code and run `sudo ./install.sh` again; your settings are kept.

| Option | |
|---|---|
| `--server-only` | no display, just the server (view the map from other screens) |
| `--port N` | serve on another port |
| `--import-config` | replace the saved settings with `./data/config.json` |

## Quick start (Docker)

```bash
git clone https://github.com/UnheardOTP/adsb-kiosk.git
cd adsb-kiosk
docker compose up -d --build
```

- Map: <http://localhost:8090>
- Settings: <http://localhost:8090/config>

It starts in **demo** mode. To use your own receiver, open Settings → *Data source*:

| Source | URL example |
| --- | --- |
| Plane Finder client | `http://<feeder-address>:30053` |
| readsb / tar1090 | `http://<feeder-address>/tar1090` |

Save, and any open map page reloads itself within a few seconds.

Settings live in `./data/config.json` (mounted into the container), so they survive rebuilds.

## Framing the map

On the Settings page the preview is drawn at your kiosk's real screen size (set under *Display*) and
scaled down, so the view you frame is the view the kiosk shows. Drag and scroll to frame it, or type an
exact center and zoom (fractional zoom such as `8.4` is fine). *Center on receiver* jumps to the location
your source reports.

## How it works

```
receiver (pfclient / readsb) ──► server.py ──► /api/aircraft (normalized JSON)
                                  │            /api/config   (GET / POST)
                                  └─ adsbdb.com route lookups (optional, cached, 1 req/s)
browser ◄── /         kiosk map + ticker (polls /api/aircraft)
        ◄── /config   settings page
```

- `app/server.py`: HTTP server, data sources, trail history. Python standard library only, no `pip install` needed.
- `app/features.py`: distance / bearing, watchlist, emergency and overhead detection, coverage, airports, webhooks.
- `app/static/index.html` + `extras.js`: the kiosk page.
- `app/static/config.html`: the settings page.
- `app/static/common.js`: map styles, colors and aircraft shapes shared by both pages.

## Third-party services

- **Map styles**: every built-in style works without an API key: OpenStreetMap (standard, German, Humanitarian),
  OpenTopoMap, Esri (dark gray, light gray, streets, topographic, National Geographic, satellite, satellite with labels,
  shaded relief) and USGS (topo, imagery, US only). Attribution is shown on the map. The OpenStreetMap community servers
  are volunteer-run, so keep to light use such as a kiosk or two. For anything heavier, use *Custom tile URL* with your
  own or a paid tile server.
- **Weather radar**: NEXRAD tiles from the [Iowa Environmental Mesonet](https://mesonet.agron.iastate.edu/) (free, no key);
  [RainViewer](https://www.rainviewer.com/api.html) is free with no key for personal and educational use.
- **Airports**: [OurAirports](https://ourairports.com/data/) public-domain data, downloaded on first start and refreshed monthly.
- **Routes**: [adsbdb.com](https://www.adsbdb.com) is a free community API. Lookups are cached and rate-limited,
  and you can turn them off in Settings. Route data is matched by callsign and is sometimes wrong or missing.
- **Airline logos**: icons from [Soaring Symbols](https://github.com/anhthang/soaring-symbols) (about 190 airlines),
  fetched once per airline from the jsDelivr CDN and cached on disk. The airline is taken from the callsign, and a few
  regional carriers that fly under one brand (Endeavor for Delta, Envoy for American) show that brand. The logos are
  their airlines' trademarks and are shown only to identify who is flying; turn them off under Ticker in Settings.

## Roadmap

- [x] Raspberry Pi install script
- [ ] Optional settings password
- [ ] Local tile caching
- [ ] dump1090-fa source

## License

MIT. See [LICENSE](LICENSE).
