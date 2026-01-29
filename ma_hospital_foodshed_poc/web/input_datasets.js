const sources = {
  boundary: '../data_out/ma_boundary.geojson',
  blockgroups: '../data_out/pop_blockgroups_ma.geojson',
  hospitals: '../data_out/hospitals_ma.geojson',
};

const map = new maplibregl.Map({
  container: 'map',
  style: {
    version: 8,
    sources: {
      osm: {
        type: 'raster',
        tiles: ['https://tile.openstreetmap.org/{z}/{x}/{y}.png'],
        tileSize: 256,
        attribution: '© OpenStreetMap contributors',
      },
    },
    layers: [
      { id: 'osm', type: 'raster', source: 'osm', paint: { 'raster-saturation': -0.5, 'raster-brightness-min': 0.05, 'raster-brightness-max': 0.8 } },
    ],
  },
  center: [-71.8, 42.2],
  zoom: 7,
});
map.addControl(new maplibregl.NavigationControl(), 'top-right');

map.on('load', async () => {
  const boundary = await fetch(sources.boundary).then((r) => r.json());
  const bbox = turf.bbox(boundary);
  map.fitBounds(
    [
      [bbox[0], bbox[1]],
      [bbox[2], bbox[3]],
    ],
    { padding: 20 }
  );

  map.addSource('boundary', { type: 'geojson', data: sources.boundary });
  map.addLayer({ id: 'boundary-line', type: 'line', source: 'boundary', paint: { 'line-color': '#58a6ff', 'line-width': 1.2 } });

  map.addSource('blockgroups', { type: 'geojson', data: sources.blockgroups });
  map.addLayer({
    id: 'blockgroups-fill',
    type: 'fill',
    source: 'blockgroups',
    paint: {
      'fill-color': [
        'interpolate',
        ['linear'],
        ['get', 'pop_density'],
        0,
        '#111827',
        100,
        '#1f2937',
        500,
        '#334155',
        1500,
        '#475569',
        3000,
        '#94a3b8',
      ],
      'fill-opacity': 0.55,
    },
  });
  map.addLayer({ id: 'blockgroups-outline', type: 'line', source: 'blockgroups', paint: { 'line-color': 'rgba(255,255,255,0.1)', 'line-width': 0.4 } });

  map.addSource('hospitals', { type: 'geojson', data: sources.hospitals });
  map.addLayer({
    id: 'hospitals',
    type: 'circle',
    source: 'hospitals',
    paint: {
      'circle-radius': ['interpolate', ['linear'], ['zoom'], 6, 4, 10, 7, 14, 10],
      'circle-color': '#f85149',
      'circle-stroke-color': '#fff',
      'circle-stroke-width': 1.4,
    },
  });

  wireToggles();
  wirePopups();
});

function wireToggles() {
  const toggle = (id, layerIds, onCheck) => {
    document.getElementById(id).addEventListener('change', async (e) => {
      if (onCheck && e.target.checked) {
        await onCheck();
      }
      const visibility = e.target.checked ? 'visible' : 'none';
      layerIds.forEach((layer) => {
        if (map.getLayer(layer)) map.setLayoutProperty(layer, 'visibility', visibility);
      });
    });
  };

  toggle('toggle-boundary', ['boundary-line']);
  toggle('toggle-blockgroups', ['blockgroups-fill', 'blockgroups-outline']);
  toggle('toggle-hospitals', ['hospitals']);
  toggle('toggle-farms', ['farms-fill', 'farms-outline'], loadFarmFeatures);
}

function wirePopups() {
  const popup = new maplibregl.Popup({ closeButton: false, closeOnClick: false, className: 'popup' });

  map.on('mousemove', 'hospitals', (e) => {
    const p = e.features[0].properties;
    popup
      .setLngLat(e.lngLat)
      .setHTML(`<div class="popup-title">${p.name || 'Hospital'}</div><div class="popup-row">Type: <span>${p.type || ''}</span></div>`)
      .addTo(map);
  });
  map.on('mouseleave', 'hospitals', () => popup.remove());

  map.on('mousemove', 'blockgroups-fill', (e) => {
    if (map.getLayoutProperty('blockgroups-fill', 'visibility') === 'none') return;
    const p = e.features[0].properties;
    popup
      .setLngLat(e.lngLat)
      .setHTML(
        `<div class="popup-title">Block group</div>
         <div class="popup-row">Population: <span>${p.pop}</span></div>
         <div class="popup-row">Density: <span>${Number(p.pop_density).toFixed(1)}/km²</span></div>`
      )
      .addTo(map);
  });
  map.on('mouseleave', 'blockgroups-fill', () => popup.remove());

  map.on('mousemove', 'farms-fill', (e) => {
    if (map.getLayoutProperty('farms-fill', 'visibility') === 'none') return;
    const p = e.features[0].properties;
    popup
      .setLngLat(e.lngLat)
      .setHTML(`<div class="popup-title">OSM farm feature</div><div class="popup-row">Tags: <span>${p.summary || 'farmland'}</span></div>`)
      .addTo(map);
  });
  map.on('mouseleave', 'farms-fill', () => popup.remove());
}

async function loadFarmFeatures() {
  if (map.getSource('farms')) {
    map.setLayoutProperty('farms-fill', 'visibility', 'visible');
    map.setLayoutProperty('farms-outline', 'visibility', 'visible');
    return;
  }
  setStatus('Loading farm polygons from OSM Overpass…');
  const bbox = map.getBounds().toArray().flat();
  const query = `
    [out:json][timeout:180];
    (
      way["landuse"~"farmland|farmyard"](${bbox[1]},${bbox[0]},${bbox[3]},${bbox[2]});
      relation["landuse"~"farmland|farmyard"](${bbox[1]},${bbox[0]},${bbox[3]},${bbox[2]});
      way["farm"](${bbox[1]},${bbox[0]},${bbox[3]},${bbox[2]});
      relation["farm"](${bbox[1]},${bbox[0]},${bbox[3]},${bbox[2]});
    );
    out geom;
  `;
  const endpoints = [
    'https://overpass-api.de/api/interpreter',
    'https://overpass.kumi.systems/api/interpreter',
    'https://overpass.nchc.org.tw/api/interpreter',
  ];
  let data = null;
  for (const url of endpoints) {
    try {
      const resp = await fetch(url, { method: 'POST', body: query, headers: { 'Content-Type': 'text/plain' } });
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      data = await resp.json();
      break;
    } catch (err) {
      console.warn('Overpass query failed', url, err);
    }
  }
  if (!data || !data.elements) {
    setStatus('Farm features unavailable (Overpass failed).');
    document.getElementById('toggle-farms').checked = false;
    return;
  }

  const features = data.elements
    .filter((el) => (el.type === 'way' || el.type === 'relation') && Array.isArray(el.geometry) && el.geometry.length >= 3)
    .map((el) => {
      const coords = el.geometry.map((pt) => [pt.lon, pt.lat]);
      const tags = el.tags || {};
      const summary = tags.landuse || tags.farm || 'farm';
      return {
        type: 'Feature',
        properties: { summary },
        geometry: { type: 'Polygon', coordinates: [coords] },
      };
    });

  if (!features.length) {
    setStatus('No farm polygons returned in the current map view.');
    document.getElementById('toggle-farms').checked = false;
    return;
  }

  map.addSource('farms', { type: 'geojson', data: { type: 'FeatureCollection', features } });
  map.addLayer({
    id: 'farms-fill',
    type: 'fill',
    source: 'farms',
    paint: { 'fill-color': 'rgba(34,197,94,0.4)', 'fill-outline-color': 'rgba(34,197,94,0.8)' },
  });
  map.addLayer({ id: 'farms-outline', type: 'line', source: 'farms', paint: { 'line-color': '#22c55e', 'line-width': 0.7 } });
  setStatus(`Loaded ${features.length} farm polygons from OSM.`);
}

function setStatus(msg) {
  const el = document.getElementById('status');
  if (el) el.textContent = msg;
}
