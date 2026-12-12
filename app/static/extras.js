/* Kiosk extras: smooth motion, weather radar, airports, day/night styles, range rings, coverage outline,
   alert banners. Uses the globals from index.html: cfg, map, planes, baseLayer. */

var extras = { home: null, rings: null, coverage: null, airports: [], airportLayer: null, banner: [], shown: {} };

function extrasStart() {
  if (cfg.motion && cfg.motion.smooth) startSmoothMotion();
  if (cfg.weather && cfg.weather.enabled) startWeather();
  if (cfg.airports && cfg.airports.enabled) loadAirports();
  if (cfg.daynight && cfg.daynight.auto) { applyDayNight(); setInterval(applyDayNight, 5 * 60 * 1000); }
  if (cfg.rings && cfg.rings.coverage) { loadCoverage(); setInterval(loadCoverage, 60 * 1000); }
}

/* called once per poll, after all planes are updated */
function extrasAfterPoll(data) {
  var home = data.home || data.receiver;
  if (home && cfg.rings && cfg.rings.enabled && !extras.rings) drawRings(home);
  if (cfg.airports && cfg.airports.enabled && cfg.airports.traffic) updateAirportTraffic();
  checkAlerts();
}

/* ------------------------------------------------------------ smooth motion */
function noteBase(e, p, now) {
  /* reset the glide only when a genuinely new position arrives, so stale repeats don't snap planes back */
  if (!e.base || e.base.lat !== p.lat || e.base.lon !== p.lon) {
    e.base = { lat: p.lat, lon: p.lon, t: now };
  }
  e.base.speed = p.speed; e.base.track = p.track; e.base.ground = p.ground;
}

function startSmoothMotion() {
  var fps = Math.min(Math.max(+cfg.motion.fps || 15, 2), 60), maxS = +cfg.motion.max_extrapolate_s || 15;
  setInterval(function () {
    var now = Date.now();
    for (var hex in planes) {
      var e = planes[hex], b = e.base;
      if (!b || b.ground || b.speed == null || b.track == null || b.speed < 30) continue;
      var dt = Math.min((now - b.t) / 1000, maxS), nm = b.speed * dt / 3600, r = b.track * Math.PI / 180;
      var lat = b.lat + nm / 60 * Math.cos(r);
      var lon = b.lon + nm / 60 * Math.sin(r) / Math.max(Math.cos(lat * Math.PI / 180), 0.2);
      e.marker.setLatLng([lat, lon]);
    }
  }, 1000 / fps);
}

/* ------------------------------------------------------------ weather radar */
function startWeather() {
  if (!map.getPane('weather')) {
    var wp = map.createPane('weather');
    wp.style.zIndex = 255;                 /* above the dimming, below map labels */
    wp.style.pointerEvents = 'none';
  }
  var layer = null;
  function swap(newLayer) {
    /* whichever comes first, the new layer loading or the 20 s fallback, swaps; the other then does nothing */
    newLayer.once('load', function () { if (layer !== newLayer) { if (layer) map.removeLayer(layer); layer = newLayer; } });
    newLayer.addTo(map);
    setTimeout(function () { if (layer !== newLayer) { if (layer) map.removeLayer(layer); layer = newLayer; } }, 20000);
  }
  function refresh() {
    var op = +cfg.weather.opacity || 0.6;
    if (cfg.weather.source === 'rainviewer') {
      getJSON('https://api.rainviewer.com/public/weather-maps.json').then(function (j) {
        var past = j.radar && j.radar.past;
        if (!past || !past.length) return;
        swap(L.tileLayer(j.host + past[past.length - 1].path + '/256/{z}/{x}/{y}/2/1_1.png', {
          pane: 'weather', opacity: op, maxNativeZoom: 7, maxZoom: 20,
          attribution: 'Radar &copy; <a href="https://www.rainviewer.com/">RainViewer</a>'
        }));
      }).catch(function () {});
    } else {
      var bucket = Math.floor(Date.now() / 300000);  /* new tiles every 5 minutes */
      swap(L.tileLayer('https://mesonet.agron.iastate.edu/cache/tile.py/1.0.0/nexrad-n0q-900913/{z}/{x}/{y}.png?_=' + bucket, {
        pane: 'weather', opacity: op, maxNativeZoom: 10, maxZoom: 20,
        attribution: 'Radar: <a href="https://mesonet.agron.iastate.edu/">Iowa Environmental Mesonet</a> (NEXRAD)'
      }));
    }
  }
  refresh();
  setInterval(refresh, 5 * 60 * 1000);
}

/* ------------------------------------------------------------ airports */
function loadAirports() {
  getJSON('/api/airports').then(function (d) {
    if (d.status === 'loading') { setTimeout(loadAirports, 15000); return; }
    drawAirports(d.airports || []);
  }).catch(function () { setTimeout(loadAirports, 60000); });
}

function drawAirports(list) {
  if (!map.getPane('airports')) {
    var ap = map.createPane('airports');
    ap.style.zIndex = 380;                 /* above map and weather, below trails and planes */
    ap.style.pointerEvents = 'none';
  }
  var group = L.layerGroup().addTo(map), a = cfg.airports;
  extras.airports = [];
  list.forEach(function (ap) {
    var big = ap.type === 'large_airport', med = ap.type === 'medium_airport';
    if (a.runways) {
      ap.runways.forEach(function (r) {
        L.polyline([[r[0], r[1]], [r[2], r[3]]], {
          pane: 'airports', color: '#d8dee9', weight: big ? 3 : med ? 2.5 : 1.5, opacity: 0.85, interactive: false
        }).addTo(group);
      });
    }
    if (a.labels) {
      var code = ap.iata || ap.ident, el;
      var m = L.marker([ap.lat, ap.lon], {
        pane: 'airports', interactive: false, keyboard: false,
        icon: L.divIcon({ className: '', iconSize: [0, 0],
          html: '<div class="apt' + (big ? ' big' : '') + '"><span class="code">' + esc(code) + '</span><span class="tr"></span></div>' })
      }).addTo(group);
      extras.airports.push({ codes: [ap.iata, ap.ident].filter(Boolean), marker: m });
    }
  });
  extras.airportLayer = group;
}

function updateAirportTraffic() {
  if (!extras.airports.length) return;
  var dep = {}, arr = {};
  for (var hex in planes) {
    var p = planes[hex].info || {}, r = String(p.route || '').split('-');
    if (r.length < 2 || p.ground) continue;
    dep[r[0]] = (dep[r[0]] || 0) + 1;
    arr[r[r.length - 1]] = (arr[r[r.length - 1]] || 0) + 1;
  }
  extras.airports.forEach(function (ap) {
    var el = ap.marker.getElement();
    if (!el) return;
    var d = 0, a = 0;
    ap.codes.forEach(function (c) { d += dep[c] || 0; a += arr[c] || 0; });
    el.querySelector('.tr').innerHTML = (d || a)
      ? ' <span class="dep">▲' + d + '</span> <span class="arr">▼' + a + '</span>' : '';
  });
}

/* ------------------------------------------------------------ day / night */
/* Solar elevation in degrees (NOAA approximation, good to a fraction of a degree). */
function sunElevation(date, lat, lon) {
  var rad = Math.PI / 180, d = date / 86400000 - 10957.5;         /* days since J2000 */
  var g = (357.529 + 0.98560028 * d) * rad;
  var q = 280.459 + 0.98564736 * d;
  var L2 = (q + 1.915 * Math.sin(g) + 0.020 * Math.sin(2 * g)) * rad;
  var e = (23.439 - 0.00000036 * d) * rad;
  var ra = Math.atan2(Math.cos(e) * Math.sin(L2), Math.cos(L2));
  var dec = Math.asin(Math.sin(e) * Math.sin(L2));
  var gmst = (18.697374558 + 24.06570982441908 * d) % 24;
  var ha = ((gmst * 15 + lon) * rad - ra);
  return Math.asin(Math.sin(lat * rad) * Math.sin(dec) + Math.cos(lat * rad) * Math.cos(dec) * Math.cos(ha)) / rad;
}

function applyDayNight() {
  var night = sunElevation(Date.now(), cfg.map.center_lat, cfg.map.center_lon) < -0.833;
  var tiles = night ? cfg.daynight.night_tiles : cfg.map.tiles;
  var dim = night ? cfg.daynight.night_dim : cfg.map.dim;
  if (extras.dayNight === tiles + '|' + dim) return;
  extras.dayNight = tiles + '|' + dim;
  if (baseLayer) map.removeLayer(baseLayer);
  baseLayer = addBaseMap(map, Object.assign({}, cfg.map, { tiles: tiles }));
  addDimLayer(map, dim);
}

/* ------------------------------------------------------------ rings and coverage */
function drawRings(home) {
  var r = cfg.rings, g = L.layerGroup().addTo(map);
  for (var i = 1; i <= (+r.count || 4); i++) {
    var nm = i * (+r.interval_nm || 25);
    L.circle([home.lat, home.lon], { radius: nm * 1852, color: r.color, weight: 1, opacity: 0.6,
                                     dashArray: '3 6', fill: false, interactive: false }).addTo(g);
    L.marker([home.lat + nm / 60, home.lon], { interactive: false, keyboard: false,
      icon: L.divIcon({ className: '', iconSize: [0, 0], html: '<div class="ringlbl" style="color:' + esc(r.color) + '">' + nm + ' nm</div>' })
    }).addTo(g);
  }
  extras.rings = g;
}

function loadCoverage() {
  getJSON('/api/coverage').then(function (d) {
    var pts = (d.bins || []).filter(Boolean).map(function (b) { return [b[1], b[2]]; });
    if (extras.coverage) map.removeLayer(extras.coverage);
    if (pts.length < 3) return;
    extras.coverage = L.polygon(pts, { color: cfg.rings.coverage_color, weight: 1.5, opacity: 0.7,
                                       dashArray: '6 4', fill: false, interactive: false }).addTo(map);
  }).catch(function () {});
}

/* ------------------------------------------------------------ alerts */
var COMPASS = ['N', 'NE', 'E', 'SE', 'S', 'SW', 'W', 'NW'];
function alertText(p) {
  var bits = [p.flight || p.callsign || p.hex];
  if (p.type) bits.push(p.type);
  if (p.route) bits.push(fmtRoute(p.route));
  if (p.alt != null && !p.ground) bits.push(Math.round(p.alt).toLocaleString('en-US') + ' ft');
  if (p.dist_nm != null) bits.push(p.dist_nm.toFixed(1) + ' nm ' + COMPASS[Math.round((p.bearing || 0) / 45) % 8]);
  return bits.map(esc).join(' · ');
}

function queueBanner(kind, title, p, color) {
  var item = { kind: kind, color: color || '', html: '<b>' + esc(title) + '</b> &nbsp;' + alertText(p) };
  if (kind === 'emg') extras.banner.unshift(item); else extras.banner.push(item);   /* emergencies jump the queue */
  if (!extras.bannerBusy) nextBanner();
}

function nextBanner() {
  var el = document.getElementById('banner'), item = extras.banner.shift();
  if (!item) { el.className = ''; extras.bannerBusy = false; return; }
  extras.bannerBusy = true;
  el.innerHTML = item.html;
  if (item.color) el.style.setProperty('--watch', item.color); else el.style.removeProperty('--watch');
  /* sit just below the ticker rather than over it */
  var tk = document.getElementById('ticker');
  el.style.top = ((tk && tk.offsetHeight && getComputedStyle(tk).display !== 'none') ? tk.offsetHeight : 0) + 10 + 'px';
  el.className = 'show ' + item.kind;
  setTimeout(function () { el.className = ''; setTimeout(nextBanner, 600); }, (+cfg.alerts.banner_seconds || 12) * 1000);
}

function checkAlerts() {
  var now = Date.now(), al = cfg.alerts || {};
  /* forget alert history for planes that have gone, once it can no longer matter (longest hold-off is 30 min) */
  if (!extras.pruned || now - extras.pruned > 10 * 60000) {
    extras.pruned = now;
    Object.keys(extras.shown).forEach(function (k) {
      var hex = k.slice(1);
      if (!planes[hex] && (k[0] === 'o' || now - extras.shown[k] > 30 * 60000)) delete extras.shown[k];
    });
  }
  for (var hex in planes) {
    var p = planes[hex].info, s = extras.shown;
    if (!p) continue;
    if (p.emergency && now - (s['e' + hex] || 0) > 10 * 60000) { s['e' + hex] = now; queueBanner('emg', '⚠ ' + p.emergency, p); }
    if (p.watch && (cfg.watchlist || {}).banner !== false && now - (s['w' + hex] || 0) > 30 * 60000) {
      s['w' + hex] = now; queueBanner('watch', '★ ' + p.watch, p, p.watch_color);
    }
    if (al.overhead) {
      if (p.overhead && !s['o' + hex]) { s['o' + hex] = 1; queueBanner('over', '✈ Overhead', p); }
      if (!p.overhead && s['o' + hex] && (p.dist_nm == null || p.dist_nm > (+al.overhead_nm || 3) * 1.5)) delete s['o' + hex];
    }
  }
}
