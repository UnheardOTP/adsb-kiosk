"""Extra features for adsb-kiosk: distance/bearing, watchlist, emergency squawks, overhead alerts,
coverage outline, airports, and webhook notifications. Standard library only."""
import csv
import fnmatch
import io
import json
import math
import os
import queue
import re
import threading
import time
import urllib.request

USER_AGENT = "adsb-kiosk/0.1 (+https://github.com/)"

# ------------------------------------------------------------------ geometry
def dist_bearing(lat1, lon1, lat2, lon2):
    """Great-circle distance (nautical miles) and initial bearing (degrees) from point 1 to point 2."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    nm = 2 * 3440.065 * math.asin(min(1.0, math.sqrt(a)))
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return nm, (math.degrees(math.atan2(y, x)) + 360) % 360


# ------------------------------------------------------------------ watchlist
# Each preset is a list of (field, pattern) rules. Fields: callsign, type, reg, hex, hexrange.
# Patterns are case-insensitive and may use * wildcards (e.g. RCH*). hexrange is "LOW-HIGH".
WATCH_PRESETS = [
    {"id": "af1", "color": "#ffd54a", "name": "Air Force One (VC-25)",
     "rules": [("type", "VC25"), ("callsign", "AF1"), ("hex", "ADFDF8"), ("hex", "ADFDF9")]},
    {"id": "sam", "color": "#ffb300", "name": "Executive / Special Air Mission (SAM, EXEC, AF2)",
     "rules": [("callsign", "SAM*"), ("callsign", "EXEC*"), ("callsign", "AF2")]},
    {"id": "us_military", "color": "#7cb342", "name": "All US military aircraft",
     "rules": [("hexrange", "AE0000-AFFFFF")]},
    {"id": "reach", "color": "#26a69a", "name": "Air Mobility Command cargo (REACH)",
     "rules": [("callsign", "RCH*")]},
    {"id": "c5", "color": "#4dd0e1", "name": "C-5 Galaxy", "rules": [("type", "C5M"), ("type", "C5")]},
    {"id": "c17", "color": "#29b6f6", "name": "C-17 Globemaster III", "rules": [("type", "C17")]},
    {"id": "tankers", "color": "#ab47bc", "name": "Air refueling tankers (KC-135, KC-46, KC-10)",
     "rules": [("type", "K35R"), ("type", "K35E"), ("type", "KC46"), ("type", "KC10")]},
    {"id": "bombers", "color": "#ff7043", "name": "Bombers (B-52, B-1, B-2)", "rules": [("type", "B52"), ("type", "B1"), ("type", "B2")]},
    {"id": "a380", "color": "#00e5ff", "name": "Airbus A380", "rules": [("type", "A388")]},
    {"id": "b747", "color": "#448aff", "name": "Boeing 747 (all)", "rules": [("type", "B74*")]},
    {"id": "an124", "color": "#ffee58", "name": "Antonov An-124 / An-225", "rules": [("type", "A124"), ("type", "A225")]},
    {"id": "beluga", "color": "#ec407a", "name": "Airbus Beluga", "rules": [("type", "A3ST"), ("type", "A337")]},
    {"id": "dreamlifter", "color": "#a1887f", "name": "Boeing Dreamlifter", "rules": [("type", "BLCF")]},
    {"id": "nasa", "color": "#ffffff", "name": "NASA", "rules": [("callsign", "NASA*")]},
    {"id": "helicopters", "color": "#b2ff59", "name": "All helicopters (by type code)",
     "rules": [("type", t) for t in ("R22", "R44", "R66", "EC*", "AS3*", "AS5*", "B06", "B407", "B429",
                                      "S76", "S92", "H60", "A109", "A139", "A169", "H125", "H135", "H145", "MD5*")]},
]
PRESETS_BY_ID = {p["id"]: p for p in WATCH_PRESETS}
EMERGENCY_SQUAWKS = {"7500": "Hijack (7500)", "7600": "Radio failure (7600)", "7700": "Emergency (7700)"}


def _rule_matches(field, pattern, p):
    pattern = str(pattern or "").strip().upper()
    if not pattern:
        return False
    if field == "hexrange":
        try:
            lo, hi = (int(x, 16) for x in pattern.split("-"))
            return lo <= int(p.get("hex") or "0", 16) <= hi
        except ValueError:
            return False
    value = {"callsign": p.get("callsign"), "type": p.get("type"), "reg": p.get("reg"),
             "hex": p.get("hex"), "flight": p.get("flight")}.get(field)
    value = str(value or "").strip().upper()
    return bool(value) and fnmatch.fnmatchcase(value, pattern)


_HEX_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")


def _color(*options):
    """First option that is a #rrggbb color (anything else never reaches the page's styles)."""
    for c in options:
        if isinstance(c, str) and _HEX_COLOR.match(c):
            return c.lower()
    return "#ff4fd8"


def watch_match(p, wcfg):
    """(name, color) of the first watchlist entry this plane matches, or ('', '')."""
    if not wcfg.get("enabled"):
        return "", ""
    default = wcfg.get("color")
    for c in wcfg.get("custom") or []:
        if _rule_matches(c.get("field", "callsign"), c.get("value"), p):
            return (c.get("label") or c.get("value") or "").strip(), _color(c.get("color"), default)
    colors = wcfg.get("colors") or {}
    for pid in wcfg.get("presets") or []:
        pre = PRESETS_BY_ID.get(pid)
        if pre and any(_rule_matches(f, pat, p) for f, pat in pre["rules"]):
            return pre["name"], _color(colors.get(pid), pre.get("color"), default)
    return "", ""


# ------------------------------------------------------------------ coverage
class Coverage:
    """Farthest position seen in each 5-degree bearing slice from the receiver, saved to disk."""
    BINS = 72

    def __init__(self, path):
        self.path = path
        self.bins = [None] * self.BINS  # [dist_nm, lat, lon]
        self.dirty = False
        self.last_save = 0
        try:
            with open(path) as fh:
                data = json.load(fh)
                if isinstance(data, list) and len(data) == self.BINS:
                    self.bins = data
        except (OSError, ValueError):
            pass

    def add(self, bearing, nm, lat, lon):
        i = int(bearing // 5) % self.BINS
        if self.bins[i] is None or nm > self.bins[i][0]:
            self.bins[i] = [round(nm, 1), round(lat, 4), round(lon, 4)]
            self.dirty = True

    def maybe_save(self):
        if self.dirty and time.time() - self.last_save > 60:
            self.save()

    def save(self):
        try:
            tmp = self.path + ".tmp"
            with open(tmp, "w") as fh:
                json.dump(self.bins, fh)
            os.replace(tmp, self.path)
            self.dirty, self.last_save = False, time.time()
        except OSError:
            pass

    def reset(self):
        self.bins = [None] * self.BINS
        self.dirty = True
        self.save()


# ------------------------------------------------------------------ airports
class Airports:
    """OurAirports (public domain) data, downloaded once and refreshed monthly."""
    BASE = "https://davidmegginson.github.io/ourairports-data/"
    MAX_AGE = 30 * 86400

    def __init__(self, data_dir):
        self.dir = os.path.join(data_dir, "ourairports")
        self.airports, self.runways = [], {}
        self.status = "loading"
        threading.Thread(target=self._load, daemon=True).start()

    def _file(self, name):
        path = os.path.join(self.dir, name)
        fresh = os.path.exists(path) and time.time() - os.path.getmtime(path) < self.MAX_AGE
        if not fresh:
            os.makedirs(self.dir, exist_ok=True)
            req = urllib.request.Request(self.BASE + name, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=120) as resp:
                body = resp.read()
            with open(path + ".tmp", "wb") as fh:
                fh.write(body)
            os.replace(path + ".tmp", path)
        return path

    def _load(self):
        try:
            keep = {"large_airport", "medium_airport", "small_airport", "heliport"}
            airports = []
            with open(self._file("airports.csv"), encoding="utf-8") as fh:
                for r in csv.DictReader(fh):
                    if r.get("type") not in keep:
                        continue
                    try:
                        lat, lon = float(r["latitude_deg"]), float(r["longitude_deg"])
                    except (TypeError, ValueError):
                        continue
                    airports.append({"ident": r.get("ident", ""), "iata": r.get("iata_code", ""),
                                     "name": r.get("name", ""), "type": r["type"], "lat": lat, "lon": lon})
            runways = {}
            with open(self._file("runways.csv"), encoding="utf-8") as fh:
                for r in csv.DictReader(fh):
                    if r.get("closed") == "1":
                        continue
                    try:
                        seg = [round(float(r["le_latitude_deg"]), 5), round(float(r["le_longitude_deg"]), 5),
                               round(float(r["he_latitude_deg"]), 5), round(float(r["he_longitude_deg"]), 5)]
                    except (TypeError, ValueError, KeyError):
                        continue
                    runways.setdefault(r.get("airport_ident", ""), []).append(seg)
            self.airports, self.runways, self.status = airports, runways, "ok"
        except Exception as exc:  # no internet on first start, etc.
            self.status = "error: %s" % exc

    def near(self, lat, lon, radius_nm, types):
        out = []
        dlat = radius_nm / 60.0
        for a in self.airports:
            if a["type"] not in types or abs(a["lat"] - lat) > dlat:
                continue
            nm, _ = dist_bearing(lat, lon, a["lat"], a["lon"])
            if nm <= radius_nm:
                out.append(dict(a, runways=self.runways.get(a["ident"], [])))
        return out


# ------------------------------------------------------------------ airline logos
class AirlineLogos:
    """Airline icons from Soaring Symbols (github.com/anhthang/soaring-symbols), fetched once per airline
    from the jsDelivr CDN and kept on disk. The marks belong to their airlines; they're shown only to
    identify who is flying."""
    CDN = "https://cdn.jsdelivr.net/npm/soaring-symbols@0.6/dist/"
    MAX_AGE = 30 * 86400
    MISS_AGE = 7 * 86400
    # Regional airlines that fly only under one brand: show that brand's logo.
    # (SkyWest, Republic and others fly for several brands, so they get none.)
    REGIONAL = {"EDV": "DAL", "ENY": "AAL", "PDT": "AAL", "JIA": "AAL", "ASH": "UAL", "GJS": "UAL", "QXE": "ASA"}
    CALLSIGN = re.compile(r"^([A-Z]{3})[0-9]")

    def __init__(self, data_dir):
        self.dir = os.path.join(data_dir, "airline-logos")
        self.slugs = {}
        self.lock = threading.Lock()
        threading.Thread(target=self._load_index, daemon=True).start()

    def _get(self, url, timeout=20):
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read()

    def _load_index(self):
        path = os.path.join(self.dir, "airlines.json")
        try:
            os.makedirs(self.dir, exist_ok=True)
            if not (os.path.exists(path) and time.time() - os.path.getmtime(path) < self.MAX_AGE):
                body = self._get(self.CDN + "airlines.json", timeout=60)
                json.loads(body)
                with open(path + ".tmp", "wb") as fh:
                    fh.write(body)
                os.replace(path + ".tmp", path)
        except Exception:
            pass                                   # offline: use the old index if there is one
        try:
            with open(path, encoding="utf-8") as fh:
                rows = json.load(fh)
            self.slugs = {r["icao"]: r["slug"] for r in rows
                          if r.get("icao") and r.get("slug") and ("icon" in (r.get("assets") or {}) or "logo" in (r.get("assets") or {}))}
        except Exception:
            self.slugs = {}

    def code_for(self, callsign):
        """ICAO code of the airline whose logo to show for this callsign, or None."""
        m = self.CALLSIGN.match((callsign or "").strip().upper())
        if not m:
            return None
        code = self.REGIONAL.get(m.group(1), m.group(1))
        return code if code in self.slugs else None

    @staticmethod
    def _safe_svg(body):
        head = body[:300].lstrip(b"\xef\xbb\xbf \t\r\n").lower()
        return (len(body) < 400_000 and (head.startswith(b"<svg") or head.startswith(b"<?xml"))
                and b"<script" not in body.lower() and b"javascript:" not in body.lower())

    def svg(self, code):
        """The logo's SVG bytes, fetching and caching it on first use; None if there isn't one."""
        slug = self.slugs.get(code)
        if not slug:
            return None
        path = os.path.join(self.dir, code + ".svg")
        miss = path + ".none"
        with self.lock:
            if os.path.exists(path):
                with open(path, "rb") as fh:
                    return fh.read()
            if os.path.exists(miss) and time.time() - os.path.getmtime(miss) < self.MISS_AGE:
                return None
            for name in ("icon", "logo"):
                try:
                    body = self._get(self.CDN + "airlines/%s/%s.svg" % (slug, name))
                except Exception:
                    continue
                if self._safe_svg(body):
                    with open(path + ".tmp", "wb") as fh:
                        fh.write(body)
                    os.replace(path + ".tmp", path)
                    return body
            with open(miss, "w") as fh:
                fh.write("")
            return None


# ------------------------------------------------------------------ webhook
class Notifier:
    """Posts alerts to a Discord (or compatible) webhook, at most once per plane per event every few hours."""
    COOLDOWN = 4 * 3600

    def __init__(self):
        self.sent = {}
        self.q = queue.Queue()
        threading.Thread(target=self._worker, daemon=True).start()

    def notify(self, url, key, text):
        if not url:
            return
        now = time.time()
        if now - self.sent.get(key, 0) < self.COOLDOWN:
            return
        self.sent[key] = now
        self.q.put((url, text))

    def _worker(self):
        while True:
            url, text = self.q.get()
            try:
                body = json.dumps({"content": text[:1900], "username": "adsb-kiosk"}).encode()
                req = urllib.request.Request(url, data=body, method="POST",
                                             headers={"Content-Type": "application/json", "User-Agent": USER_AGENT})
                urllib.request.urlopen(req, timeout=10).close()
            except Exception:
                pass
            time.sleep(1.0)


def describe(p):
    bits = [p.get("flight") or p.get("callsign") or p.get("hex"), p.get("type") or ""]
    if p.get("reg"):
        bits.append(p["reg"])
    if p.get("route"):
        bits.append(p["route"].replace("-", " to "))
    if p.get("alt") is not None:
        bits.append("%s ft" % format(int(p["alt"]), ","))
    if p.get("dist_nm") is not None:
        bits.append("%.1f nm away" % p["dist_nm"])
    return " · ".join(b for b in bits if b)


def enrich(aircraft, receiver, cfg, coverage, notifier):
    """Adds dist_nm/bearing, watch, emergency and overhead flags to each plane, records coverage, sends webhooks."""
    alerts, wl = cfg.get("alerts", {}), cfg.get("watchlist", {})
    home = None
    if alerts.get("home_lat") not in (None, "") and alerts.get("home_lon") not in (None, ""):
        home = (float(alerts["home_lat"]), float(alerts["home_lon"]))
    elif receiver:
        home = (receiver["lat"], receiver["lon"])
    events = set(alerts.get("webhook_events") or [])
    url = (alerts.get("webhook_url") or "").strip()
    for p in aircraft:
        p["dist_nm"] = p["bearing"] = None
        if home and p.get("lat") is not None:
            nm, brg = dist_bearing(home[0], home[1], p["lat"], p["lon"])
            p["dist_nm"], p["bearing"] = round(nm, 2), round(brg)
        if receiver and p.get("lat") is not None:
            rnm, rbrg = dist_bearing(receiver["lat"], receiver["lon"], p["lat"], p["lon"])
            coverage.add(rbrg, rnm, p["lat"], p["lon"])
        p["watch"], p["watch_color"] = watch_match(p, wl)
        sq = str(p.get("squawk") or "")
        p["emergency"] = EMERGENCY_SQUAWKS.get(sq, "") if alerts.get("emergency", True) else ""
        p["overhead"] = bool(alerts.get("overhead") and p["dist_nm"] is not None and not p.get("ground")
                             and p["dist_nm"] <= float(alerts.get("overhead_nm", 3))
                             and (p.get("alt") is None or p["alt"] <= float(alerts.get("overhead_ft", 10000))))
        if url:
            if p["emergency"] and "emergency" in events:
                notifier.notify(url, ("emg", p["hex"], sq), "🚨 **%s** — %s" % (p["emergency"], describe(p)))
            if p["watch"] and "watchlist" in events:
                notifier.notify(url, ("watch", p["hex"]), "⭐ **Watchlist: %s** — %s" % (p["watch"], describe(p)))
            if p["overhead"] and "overhead" in events:
                notifier.notify(url, ("over", p["hex"]), "✈️ **Overhead** — %s" % describe(p))
    coverage.maybe_save()
    return home
