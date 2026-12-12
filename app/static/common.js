/* Shared bits for the map and config pages. */
/* Map styles that need no API key (checked Dec 2026). Some add a labels layer drawn above the dimming.
   OpenStreetMap-community servers (osm, osm_de, osm_hot, opentopo) are volunteer-run: fine for one kiosk. */
var ESRI = 'https://server.arcgisonline.com/ArcGIS/rest/services/';
var ESRI_ATTR = 'Tiles &copy; Esri';
var OSM_ATTR = '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors';
var TILE_PRESETS = {
  osm:          { bg: '#e9e5dc', name: 'OpenStreetMap (standard)', url: 'https://tile.openstreetmap.org/{z}/{x}/{y}.png', attribution: OSM_ATTR, maxNativeZoom: 19 },
  osm_de:       { bg: '#ece9e3', name: 'OpenStreetMap (softer German style)', url: 'https://tile.openstreetmap.de/{z}/{x}/{y}.png', attribution: OSM_ATTR, maxNativeZoom: 18 },
  osm_hot:      { bg: '#ebe7e0', name: 'OpenStreetMap Humanitarian', url: 'https://{s}.tile.openstreetmap.fr/hot/{z}/{x}/{y}.png', subdomains: 'abc',
                  attribution: OSM_ATTR + ', style HOT, hosted by OSM France', maxNativeZoom: 19 },
  opentopo:     { bg: '#e8e0c8', name: 'OpenTopoMap (terrain)', url: 'https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png', subdomains: 'abc',
                  attribution: OSM_ATTR + ', SRTM | style &copy; OpenTopoMap (CC-BY-SA)', maxNativeZoom: 17 },
  esri_dark:    { bg: '#313133', name: 'Esri Dark Gray (dark, clean)', url: ESRI + 'Canvas/World_Dark_Gray_Base/MapServer/tile/{z}/{y}/{x}', attribution: ESRI_ATTR, maxNativeZoom: 16,
                  labels: [ESRI + 'Canvas/World_Dark_Gray_Reference/MapServer/tile/{z}/{y}/{x}'] },
  esri_light:   { bg: '#e8e8e8', name: 'Esri Light Gray (light, clean)', url: ESRI + 'Canvas/World_Light_Gray_Base/MapServer/tile/{z}/{y}/{x}', attribution: ESRI_ATTR, maxNativeZoom: 16,
                  labels: [ESRI + 'Canvas/World_Light_Gray_Reference/MapServer/tile/{z}/{y}/{x}'] },
  esri_street:  { bg: '#ebe8e1', name: 'Esri Streets', url: ESRI + 'World_Street_Map/MapServer/tile/{z}/{y}/{x}', attribution: ESRI_ATTR, maxNativeZoom: 19 },
  esri_topo:    { bg: '#ece9e1', name: 'Esri Topographic', url: ESRI + 'World_Topo_Map/MapServer/tile/{z}/{y}/{x}', attribution: ESRI_ATTR, maxNativeZoom: 19 },
  esri_natgeo:  { bg: '#d9dcc0', name: 'National Geographic style', url: ESRI + 'NatGeo_World_Map/MapServer/tile/{z}/{y}/{x}', attribution: ESRI_ATTR + ', National Geographic', maxNativeZoom: 16 },
  esri_imagery: { bg: '#2f3a2c', name: 'Satellite', url: ESRI + 'World_Imagery/MapServer/tile/{z}/{y}/{x}', attribution: ESRI_ATTR + ', Maxar, Earthstar Geographics', maxNativeZoom: 19 },
  esri_hybrid:  { bg: '#2f3a2c', name: 'Satellite with labels and roads', url: ESRI + 'World_Imagery/MapServer/tile/{z}/{y}/{x}', attribution: ESRI_ATTR + ', Maxar, Earthstar Geographics', maxNativeZoom: 19,
                  labels: [ESRI + 'Reference/World_Transportation/MapServer/tile/{z}/{y}/{x}', ESRI + 'Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}'] },
  esri_relief:  { bg: '#d7d2cb', name: 'Shaded relief (minimal)', url: ESRI + 'World_Shaded_Relief/MapServer/tile/{z}/{y}/{x}', attribution: ESRI_ATTR, maxNativeZoom: 13,
                  labels: [ESRI + 'Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}'] },
  usgs_topo:    { bg: '#f0eee6', name: 'USGS Topo (US only)', url: 'https://basemap.nationalmap.gov/arcgis/rest/services/USGSTopo/MapServer/tile/{z}/{y}/{x}', attribution: 'USGS The National Map', maxNativeZoom: 16 },
  usgs_imagery: { bg: '#2f3a2c', name: 'USGS Imagery (US only)', url: 'https://basemap.nationalmap.gov/arcgis/rest/services/USGSImageryOnly/MapServer/tile/{z}/{y}/{x}', attribution: 'USGS The National Map', maxNativeZoom: 16 }
};

/* Adds the base map (and any labels layer) to a Leaflet map; returns a layer group so it can be swapped. */
function addBaseMap(map, mapCfg) {
  var p = mapCfg.tiles === 'custom'
    ? { url: mapCfg.custom_tile_url || TILE_PRESETS.osm.url, attribution: mapCfg.custom_tile_attribution || '', maxNativeZoom: 19 }
    : (TILE_PRESETS[mapCfg.tiles] || TILE_PRESETS.osm);
  if (!map.getPane('labels')) {
    var lp = map.createPane('labels');
    lp.style.zIndex = 260;               /* above the dimming (250), below trails and planes */
    lp.style.pointerEvents = 'none';
  }
  var opts = { attribution: p.attribution, maxZoom: 20, maxNativeZoom: p.maxNativeZoom || 19 };
  if (p.subdomains) opts.subdomains = p.subdomains;
  /* Fractional zoom scales tiles, which can leave hairline seams; a background close to the map's own color hides them. */
  map.getContainer().style.background = p.bg || '#808080';
  var group = L.layerGroup([L.tileLayer(p.url, opts)]);
  (p.labels || []).forEach(function (u) {
    group.addLayer(L.tileLayer(u, { pane: 'labels', maxZoom: 20, maxNativeZoom: p.maxNativeZoom || 19 }));
  });
  return group.addTo(map);
}

/* ---- altitude colors ---- */
var DEFAULT_ALT_STOPS = [[0, '#ff6a00'], [4000, '#ffd000'], [10000, '#3cd65c'], [20000, '#00c8ff'], [30000, '#4f7bff'], [40000, '#d14fff']];
var DEFAULT_SPEED_STOPS = [[0, '#4f7bff'], [150, '#00c8ff'], [250, '#3cd65c'], [350, '#ffd000'], [450, '#ff6a00'], [550, '#ff2d55']];

function hexToRgb(h) {
  h = String(h || '#ffffff').replace('#', '');
  if (h.length === 3) h = h.replace(/./g, '$&$&');
  var n = parseInt(h, 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}
function rgbToHex(c) {
  return '#' + c.map(function (v) { return ('0' + Math.round(v).toString(16)).slice(-2); }).join('');
}
function sortedStops(stops, fallback) {
  return (stops && stops.length ? stops : (fallback || DEFAULT_ALT_STOPS)).slice()
    .filter(function (s) { return s && isFinite(+s[0]); })
    .sort(function (a, b) { return a[0] - b[0]; });
}
/* color for a value (altitude ft or speed kt), blending between the two nearest stops */
function stopColor(alt, stops) {
  var st = sortedStops(stops);
  if (alt == null || !isFinite(alt)) return st[0][1];
  if (alt <= st[0][0]) return st[0][1];
  for (var i = 1; i < st.length; i++) {
    if (alt <= st[i][0]) {
      var t = (alt - st[i - 1][0]) / ((st[i][0] - st[i - 1][0]) || 1);
      var a = hexToRgb(st[i - 1][1]), b = hexToRgb(st[i][1]);
      return rgbToHex([a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t]);
    }
  }
  return st[st.length - 1][1];
}
function planeColor(p, pc) {
  if (p.ground) return pc.ground_color || '#9a9a9a';
  if (pc.color_mode === 'fixed') return pc.fixed_color || '#f5f5f5';
  if (pc.color_mode === 'speed') return stopColor(p.speed, sortedStops(pc.speed_stops, DEFAULT_SPEED_STOPS));
  return stopColor(p.alt, sortedStops(pc.alt_stops, DEFAULT_ALT_STOPS));
}
/* the stops in use for the current color mode, with the unit they are measured in */
function activeScale(pc) {
  if (pc.color_mode === 'speed') return { stops: sortedStops(pc.speed_stops, DEFAULT_SPEED_STOPS), unit: 'kt' };
  return { stops: sortedStops(pc.alt_stops, DEFAULT_ALT_STOPS), unit: 'ft' };
}
/* CSS gradient across the stop range, for legends */
function gradientCSS(stops) {
  var st = sortedStops(stops), lo = st[0][0], hi = st[st.length - 1][0], span = (hi - lo) || 1;
  return 'linear-gradient(to right,' + st.map(function (s) {
    return s[1] + ' ' + ((s[0] - lo) / span * 100).toFixed(1) + '%';
  }).join(',') + ')';
}

function getJSON(url) {
  return fetch(url, { cache: 'no-store' }).then(function (r) {
    if (!r.ok) throw new Error(url + ' -> HTTP ' + r.status);
    return r.json();
  });
}

function esc(s) {
  return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
    return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
  });
}

function fmtRoute(r) {
  return r ? String(r).split('-').join(' → ') : '';
}

/* Dim the map tiles with a dark layer between the tiles and the planes.
   (Fading the tile pane instead shows hairline seams at fractional zoom levels.) */
function addDimLayer(map, dim) {
  var pane = map.getPane('dim') || map.createPane('dim');
  pane.style.zIndex = 250;            /* tiles are 200, overlays/markers 400+ */
  pane.style.pointerEvents = 'none';
  var el = pane.querySelector('.dim-layer');
  if (!el) {
    el = L.DomUtil.create('div', 'dim-layer', pane);
    el.style.cssText = 'position:absolute;left:-20000px;top:-20000px;width:40000px;height:40000px;background:#000;pointer-events:none;';
  }
  el.style.opacity = String(Math.min(Math.max(+dim || 0, 0), 0.9));
  return el;
}

/* ---- aircraft silhouettes (viewBox -16..16, nose up) and a type classifier ----
   d = airframe, e = engines/props drawn under it, o = parts drawn over it (rotor blades). */
var AIRCRAFT_SHAPES = {
  quad: { scale: 1.35, name: 'Four-engine heavy',
    d: 'M0,-15.5 C1.6,-15.5 2.6,-13 2.6,-10 L2.6,-3 L15,5 L15,8 L2.6,4 L2.6,10.5 L7.5,13.5 L7.5,15.5 L0,14 L-7.5,15.5 L-7.5,13.5 L-2.6,10.5 L-2.6,4 L-15,8 L-15,5 L-2.6,-3 L-2.6,-10 C-2.6,-13 -1.6,-15.5 0,-15.5 Z',
    e: 'M4.6,-4.2 h2 v4.5 h-2 Z M9.6,-1.2 h2 v4.5 h-2 Z M-6.6,-4.2 h2 v4.5 h-2 Z M-11.6,-1.2 h2 v4.5 h-2 Z' },
  heavy: { scale: 1.25, name: 'Wide-body twin',
    d: 'M0,-15.5 C1.6,-15.5 2.6,-13 2.6,-10 L2.6,-3 L15,5 L15,8 L2.6,4 L2.6,10.5 L7.5,13.5 L7.5,15.5 L0,14 L-7.5,15.5 L-7.5,13.5 L-2.6,10.5 L-2.6,4 L-15,8 L-15,5 L-2.6,-3 L-2.6,-10 C-2.6,-13 -1.6,-15.5 0,-15.5 Z',
    e: 'M5.9,-3.6 h2.5 v4.8 h-2.5 Z M-8.4,-3.6 h2.5 v4.8 h-2.5 Z' },
  narrow: { scale: 1.0, name: 'Narrow-body jet',
    d: 'M0,-15 L2,-9 L2,-3 L14,4 L14,7 L2,3 L2,10 L6,13 L6,15 L0,13.5 L-6,15 L-6,13 L-2,10 L-2,3 L-14,7 L-14,4 L-2,-3 L-2,-9 Z' },
  regional: { scale: 0.9, name: 'Regional jet',
    d: 'M0,-15 C1.3,-15 1.8,-13 1.8,-10 L1.8,-2 L12.5,2.5 L12.5,4.5 L1.8,2 L1.8,11 L6.5,13.5 L6.5,15 L0,14.2 L-6.5,15 L-6.5,13.5 L-1.8,11 L-1.8,2 L-12.5,4.5 L-12.5,2.5 L-1.8,-2 L-1.8,-10 C-1.8,-13 -1.3,-15 0,-15 Z',
    e: 'M2,5 h2.4 v5 h-2.4 Z M-4.4,5 h2.4 v5 h-2.4 Z' },
  bizjet: { scale: 0.75, name: 'Business jet',
    d: 'M0,-15 C1.2,-15 1.6,-12.5 1.6,-9 L1.6,-1 L11,5 L11,6.8 L1.6,3 L1.6,10.5 L6,13.8 L6,15.2 L0,14.4 L-6,15.2 L-6,13.8 L-1.6,10.5 L-1.6,3 L-11,6.8 L-11,5 L-1.6,-1 L-1.6,-9 C-1.6,-12.5 -1.2,-15 0,-15 Z',
    e: 'M1.8,4.5 h2.2 v4.5 h-2.2 Z M-4,4.5 h2.2 v4.5 h-2.2 Z' },
  turboprop: { scale: 0.9, name: 'Turboprop',
    d: 'M0,-14 C1.3,-14 1.7,-12 1.7,-9 L1.7,-4 L14.5,-3 L14.5,-0.5 L1.7,0 L1.7,10 L5.5,11.5 L5.5,13.5 L0,12.8 L-5.5,13.5 L-5.5,11.5 L-1.7,10 L-1.7,0 L-14.5,-0.5 L-14.5,-3 L-1.7,-4 L-1.7,-9 C-1.7,-12 -1.3,-14 0,-14 Z',
    e: 'M5,-7 h2 v6 h-2 Z M-7,-7 h2 v6 h-2 Z M3.6,-7.8 h4.8 v1 h-4.8 Z M-8.4,-7.8 h4.8 v1 h-4.8 Z' },
  light: { scale: 0.7, name: 'Light aircraft',
    d: 'M0,-12 C1,-12 1.4,-10.5 1.4,-8.5 L1.4,-5.5 L13,-5 L13,-2.5 L1.4,-2.2 L1.2,7 L4.5,8 L4.5,10 L0,9.6 L-4.5,10 L-4.5,8 L-1.2,7 L-1.4,-2.2 L-13,-2.5 L-13,-5 L-1.4,-5.5 L-1.4,-8.5 C-1.4,-10.5 -1,-12 0,-12 Z',
    e: 'M-3.5,-13.2 h7 v1 h-7 Z' },
  heli: { scale: 0.85, name: 'Helicopter',
    d: 'M0,-8 C3,-8 3.5,-4 3.5,-1 C3.5,2.5 2,4 0.8,4.5 L0.6,13 L3,13.5 L3,15 L-3,15 L-3,13.5 L-0.6,13 L-0.8,4.5 C-2,4 -3.5,2.5 -3.5,-1 C-3.5,-4 -3,-8 0,-8 Z',
    o: 'M-10.6,-11.6 L-9.4,-12.4 L10.6,9.6 L9.4,10.4 Z M10.6,-11.6 L9.4,-12.4 L-10.6,9.6 L-9.4,10.4 Z' }
};

/* ICAO type designator (e.g. B738, CRJ9, C172) first, then the ADS-B emitter category, then a generic jet. */
var TYPE_RULES = [
  ['quad',      /^(B74|A38|A34|IL96|C5M|B52|E3[TC]F|K35|C135|E6|A124|A225)/],
  ['heavy',     /^(B76|B77|B78|A30[0-9B]|A310|A33|A35|MD11|DC10|L101|IL86|C17(?![0-9])|KC10|A400)/],
  ['narrow',    /^(B73|B75|B72|B71|A31[89]|A32|A2[01]N|BCS|MD8|MD9|C919|E19|E29|DC9|B3[0-9]M|A220)/],
  ['regional',  /^(CRJ|E13|E14|E45|E17|E75|F70|F100|B46|RJ[0-9]|J328)/],
  ['bizjet',    /^(C25|C5[0-9]|C6[0-9]|C7[0-9]|GLF|GL[57]|GLEX|G150|G280|CL3|CL6|LJ|FA[0-9]|F2TH|F900|E50P|E55P|E35L|HDJT|PC24|BE40|H25|PRM|SF50|ASTR|WW24|GALX)/],
  ['turboprop', /^(AT[4-7]|DH8|DHC6|DHC7|SF34|E120|B190|BE20|BE30|BE9|B350|PC12|C208|TBM|P180|D328|SW[34]|JS[34]|C130|C30J|AN[23]|MU2|AC9|PAY|BE99|C441|L410)/],
  ['heli',      /^(R22|R44|R66|EC[0-9]|AS[0-9]|B06|B40|B42|B43|B47|S76|S92|H60|A10[0-9]|A1[1-6]9|MD5|MD6|EN28|EN48|BK17|H12|H13|H14|H16|UH|AH6|CH4|B212|B412|S61|S64|K32|MI[0-9])/],
  ['light',     /^(C1[0-9]{2}|C2[0-9]{2}|C3[0-9]{2}|C4[0-9]{2}|P28|P32|P46|PA|SR2|DA[0-9]|BE[0-9]{2}|M20|AA5|GA8|RV|DR40|PC6|C77|COL|BL8|CH7|GLAS|ULAC|EV97|SIRA|TAMP|LA4|AC1)/]
];
var CATEGORY_SHAPE = { A1: 'light', A2: 'bizjet', A3: 'narrow', A4: 'narrow', A5: 'heavy', A6: 'bizjet', A7: 'heli' };

function aircraftShape(p) {
  var t = String(p.type || '').toUpperCase();
  if (t) for (var i = 0; i < TYPE_RULES.length; i++) if (TYPE_RULES[i][1].test(t)) return TYPE_RULES[i][0];
  return CATEGORY_SHAPE[String(p.category || '').toUpperCase()] || 'narrow';
}

/* ---------- friendly aircraft type names ----------
   ICAO type designators (what ADS-B databases report) to the names people use. Anything not listed shows its code. */
var TYPE_NAMES = {
  /* Boeing */
  B712: '717-200', B722: '727-200', B732: '737-200', B733: '737-300', B734: '737-400', B735: '737-500',
  B736: '737-600', B737: '737-700', B738: '737-800', B739: '737-900', B37M: '737 MAX 7', B38M: '737 MAX 8',
  B39M: '737 MAX 9', B3XM: '737 MAX 10', BBJ1: 'BBJ', BBJ2: 'BBJ2', B742: '747-200', B744: '747-400',
  B748: '747-8', B74S: '747SP', B752: '757-200', B753: '757-300', B762: '767-200', B763: '767-300',
  B764: '767-400', B772: '777-200', B77L: '777-200LR', B773: '777-300', B77W: '777-300ER', B778: '777-8',
  B779: '777-9', B788: '787-8', B789: '787-9', B78X: '787-10', MD11: 'MD-11', MD82: 'MD-82', MD83: 'MD-83',
  MD88: 'MD-88', MD90: 'MD-90', DC10: 'DC-10',
  /* Airbus */
  A318: 'A318', A319: 'A319', A320: 'A320', A321: 'A321', A19N: 'A319neo', A20N: 'A320neo', A21N: 'A321neo',
  BCS1: 'A220-100', BCS3: 'A220-300', A306: 'A300-600', A310: 'A310', A332: 'A330-200', A333: 'A330-300',
  A338: 'A330-800', A339: 'A330-900', A342: 'A340-200', A343: 'A340-300', A346: 'A340-600',
  A359: 'A350-900', A35K: 'A350-1000', A388: 'A380', A3ST: 'Beluga', A337: 'BelugaXL',
  /* regional */
  CRJ1: 'CRJ-100', CRJ2: 'CRJ-200', CRJ7: 'CRJ-700', CRJ9: 'CRJ-900', CRJX: 'CRJ-1000',
  E135: 'ERJ-135', E145: 'ERJ-145', E45X: 'ERJ-145XR', E170: 'E170', E75L: 'E175', E75S: 'E175',
  E190: 'E190', E195: 'E195', E290: 'E190-E2', E295: 'E195-E2', DH8A: 'Dash 8-100', DH8B: 'Dash 8-200',
  DH8C: 'Dash 8-300', DH8D: 'Dash 8-400', AT43: 'ATR 42', AT45: 'ATR 42-500', AT46: 'ATR 42-600',
  AT72: 'ATR 72', AT75: 'ATR 72-500', AT76: 'ATR 72-600', SF34: 'Saab 340', B190: 'Beech 1900',
  /* business jets */
  C25A: 'Citation CJ2', C25B: 'Citation CJ3', C25C: 'Citation CJ4', C25M: 'Citation M2', C510: 'Citation Mustang',
  C525: 'CitationJet', C550: 'Citation II', C560: 'Citation V', C56X: 'Citation Excel', C650: 'Citation III',
  C680: 'Citation Sovereign', C68A: 'Citation Latitude', C700: 'Citation Longitude', C750: 'Citation X',
  E50P: 'Phenom 100', E55P: 'Phenom 300', E545: 'Praetor 500', E550: 'Praetor 600', E35L: 'Legacy 600',
  CL30: 'Challenger 300', CL35: 'Challenger 350', CL60: 'Challenger 600', GLF4: 'Gulfstream IV',
  GLF5: 'Gulfstream V', GLF6: 'Gulfstream G650', GA5C: 'Gulfstream G500', GA6C: 'Gulfstream G600',
  GA7C: 'Gulfstream G700', G280: 'Gulfstream G280', GLEX: 'Global Express', GL5T: 'Global 5000',
  GL7T: 'Global 7500', F2TH: 'Falcon 2000', F900: 'Falcon 900', FA7X: 'Falcon 7X', FA8X: 'Falcon 8X',
  FA50: 'Falcon 50', LJ35: 'Learjet 35', LJ45: 'Learjet 45', LJ60: 'Learjet 60', LJ75: 'Learjet 75',
  HDJT: 'HondaJet', PC24: 'PC-24', SF50: 'Vision Jet', H25B: 'Hawker 800', BE40: 'Beechjet 400',
  /* turboprops and pistons */
  PC12: 'PC-12', C208: 'Caravan', TBM7: 'TBM 700', TBM8: 'TBM 850', TBM9: 'TBM 900', BE20: 'King Air 200',
  BE30: 'King Air 300', B350: 'King Air 350', BE9L: 'King Air 90', BE36: 'Bonanza', BE58: 'Baron',
  C172: 'Cessna 172', C182: 'Cessna 182', C152: 'Cessna 152', C150: 'Cessna 150', C206: 'Cessna 206',
  C210: 'Cessna 210', C310: 'Cessna 310', C340: 'Cessna 340', C414: 'Cessna 414', C421: 'Cessna 421',
  SR20: 'Cirrus SR20', SR22: 'Cirrus SR22', S22T: 'Cirrus SR22T', P28A: 'Piper Cherokee', P28R: 'Piper Arrow',
  PA32: 'Piper Saratoga', PA34: 'Piper Seneca', PA44: 'Piper Seminole', PA46: 'Piper Malibu', M20P: 'Mooney M20',
  DA40: 'Diamond DA40', DA42: 'Diamond DA42', DA62: 'Diamond DA62',
  /* helicopters */
  R22: 'Robinson R22', R44: 'Robinson R44', R66: 'Robinson R66', EC20: 'H120', EC30: 'H130', EC35: 'H135',
  EC45: 'H145', EC55: 'H155', EC75: 'H175', AS50: 'H125 AStar', AS55: 'TwinStar', AS65: 'Dauphin',
  B06: 'Bell 206', B407: 'Bell 407', B412: 'Bell 412', B429: 'Bell 429', B505: 'Bell 505', A109: 'AW109',
  A119: 'AW119', A139: 'AW139', A169: 'AW169', S76: 'S-76', S92: 'S-92', H60: 'Black Hawk', H47: 'Chinook',
  MD52: 'MD 520N', MD60: 'MD 600N', EXPL: 'MD Explorer',
  /* military */
  C17: 'C-17', C5M: 'C-5M', C130: 'C-130', C30J: 'C-130J', K35R: 'KC-135R', KC10: 'KC-10', KC46: 'KC-46',
  E3TF: 'E-3 Sentry', E6: 'E-6 Mercury', P8: 'P-8 Poseidon', V22: 'V-22 Osprey', C2: 'C-2 Greyhound',
  C12: 'C-12 Huron', C40: 'C-40', C32: 'C-32', C37A: 'C-37A', C37B: 'C-37B', B52: 'B-52', B1: 'B-1',
  B2: 'B-2', F16: 'F-16', F15: 'F-15', F18S: 'F/A-18', F35: 'F-35', F22: 'F-22', T38: 'T-38', T6: 'T-6',
  U2: 'U-2', R135: 'RC-135', A10: 'A-10'
};
function typeName(t, mode) {
  if (!t) return '';
  return mode === 'code' ? t : (TYPE_NAMES[t] || t);
}
