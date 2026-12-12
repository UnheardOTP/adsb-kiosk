#!/usr/bin/env python3
"""adsb-kiosk POC server.

Serves the kiosk map page (/), the config page (/config) and a small JSON API:
  GET  /api/config     current settings
  POST /api/config     save settings (JSON body, merged over current)
  GET  /api/aircraft   aircraft from the configured source, normalized
  GET  /api/airports   nearby airports and runways (OurAirports data)
  GET  /logos/XXX.svg  airline icon by ICAO code (Soaring Symbols, cached)
  GET  /api/coverage   farthest position seen per bearing   POST /api/coverage/reset
  GET  /api/watchlist_presets

Python standard library only, so the container needs no pip installs.
"""
import copy
import json
import math
import os
import queue
import random
import threading
import time
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import features

HERE = os.path.dirname(os.path.abspath(__file__))
STATIC = os.path.join(HERE, "static")
DATA_DIR = os.environ.get("DATA_DIR", "/data")
CONFIG_PATH = os.path.join(DATA_DIR, "config.json")
PORT = int(os.environ.get("PORT", "8080"))
USER_AGENT = "adsb-kiosk/0.1 (+https://github.com/)"

DEFAULT_CONFIG = {
    "rev": 1,
    "source": {
        "type": "demo",  # demo | pfclient | readsb
        "url": "",       # pfclient: http://HOST:30053   readsb/tar1090: http://HOST/tar1090
    },
    "map": {
        "center_lat": 34.10,
        "center_lon": -84.52,
        "zoom": 8.0,
        "tiles": "osm",
        "custom_tile_url": "",
        "custom_tile_attribution": "",
        "dim": 0.3,          # 0 = full brightness, 0.8 = very dark
        "show_receiver": True,
    },
    "planes": {
        "labels": True,
        "trails": True,
        "trail_points": 40,
        "stale_seconds": 60,
        "poll_seconds": 2,
        "icon_size": 30,
        "icon_by_type": True,       # silhouette and size by aircraft type
        "color_mode": "altitude",   # altitude | speed | fixed
        "fixed_color": "#f5f5f5",
        "ground_color": "#9a9a9a",
        "alt_stops": [[0, "#ff6a00"], [4000, "#ffd000"], [10000, "#3cd65c"],
                      [20000, "#00c8ff"], [30000, "#4f7bff"], [40000, "#d14fff"]],
        "speed_stops": [[0, "#4f7bff"], [150, "#00c8ff"], [250, "#3cd65c"],     # knots
                        [350, "#ffd000"], [450, "#ff6a00"], [550, "#ff2d55"]],
        "legend": True,
        "trail_color_mode": "plane",  # plane (match the plane's color) | fixed
        "trail_color": "#4fc3f7",
        "trail_gaps": True,           # mark stretches with no positions
        "gap_seconds": 30,            # no position for longer than this = a gap
        "gap_color": "#ffffff",
        "gap_style": "dashed",        # dashed | solid
    },
    "new_planes": {
        "pulse": True,
        "pulse_seconds": 4,
    },
    "ticker": {
        "enabled": True,
        "speed": 120,         # pixels per second
        "font_size": 22,
        "max_items": 15,
        "new_badge": True,    # NEW tag on a plane's first pass
        "logos": True,        # airline logo next to each flight, when the airline is known
        "type_names": "friendly",  # friendly (737-800) | code (B738)
    },
    "routes": {
        "lookup": True,       # look up missing routes on adsbdb.com
    },
    "display": {
        "width": 1920,        # kiosk screen size, used for the config page preview
        "height": 1080,
    },
    "motion": {
        "smooth": True,       # glide planes between updates using speed and heading
        "fps": 15,
        "max_extrapolate_s": 15,
    },
    "weather": {
        "enabled": False,
        "source": "nexrad",   # nexrad (US, Iowa Environmental Mesonet) | rainviewer (worldwide, personal use)
        "opacity": 0.6,
    },
    "daynight": {
        "auto": False,        # switch map style at sunset / sunrise
        "night_tiles": "esri_dark",
        "night_dim": 0.15,
    },
    "airports": {
        "enabled": True,
        "large": True,
        "medium": True,
        "small": False,
        "heliports": False,
        "radius_nm": 150,
        "runways": True,
        "labels": True,
        "traffic": True,      # departures / arrivals counts from routes
    },
    "rings": {
        "enabled": False,
        "interval_nm": 25,
        "count": 4,
        "color": "#4fc3f7",
        "coverage": False,    # outline of the farthest positions received
        "coverage_color": "#ffd54a",
    },
    "alerts": {
        "emergency": True,    # 7500 / 7600 / 7700
        "overhead": True,
        "overhead_nm": 3,
        "overhead_ft": 10000,
        "home_lat": None,     # blank = receiver location
        "home_lon": None,
        "banner_seconds": 12,
        "webhook_url": "",    # Discord-compatible webhook
        "webhook_events": ["emergency", "watchlist"],
    },
    "watchlist": {
        "enabled": True,
        "presets": ["af1", "sam", "c5", "a380", "an124", "beluga", "dreamlifter"],
        "custom": [],         # [{"field": "callsign|type|reg|hex", "value": "DAL1*", "label": "...", "color": "#rrggbb"}]
        "colors": {},         # preset id -> color, where you've changed a preset's own color
        "color": "#ff4fd8",   # for custom entries without a color of their own
        "banner": True,       # banner across the top when a watchlist plane first appears
    },
}

_config_lock = threading.Lock()


def deep_merge(base, extra):
    out = copy.deepcopy(base)
    for k, v in (extra or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def load_config():
    try:
        with open(CONFIG_PATH) as fh:
            return deep_merge(DEFAULT_CONFIG, json.load(fh))
    except (OSError, ValueError):
        return copy.deepcopy(DEFAULT_CONFIG)


def save_config(incoming):
    with _config_lock:
        cfg = deep_merge(load_config(), incoming)
        # Settings that are whole maps: what was sent replaces what was saved (so removed entries go away).
        for section, key in (("watchlist", "colors"),):
            if isinstance((incoming or {}).get(section), dict) and isinstance(incoming[section].get(key), dict):
                cfg[section][key] = incoming[section][key]
        cfg["rev"] = int(cfg.get("rev", 0)) + 1
        os.makedirs(DATA_DIR, exist_ok=True)
        tmp = CONFIG_PATH + ".tmp"
        with open(tmp, "w") as fh:
            json.dump(cfg, fh, indent=2)
        os.replace(tmp, CONFIG_PATH)
        return cfg


def get_json(url, timeout=6):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.load(resp)


def num(v):
    try:
        f = float(v)
        return None if math.isnan(f) else f
    except (TypeError, ValueError):
        return None


# ----------------------------------------------------------------- routes
class RouteCache:
    """Looks up callsign -> 'ORIG-DEST' on adsbdb.com in the background, one request at a time."""

    TTL_OK = 6 * 3600
    TTL_MISS = 3600

    def __init__(self):
        self.cache = {}        # callsign -> (route or '', time)
        self.pending = set()
        self.q = queue.Queue()
        threading.Thread(target=self._worker, daemon=True).start()

    def get(self, callsign):
        hit = self.cache.get(callsign)
        if hit:
            route, ts = hit
            ttl = self.TTL_OK if route else self.TTL_MISS
            if time.time() - ts < ttl:
                return route
        if callsign not in self.pending:
            self.pending.add(callsign)
            self.q.put(callsign)
        return hit[0] if hit else None

    def _worker(self):
        while True:
            cs = self.q.get()
            route = ""
            try:
                j = get_json("https://api.adsbdb.com/v0/callsign/" + urllib.parse.quote(cs), timeout=8)
                resp = j.get("response")
                fr = resp.get("flightroute") if isinstance(resp, dict) else None
                if fr and fr.get("origin") and fr.get("destination"):
                    o, d = fr["origin"], fr["destination"]
                    route = "%s-%s" % (o.get("iata_code") or o.get("icao_code") or "?",
                                       d.get("iata_code") or d.get("icao_code") or "?")
            except Exception:
                pass  # unknown callsign (404) or network trouble: cache as a miss
            self.cache[cs] = (route, time.time())
            self.pending.discard(cs)
            time.sleep(1.0)  # be polite to a free community service


routes = RouteCache()


# ---------------------------------------------------------------- sources
def from_pfclient(base):
    j = get_json(base.rstrip("/") + "/ajax/aircraft?_=%d" % int(time.time() * 1000))
    out = []
    for key, a in (j.get("aircraft") or {}).items():
        lat, lon = num(a.get("lat")), num(a.get("lon"))
        out.append({
            "hex": (a.get("adshex") or key.split("_")[0]).upper(),
            "callsign": (a.get("callsign") or "").strip(),
            "flight": (a.get("flightno") or "").strip(),
            "type": (a.get("type") or "").strip(),
            "reg": (a.get("reg") or "").strip(),
            "lat": lat, "lon": lon,
            "alt": num(a.get("altitude")),
            "speed": num(a.get("speed")),
            "track": num(a.get("heading")),
            "vrate": num(a.get("vert_rate")),
            "ground": bool(a.get("is_on_ground")),
            "route": (a.get("route") or "").strip(),
            "squawk": a.get("squawk") or "",
            "category": (a.get("category") or "").strip().upper(),
        })
    rx = None
    if num(j.get("user", {}).get("user_lat")) is not None:
        rx = {"lat": num(j["user"]["user_lat"]), "lon": num(j["user"]["user_lon"])}
    return out, rx


_readsb_rx = {"t": 0, "rx": None}


def from_readsb(base):
    base = base.rstrip("/")
    j = get_json(base + "/data/aircraft.json")
    out = []
    for a in j.get("aircraft") or []:
        alt = a.get("alt_baro")
        ground = alt == "ground"
        out.append({
            "hex": (a.get("hex") or "").upper().lstrip("~"),
            "callsign": (a.get("flight") or "").strip(),
            "flight": "",
            "type": (a.get("t") or "").strip(),
            "reg": (a.get("r") or "").strip(),
            "lat": num(a.get("lat")), "lon": num(a.get("lon")),
            "alt": 0 if ground else num(alt if alt is not None else a.get("alt_geom")),
            "speed": num(a.get("gs")),
            "track": num(a.get("track") if a.get("track") is not None else a.get("true_heading")),
            "vrate": num(a.get("baro_rate")),
            "ground": ground,
            "route": "",
            "squawk": a.get("squawk") or "",
            "category": (a.get("category") or "").strip().upper(),
        })
    if time.time() - _readsb_rx["t"] > 600:  # receiver.json rarely changes
        _readsb_rx["t"] = time.time()
        try:
            r = get_json(base + "/data/receiver.json")
            if num(r.get("lat")) is not None:
                _readsb_rx["rx"] = {"lat": num(r["lat"]), "lon": num(r["lon"])}
        except Exception:
            pass
    return out, _readsb_rx["rx"]


class Demo:
    """Simulated traffic around the configured map center, for working without a feeder."""

    AIRLINES = [("DAL", "B739"), ("DAL", "A321"), ("SWA", "B737"), ("AAL", "A319"), ("UAL", "B738"),
                ("JBU", "A320"), ("FFT", "A20N"), ("EDV", "CRJ9"), ("ENY", "E75L"), ("DAL", "A359"),
                ("UAL", "B772"), ("FDX", "B763"), ("UPS", "B744"), ("EJA", "C68A"), ("LXJ", "GLF4"),
                ("N", "C172"), ("N", "SR22"), ("SIL", "SF34"), ("N", "PC12"), ("N", "R44")]
    AIRPORTS = ["ATL", "LGA", "ORD", "DFW", "MCO", "BOS", "DEN", "CLT", "MIA", "TPA", "IAD", "AUS", "BNA"]

    def __init__(self):
        self.planes = {}
        self.last = time.time()

    def _spawn(self, clat, clon):
        airline, typ = random.choice(self.AIRLINES)
        if random.random() < 0.06:
            airline, typ = random.choice([("RCH", "C17"), ("RCH", "C5M"), ("SAM", "C32"), ("GTI", "B744"), ("BOX", "A388")])
        hexid = "%06X" % random.randint(0xA00000, 0xADFFFF)
        bearing = random.uniform(0, 360)
        dist = random.uniform(1.0, 1.8)  # degrees from center
        lat = clat + dist * math.cos(math.radians(bearing))
        lon = clon + dist * math.sin(math.radians(bearing)) / max(math.cos(math.radians(clat)), 0.2)
        track = (bearing + 180 + random.uniform(-40, 40)) % 360  # roughly inbound
        o, d = random.sample(self.AIRPORTS, 2)
        self.planes[hexid] = {
            "hex": hexid, "callsign": "%s%d" % (airline, random.randint(100, 2999)), "flight": "",
            "type": typ, "reg": "", "lat": lat, "lon": lon,
            "alt": float(random.choice(range(8000, 41000, 500))), "speed": float(random.randint(280, 480)),
            "track": track, "vrate": 0.0, "ground": False, "route": "%s-%s" % (o, d), "category": "",
            "squawk": "7700" if random.random() < 0.03 else "%04d" % random.randint(1200, 6777),
        }

    def get(self, clat, clon):
        now = time.time()
        dt = min(now - self.last, 10)
        self.last = now
        while len(self.planes) < 25:
            self._spawn(clat, clon)
        if random.random() < 0.08:  # a new arrival now and then
            self._spawn(clat, clon)
        for hexid, p in list(self.planes.items()):
            if random.random() < 0.01 and not p.get("_silent_until"):   # now and then, lose a plane for a bit
                p["_silent_until"] = now + random.uniform(35, 50)
            nm = p["speed"] * dt / 3600.0
            p["lat"] += nm / 60.0 * math.cos(math.radians(p["track"]))
            p["lon"] += nm / 60.0 * math.sin(math.radians(p["track"])) / max(math.cos(math.radians(p["lat"])), 0.2)
            p["track"] = (p["track"] + random.uniform(-0.5, 0.5)) % 360
            if abs(p["lat"] - clat) > 2.5 or abs(p["lon"] - clon) > 3.5:
                del self.planes[hexid]
        out = []
        for p in self.planes.values():
            q = {k: v for k, v in p.items() if not k.startswith("_")}
            if p.get("_silent_until", 0) > now:
                q["lat"] = q["lon"] = None      # no position while "lost"
            elif p.get("_silent_until"):
                p["_silent_until"] = 0
            out.append(q)
        return out, {"lat": clat, "lon": clon}


demo = Demo()
coverage = features.Coverage(os.path.join(DATA_DIR, "coverage.json"))
airports = features.Airports(DATA_DIR)
logos = features.AirlineLogos(DATA_DIR)
notifier = features.Notifier()
_feed = {"t": 0, "key": None, "data": None}
_hist = {}  # hex -> {"pts": [[lat, lon, time], ...], "t": last seen}  (trail history, kept even with no page open)
_feed_lock = threading.Lock()


def get_aircraft(cfg):
    src = cfg["source"]
    key = (src.get("type"), src.get("url"))
    with _feed_lock:
        if _feed["key"] == key and time.time() - _feed["t"] < 1.0:
            return _feed["data"]
        error = None
        try:
            if src.get("type") == "pfclient":
                planes, rx = from_pfclient(src["url"])
            elif src.get("type") == "readsb":
                planes, rx = from_readsb(src["url"])
            else:
                planes, rx = demo.get(cfg["map"]["center_lat"], cfg["map"]["center_lon"])
        except Exception as exc:  # keep the page alive and show the problem
            planes, rx, error = [], None, "%s: %s" % (type(exc).__name__, exc)
        if cfg["routes"].get("lookup"):
            for p in planes:
                if not p["route"] and p["callsign"]:
                    p["route"] = routes.get(p["callsign"]) or ""
        for p in planes:
            p["airline"] = logos.code_for(p["callsign"])
        located = [p for p in planes if p["lat"] is not None and p["lon"] is not None]
        home = features.enrich(located, rx, cfg, coverage, notifier)
        data = {"now": time.time(), "receiver": rx, "error": error,
                "home": {"lat": home[0], "lon": home[1]} if home else None,
                "aircraft": [p for p in planes if p["lat"] is not None and p["lon"] is not None],
                "no_position": sum(1 for p in planes if p["lat"] is None)}
        _feed.update(t=time.time(), key=key, data=data)
        record_trails(data["aircraft"], cfg)
        return data


def record_trails(aircraft, cfg):
    now, keep = time.time(), max(int(cfg["planes"].get("trail_points", 40)), 2)
    for p in aircraft:
        h = _hist.setdefault(p["hex"], {"pts": [], "t": now})
        pt = [round(p["lat"], 5), round(p["lon"], 5), round(now, 1)]   # lat, lon, time first heard there
        if not h["pts"] or h["pts"][-1][:2] != pt[:2]:
            h["pts"].append(pt)
            del h["pts"][:-keep]
        h["t"] = now
    for hexid in [k for k, v in _hist.items() if now - v["t"] > cfg["planes"].get("stale_seconds", 60)]:
        del _hist[hexid]


def collector():
    """Poll the source in the background so trails build up even when no page is open."""
    while True:
        cfg = load_config()
        try:
            get_aircraft(cfg)
        except Exception:
            pass
        time.sleep(max(float(cfg["planes"].get("poll_seconds", 2)), 1.0))


# ------------------------------------------------------------------- http
CONTENT_TYPES = {".html": "text/html; charset=utf-8", ".js": "application/javascript",
                 ".css": "text/css", ".svg": "image/svg+xml", ".png": "image/png", ".json": "application/json"}


class Handler(BaseHTTPRequestHandler):
    server_version = "adsb-kiosk/0.1"

    def log_message(self, fmt, *args):  # quiet: the page polls every couple of seconds
        pass

    def _send(self, code, body, ctype="application/json", cache="no-cache", headers=None):
        if isinstance(body, (dict, list)):
            body = json.dumps(body)
        if isinstance(body, str):
            body = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache)
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _static(self, name):
        path = os.path.normpath(os.path.join(STATIC, name))
        if not path.startswith(STATIC + os.sep) or not os.path.isfile(path):
            return self._send(404, {"error": "not found"})
        with open(path, "rb") as fh:
            self._send(200, fh.read(), CONTENT_TYPES.get(os.path.splitext(path)[1], "application/octet-stream"))

    def do_GET(self):
        path = urllib.parse.urlparse(self.path).path
        if path in ("/", "/index.html"):
            return self._static("index.html")
        if path in ("/config", "/config/"):
            return self._static("config.html")
        if path.startswith("/logos/") and path.endswith(".svg"):
            code = path[len("/logos/"):-len(".svg")]
            body = logos.svg(code) if len(code) == 3 and code.isalpha() and code.isupper() else None
            if not body:
                return self._send(404, {"error": "no logo"}, cache="max-age=3600")
            # The file came from outside: never let it run anything, even if opened directly.
            return self._send(200, body, "image/svg+xml", cache="max-age=604800",
                              headers={"Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; sandbox",
                                       "X-Content-Type-Options": "nosniff"})
        if path == "/api/config":
            return self._send(200, load_config())
        if path == "/api/aircraft":
            data = get_aircraft(load_config())
            if "trails=1" in (urllib.parse.urlparse(self.path).query or ""):
                data = dict(data, trails={k: v["pts"] for k, v in list(_hist.items())})
            return self._send(200, data)
        if path == "/api/defaults":
            return self._send(200, DEFAULT_CONFIG)
        if path == "/api/watchlist_presets":
            return self._send(200, [{"id": p["id"], "name": p["name"], "color": p["color"]} for p in features.WATCH_PRESETS])
        if path == "/api/coverage":
            return self._send(200, {"bins": coverage.bins})
        if path == "/api/airports":
            cfg = load_config()
            a, m = cfg["airports"], cfg["map"]
            types = {t for t, on in (("large_airport", a.get("large")), ("medium_airport", a.get("medium")),
                                      ("small_airport", a.get("small")), ("heliport", a.get("heliports"))) if on}
            return self._send(200, {"status": airports.status,
                                    "airports": airports.near(m["center_lat"], m["center_lon"],
                                                              float(a.get("radius_nm", 150)), types)})
        if path.startswith("/static/"):
            return self._static(path[len("/static/"):])
        return self._send(404, {"error": "not found"})

    def do_POST(self):
        path = urllib.parse.urlparse(self.path).path
        if path == "/api/coverage/reset":
            coverage.reset()
            return self._send(200, {"ok": True})
        if path != "/api/config":
            return self._send(404, {"error": "not found"})
        try:
            length = min(int(self.headers.get("Content-Length", "0")), 65536)
            incoming = json.loads(self.rfile.read(length) or b"{}")
            if not isinstance(incoming, dict):
                raise ValueError("expected a JSON object")
            incoming.pop("rev", None)
            return self._send(200, save_config(incoming))
        except (ValueError, OSError) as exc:
            return self._send(400, {"error": str(exc)})


def main():
    os.makedirs(DATA_DIR, exist_ok=True)
    if not os.path.exists(CONFIG_PATH):
        save_config({})
    threading.Thread(target=collector, daemon=True).start()
    print("adsb-kiosk listening on :%d  (map: /   config: /config)" % PORT, flush=True)
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()


if __name__ == "__main__":
    main()
