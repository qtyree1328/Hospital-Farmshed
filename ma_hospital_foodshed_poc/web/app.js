// Global state
let currentState = null;
let allStatesMode = false;
let loadedStates = [];
let layerOrder = ['scale', 'diversity', 'quality', 'accessibility', 'combinedFarmshed', 'population', 'hospitals', 'allFarmPoints', 'organicRegenPoints', 'csaMarketPoints'];
let nonHospitalHoverEnabled = false;
let farmPopup = null;
let farmshedPopup = null;
let popPopup = null;

// Normalization mode: 'national' or 'state'
// National mode uses fixed caps for cross-state comparison
// State mode normalizes within each state's data range
let normalizationMode = 'national';

// Track active legends
let activeLegends = new Set();

// Lazy loading: track which layers have been loaded
// Polygon layers are mutually exclusive (only one visible at a time)
let loadedLayers = new Set(['combinedFarmshed']); // combinedFarmshed loaded by default
let currentPolygonLayer = 'combinedFarmshed'; // Currently visible polygon layer
let isLoadingLayer = false; // Prevent multiple simultaneous loads

// Polygon layers that are mutually exclusive
const polygonLayers = ['scale', 'diversity', 'quality', 'accessibility', 'combinedFarmshed', 'population'];

// Define layer order for determining top layer (bottom to top)
const fillLayerOrder = ['scale', 'diversity', 'quality', 'accessibility', 'combinedFarmshed', 'population'];
const pointLayerOrder = ['organicRegenPoints', 'allFarmPoints', 'csaMarketPoints'];

// Initialize map
const map = new maplibregl.Map({
  container: 'map',
  style: {
    version: 8,
    sources: {
      'satellite': {
        type: 'raster',
        tiles: ['https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}'],
        tileSize: 256,
        attribution: 'Tiles &copy; Esri &mdash; Source: Esri, i-cubed, USDA, USGS, AEX, GeoEye, Getmapping, Aerogrid, IGN, IGP, UPR-EGP, and the GIS User Community'
      }
    },
    layers: [{ id: 'satellite-layer', type: 'raster', source: 'satellite' }]
  },
  center: [-71.0589, 42.3601],
  zoom: 8
});

// Helper function to parse product JSON
function parseProducts(productsData) {
  if (!productsData || productsData === 'none' || productsData === 'Not listed') {
    return 'Not listed';
  }

  try {
    let productsObj;

    // Check if it's already an object (from GeoJSON native format)
    if (typeof productsData === 'object' && productsData !== null) {
      productsObj = productsData;
    }
    // Check if it's a JSON string
    else if (typeof productsData === 'string' && productsData.trim().startsWith('{')) {
      productsObj = JSON.parse(productsData);
    }
    else {
      // Return string as-is (comma-separated list or other format)
      return productsData;
    }

    const categoryLines = [];

    // Format each category with its products
    for (const category in productsObj) {
      if (Array.isArray(productsObj[category]) && productsObj[category].length > 0) {
        // Capitalize first letter of category and replace underscores with spaces
        const capitalizedCategory = category.replace(/_/g, ' ').replace(/\b\w/g, l => l.toUpperCase());
        categoryLines.push(`<strong>${capitalizedCategory}:</strong> ${productsObj[category].join(', ')}`);
      }
    }

    // Return categories separated by line breaks
    if (categoryLines.length > 0) {
      return categoryLines.join('<br/>');
    }
  } catch (e) {
    // If parsing fails, return as-is
  }

  return typeof productsData === 'string' ? productsData : 'Not listed';
}

// Add legend management functions
function addLegend(type) {
  if (!type) return;
  if (type === 'hospitals') {
    renderHospitalLegend(true);
    return;
  }
  activeLegends.add(type);
  renderAllLegends();
}

function removeLegend(type) {
  if (type === 'hospitals') {
    renderHospitalLegend(false);
    return;
  }
  activeLegends.delete(type);
  renderAllLegends();
}

function renderAllLegends() {
  const legendContainer = document.getElementById('legend');
  legendContainer.innerHTML = '';

  if (activeLegends.size === 0) {
    legendContainer.style.display = 'none';
    return;
  }

  legendContainer.style.display = 'flex';

  // Find the topmost visible fill layer
  let topFillLayer = null;
  for (let i = fillLayerOrder.length - 1; i >= 0; i--) {
    const layer = fillLayerOrder[i];
    if (activeLegends.has(layer)) {
      topFillLayer = layer;
      break;
    }
  }

  // Render only the top fill layer legend
  let renderedCount = 0;
  if (topFillLayer) {
    const legendDiv = createHorizontalLegend(topFillLayer);
    if (legendDiv) {
      legendContainer.appendChild(legendDiv);
      renderedCount += 1;
    }
  }

  // Also render point layer legends (they stack)
  pointLayerOrder.forEach(type => {
    if (activeLegends.has(type)) {
      const legendDiv = createHorizontalLegend(type);
      if (legendDiv) {
        legendContainer.appendChild(legendDiv);
        renderedCount += 1;
      }
    }
  });

  // Hide the legend container if no legends were rendered
  if (renderedCount === 0) {
    legendContainer.style.display = 'none';
  }
}

function renderHospitalLegend(show = true) {
  const container = document.getElementById('hospital-legend');
  if (!container) return;

  container.innerHTML = '';

  if (!show) {
    const note = document.createElement('div');
    note.className = 'legend-note';
    note.textContent = 'Hospitals layer hidden.';
    container.appendChild(note);
    drawSizePlot(false);
    return;
  }

  const title = document.createElement('div');
  title.className = 'legend-note';
  title.textContent = 'Circle size & color scale by farmshed score';
  container.appendChild(title);

  const stops = [
    { value: 0, color: '#d73027', radius: 6 },
    { value: 25, color: '#fc8d59', radius: 8 },
    { value: 50, color: '#fee08b', radius: 10 },
    { value: 75, color: '#91cf60', radius: 12 },
    { value: 100, color: '#1a9850', radius: 14 }
  ];

  stops.forEach(stop => {
    const row = document.createElement('div');
    row.className = 'legend-row hospital-row';

    const ball = document.createElement('div');
    const diameter = stop.radius * 2;
    ball.className = 'legend-ball';
    ball.style.width = `${diameter}px`;
    ball.style.height = `${diameter}px`;
    ball.style.backgroundColor = stop.color;

    const label = document.createElement('span');
    label.textContent = `${stop.value}`;

    row.appendChild(ball);
    row.appendChild(label);
    container.appendChild(row);
  });

  // Draw the size plot
  drawSizePlot(true);
}

// Size plot state
let sizeStops = [
  { value: 0, color: '#d73027', radius: 6 },
  { value: 25, color: '#fc8d59', radius: 8 },
  { value: 50, color: '#fee08b', radius: 10 },
  { value: 75, color: '#91cf60', radius: 12 },
  { value: 100, color: '#1a9850', radius: 14 }
];
let draggingStop = null;
const PLOT_PADDING = 10;
const MAX_RADIUS = 30;

function drawSizePlot(show = true) {
  const canvas = document.getElementById('size-plot');
  if (!canvas) return;

  const ctx = canvas.getContext('2d');
  const width = canvas.width;
  const height = canvas.height;

  // Clear canvas
  ctx.clearRect(0, 0, width, height);

  if (!show) {
    ctx.fillStyle = '#f5f5f5';
    ctx.fillRect(0, 0, width, height);
    return;
  }

  const plotWidth = width - PLOT_PADDING * 2;
  const plotHeight = height - PLOT_PADDING * 2;

  // Draw subtle baseline at bottom
  ctx.strokeStyle = '#e8e8e8';
  ctx.lineWidth = 1;
  ctx.beginPath();
  ctx.moveTo(PLOT_PADDING, height - PLOT_PADDING);
  ctx.lineTo(width - PLOT_PADDING, height - PLOT_PADDING);
  ctx.stroke();

  // Draw connecting curve
  ctx.beginPath();
  ctx.strokeStyle = 'rgba(0,0,0,0.12)';
  ctx.lineWidth = 2;
  sizeStops.forEach((stop, i) => {
    const x = PLOT_PADDING + (stop.value / 100) * plotWidth;
    const y = height - PLOT_PADDING - (stop.radius / MAX_RADIUS) * plotHeight;
    if (i === 0) {
      ctx.moveTo(x, y);
    } else {
      ctx.lineTo(x, y);
    }
  });
  ctx.stroke();

  // Draw circles
  sizeStops.forEach(stop => {
    const x = PLOT_PADDING + (stop.value / 100) * plotWidth;
    const y = height - PLOT_PADDING - (stop.radius / MAX_RADIUS) * plotHeight;
    const displayRadius = Math.max(6, stop.radius * 0.7);

    // Shadow
    ctx.beginPath();
    ctx.arc(x, y + 1, displayRadius, 0, Math.PI * 2);
    ctx.fillStyle = 'rgba(0,0,0,0.15)';
    ctx.fill();

    // Circle
    ctx.beginPath();
    ctx.arc(x, y, displayRadius, 0, Math.PI * 2);
    ctx.fillStyle = stop.color;
    ctx.fill();
    ctx.strokeStyle = '#fff';
    ctx.lineWidth = 2;
    ctx.stroke();
  });
}

function setupSizePlotInteraction() {
  const canvas = document.getElementById('size-plot');
  if (!canvas) return;

  canvas.addEventListener('mousedown', (e) => {
    const rect = canvas.getBoundingClientRect();
    const scaleX = canvas.width / rect.width;
    const scaleY = canvas.height / rect.height;
    const mouseX = (e.clientX - rect.left) * scaleX;
    const mouseY = (e.clientY - rect.top) * scaleY;
    const plotWidth = canvas.width - PLOT_PADDING * 2;
    const plotHeight = canvas.height - PLOT_PADDING * 2;

    // Find if clicking on a circle
    for (let i = 0; i < sizeStops.length; i++) {
      const stop = sizeStops[i];
      const x = PLOT_PADDING + (stop.value / 100) * plotWidth;
      const y = canvas.height - PLOT_PADDING - (stop.radius / MAX_RADIUS) * plotHeight;
      const displayRadius = Math.max(6, stop.radius * 0.7);
      const dist = Math.sqrt((mouseX - x) ** 2 + (mouseY - y) ** 2);

      if (dist <= displayRadius + 5) {
        draggingStop = i;
        canvas.style.cursor = 'grabbing';
        break;
      }
    }
  });

  canvas.addEventListener('mousemove', (e) => {
    const rect = canvas.getBoundingClientRect();
    const scaleX = canvas.width / rect.width;
    const scaleY = canvas.height / rect.height;
    const mouseX = (e.clientX - rect.left) * scaleX;
    const mouseY = (e.clientY - rect.top) * scaleY;
    const plotWidth = canvas.width - PLOT_PADDING * 2;
    const plotHeight = canvas.height - PLOT_PADDING * 2;

    if (draggingStop !== null) {
      // Calculate new radius from mouse Y position (vertical = size)
      const normalizedY = (canvas.height - PLOT_PADDING - mouseY) / plotHeight;
      const newRadius = Math.max(4, Math.min(MAX_RADIUS, normalizedY * MAX_RADIUS));
      sizeStops[draggingStop].radius = Math.round(newRadius);

      // Calculate new value from mouse X position (horizontal = value/color position)
      // First and last stops are fixed at 0 and 100
      if (draggingStop > 0 && draggingStop < sizeStops.length - 1) {
        const normalizedX = (mouseX - PLOT_PADDING) / plotWidth;
        const newValue = Math.round(Math.max(1, Math.min(99, normalizedX * 100)));

        // Ensure stops don't cross each other
        const minValue = sizeStops[draggingStop - 1].value + 1;
        const maxValue = sizeStops[draggingStop + 1].value - 1;
        sizeStops[draggingStop].value = Math.max(minValue, Math.min(maxValue, newValue));
      }

      drawSizePlot(true);
      // Get current parameter from dropdown
      const paramSelect = document.getElementById('hospital-parameter');
      const currentParam = paramSelect ? paramSelect.value : 'farmshed_score';
      updateHospitalSymbology(currentParam);
    } else {
      // Check for hover
      let hovering = false;
      for (const stop of sizeStops) {
        const x = PLOT_PADDING + (stop.value / 100) * plotWidth;
        const y = canvas.height - PLOT_PADDING - (stop.radius / MAX_RADIUS) * plotHeight;
        const displayRadius = Math.max(6, stop.radius * 0.7);
        const dist = Math.sqrt((mouseX - x) ** 2 + (mouseY - y) ** 2);
        if (dist <= displayRadius + 5) {
          hovering = true;
          break;
        }
      }
      canvas.style.cursor = hovering ? 'grab' : 'default';
    }
  });

  canvas.addEventListener('mouseup', () => {
    draggingStop = null;
    canvas.style.cursor = 'default';
  });

  canvas.addEventListener('mouseleave', () => {
    draggingStop = null;
    canvas.style.cursor = 'default';
  });
}

// Get the appropriate field name based on normalization mode
function getNormalizedField(baseField) {
  // Map base field names to their normalized versions
  const fieldMap = {
    'farmshed_score': normalizationMode === 'national' ? 'farmshed_score_national' : 'farmshed_score',
    'scale_normalized': normalizationMode === 'national' ? 'scale_normalized_national' : 'scale_normalized',
    'diversity_normalized': normalizationMode === 'national' ? 'diversity_normalized_national' : 'diversity_normalized',
    'quality_normalized': normalizationMode === 'national' ? 'quality_normalized_national' : 'quality_normalized',
    'accessibility_normalized': normalizationMode === 'national' ? 'accessibility_normalized_national' : 'accessibility_normalized',
    // Hospital scores
    'scale_score': normalizationMode === 'national' ? 'scale_score_national' : 'scale_score',
    'diversity_score': normalizationMode === 'national' ? 'diversity_score_national' : 'diversity_score',
    'quality_score': normalizationMode === 'national' ? 'quality_score_national' : 'quality_score',
    'accessibility_score': normalizationMode === 'national' ? 'accessibility_score_national' : 'accessibility_score'
  };
  return fieldMap[baseField] || baseField;
}

// Set normalization mode and update all layer paint properties
function setNormalizationMode(mode) {
  normalizationMode = mode;

  // Update UI buttons
  const nationalBtn = document.getElementById('norm-national');
  const stateBtn = document.getElementById('norm-state');
  const description = document.getElementById('norm-description');

  if (nationalBtn && stateBtn) {
    nationalBtn.classList.toggle('active', mode === 'national');
    stateBtn.classList.toggle('active', mode === 'state');
  }

  if (description) {
    description.textContent = mode === 'national'
      ? 'National: Compare across all states'
      : 'State: Normalized within selected state';
  }

  // Update combinedFarmshed layer
  if (map.getLayer('combinedFarmshed')) {
    const scoreField = getNormalizedField('farmshed_score');
    map.setPaintProperty('combinedFarmshed', 'fill-color', [
      'interpolate', ['linear'], ['get', scoreField],
      0, '#d73027',
      10, '#f46d43',
      20, '#fdae61',
      35, '#fee08b',
      50, '#ffffbf',
      65, '#d9ef8b',
      80, '#a6d96a',
      90, '#66bd63',
      100, '#1a9850'
    ]);
  }

  // Update dimension layers
  const dimensionLayers = [
    { id: 'scale', field: 'scale_normalized', colors: ['#f7fbff', '#deebf7', '#c6dbef', '#9ecae1', '#6baed6', '#4292c6', '#2171b5', '#08519c', '#08306b'] },
    { id: 'diversity', field: 'diversity_normalized', colors: ['#fff7ec', '#fee8c8', '#fdd49e', '#fdbb84', '#fc8d59', '#ef6548', '#d7301f', '#b30000', '#7f0000'] },
    { id: 'quality', field: 'quality_normalized', colors: ['#f7fcf5', '#e5f5e0', '#c7e9c0', '#a1d99b', '#74c476', '#41ab5d', '#238b45', '#006d2c', '#00441b'] },
    { id: 'accessibility', field: 'accessibility_normalized', colors: ['#fcfbfd', '#efedf5', '#dadaeb', '#bcbddc', '#9e9ac8', '#807dba', '#6a51a3', '#54278f', '#3f007d'] }
  ];

  dimensionLayers.forEach(layer => {
    if (map.getLayer(layer.id)) {
      const fieldName = getNormalizedField(layer.field);
      map.setPaintProperty(layer.id, 'fill-color', [
        'interpolate', ['linear'], ['get', fieldName],
        0, layer.colors[0],
        5, layer.colors[1],
        10, layer.colors[2],
        20, layer.colors[3],
        30, layer.colors[4],
        40, layer.colors[5],
        60, layer.colors[6],
        80, layer.colors[7],
        100, layer.colors[8]
      ]);
    }
  });

  // Update hospital symbology with current parameter
  const hospitalParamSelect = document.getElementById('hospital-parameter');
  if (hospitalParamSelect) {
    updateHospitalSymbology(hospitalParamSelect.value);
  }

  console.log(`Normalization mode set to: ${mode}`);
}

function updateHospitalSymbology(paramName = 'farmshed_score') {
  if (!map.getLayer('hospitals')) return;

  // For CMS rating, use a 1-5 scale; for others use 0-100
  const isRating = paramName === 'rating';

  // Get the appropriate field name based on normalization mode (except for rating)
  const actualField = isRating ? paramName : getNormalizedField(paramName);

  // Get the property expression
  const propExpr = isRating
    ? ['to-number', ['coalesce', ['get', actualField], 0]]
    : ['coalesce', ['get', actualField], 0];

  // Update circle radius
  if (isRating) {
    map.setPaintProperty('hospitals', 'circle-radius', [
      'interpolate', ['linear'], propExpr,
      1, 6,
      3, 10,
      5, 16
    ]);
  } else {
    map.setPaintProperty('hospitals', 'circle-radius', [
      'interpolate', ['linear'], propExpr,
      sizeStops[0].value, sizeStops[0].radius,
      sizeStops[1].value, sizeStops[1].radius,
      sizeStops[2].value, sizeStops[2].radius,
      sizeStops[3].value, sizeStops[3].radius,
      sizeStops[4].value, sizeStops[4].radius
    ]);
  }

  // Update circle color
  if (isRating) {
    map.setPaintProperty('hospitals', 'circle-color', [
      'interpolate', ['linear'], propExpr,
      1, '#d73027',
      2, '#fc8d59',
      3, '#fee08b',
      4, '#91cf60',
      5, '#1a9850'
    ]);
  } else {
    map.setPaintProperty('hospitals', 'circle-color', [
      'interpolate', ['linear'], propExpr,
      sizeStops[0].value, sizeStops[0].color,
      sizeStops[1].value, sizeStops[1].color,
      sizeStops[2].value, sizeStops[2].color,
      sizeStops[3].value, sizeStops[3].color,
      sizeStops[4].value, sizeStops[4].color
    ]);
  }
}

function createHorizontalLegend(type) {
  const legendDiv = document.createElement('div');
  legendDiv.className = 'legend-bar';

  let title = '';
  let items = [];

  if (type === 'scale') {
    title = 'Scale';
    items = [
      { color: '#f7fbff', label: '0' },
      { color: '#deebf7', label: '5' },
      { color: '#c6dbef', label: '10' },
      { color: '#9ecae1', label: '20' },
      { color: '#6baed6', label: '30' },
      { color: '#4292c6', label: '40' },
      { color: '#2171b5', label: '60' },
      { color: '#08519c', label: '80' },
      { color: '#08306b', label: '100' }
    ];
  } else if (type === 'diversity') {
    title = 'Diversity';
    items = [
      { color: '#fff7ec', label: '0' },
      { color: '#fee8c8', label: '5' },
      { color: '#fdd49e', label: '10' },
      { color: '#fdbb84', label: '20' },
      { color: '#fc8d59', label: '30' },
      { color: '#ef6548', label: '40' },
      { color: '#d7301f', label: '60' },
      { color: '#b30000', label: '80' },
      { color: '#7f0000', label: '100' }
    ];
  } else if (type === 'quality') {
    title = 'Quality';
    items = [
      { color: '#f7fcf5', label: '0' },
      { color: '#e5f5e0', label: '5' },
      { color: '#c7e9c0', label: '10' },
      { color: '#a1d99b', label: '20' },
      { color: '#74c476', label: '30' },
      { color: '#41ab5d', label: '40' },
      { color: '#238b45', label: '60' },
      { color: '#006d2c', label: '80' },
      { color: '#00441b', label: '100' }
    ];
  } else if (type === 'accessibility') {
    title = 'Accessibility';
    items = [
      { color: '#fcfbfd', label: '0' },
      { color: '#efedf5', label: '5' },
      { color: '#dadaeb', label: '10' },
      { color: '#bcbddc', label: '20' },
      { color: '#9e9ac8', label: '30' },
      { color: '#807dba', label: '40' },
      { color: '#6a51a3', label: '60' },
      { color: '#54278f', label: '80' },
      { color: '#3f007d', label: '100' }
    ];
  } else if (type === 'combinedFarmshed') {
    title = 'Combined Farmshed';
    // Multi-color diverging scheme: red -> yellow -> green
    items = [
      { color: '#d73027', label: '0' },
      { color: '#f46d43', label: '10' },
      { color: '#fdae61', label: '20' },
      { color: '#fee08b', label: '35' },
      { color: '#ffffbf', label: '50' },
      { color: '#d9ef8b', label: '65' },
      { color: '#a6d96a', label: '80' },
      { color: '#66bd63', label: '90' },
      { color: '#1a9850', label: '100' }
    ];
  } else if (type === 'population') {
    title = 'Population Density (per km²)';
    items = [
      { color: '#fff5eb', label: '<500' },
      { color: '#fee6ce', label: '500' },
      { color: '#fdd0a2', label: '1K' },
      { color: '#fdae6b', label: '2K' },
      { color: '#fd8d3c', label: '4K' },
      { color: '#e6550d', label: '8K' },
      { color: '#a63603', label: '12K+' }
    ];
  } else if (type === 'hospitals') {
    title = 'Hospitals (Farmshed Score)';
    items = [
      { color: '#d73027', label: '0' },
      { color: '#fc8d59', label: '25' },
      { color: '#fee08b', label: '50' },
      { color: '#91cf60', label: '75' },
      { color: '#1a9850', label: '100' }
    ];
  } else if (type === 'csaMarketPoints') {
    title = 'CSA / Farmers Markets';
    items = [
      { color: '#e6550d', label: 'CSA' },
      { color: '#3182bd', label: 'Market' }
    ];
  } else if (type === 'organicRegenPoints') {
    title = 'Organic / Regenerative';
    items = [
      { color: '#2166ac', label: 'Organic' },
      { color: '#1b7837', label: 'Regen' }
    ];
  } else if (type === 'allFarmPoints') {
    title = 'All Farms (by product count)';
    items = [
      { color: '#edf8fb', label: '0' },
      { color: '#b2e2e2', label: '3' },
      { color: '#66c2a4', label: '6' },
      { color: '#2ca25f', label: '10' },
      { color: '#006d2c', label: '20+' }
    ];
  } else {
    return null;
  }

  // Create title
  const titleSpan = document.createElement('span');
  titleSpan.className = 'legend-title';
  titleSpan.textContent = title + ': ';
  legendDiv.appendChild(titleSpan);

  // Create color bar container
  const colorBar = document.createElement('div');
  colorBar.className = 'legend-color-bar';

  // Add color segments
  items.forEach((item, index) => {
    const segment = document.createElement('div');
    segment.className = 'legend-segment';
    segment.style.backgroundColor = item.color;
    segment.style.flex = '1';

    if (index === 0 || index === items.length - 1) {
      segment.title = item.label;
    }

    colorBar.appendChild(segment);
  });

  legendDiv.appendChild(colorBar);

  // Add min/max labels
  const labelsDiv = document.createElement('div');
  labelsDiv.className = 'legend-labels';
  labelsDiv.innerHTML = `<span>${items[0].label}</span><span>${items[items.length - 1].label}</span>`;
  legendDiv.appendChild(labelsDiv);

  return legendDiv;
}

// Store available states globally for "All States" feature
let availableStates = [];

async function initializeApp() {
  const stateSelect = document.getElementById('state-select');

  // Set up normalization toggle event listeners
  const nationalBtn = document.getElementById('norm-national');
  const stateBtn = document.getElementById('norm-state');

  if (nationalBtn) {
    nationalBtn.addEventListener('click', () => setNormalizationMode('national'));
  }
  if (stateBtn) {
    stateBtn.addEventListener('click', () => setNormalizationMode('state'));
  }

  // Check if states.json exists
  try {
    const response = await fetch('data_out/states.json');
    const statesData = await response.json();
    availableStates = statesData.states;

    stateSelect.innerHTML = '<option value="">Select a state...</option>';

    // Add "All States" option first
    const allOption = document.createElement('option');
    allOption.value = 'all';
    allOption.textContent = 'All States';
    stateSelect.appendChild(allOption);

    // Add individual states
    statesData.states.forEach(s => {
      const option = document.createElement('option');
      option.value = s.name;
      option.textContent = s.display_name;
      stateSelect.appendChild(option);
    });

    // Auto-load Massachusetts on page load (All States is too large ~1.6GB)
    stateSelect.value = 'massachusetts';
    setNormalizationMode('state');
    await loadState('massachusetts');

  } catch (e) {
    // Fallback: single-state mode (massachusetts)
    stateSelect.innerHTML = '<option value="">Select a state...</option><option value="massachusetts">Massachusetts</option>';
  }

  stateSelect.addEventListener('change', async (e) => {
    if (e.target.value) {
      // When selecting a specific state, default to state normalization
      // When selecting "All States", default to national normalization
      const defaultMode = e.target.value === 'all' ? 'national' : 'state';
      setNormalizationMode(defaultMode);
      await loadState(e.target.value);
    }
  });
}

// Helper to merge multiple GeoJSON FeatureCollections
function mergeGeoJSON(collections) {
  const merged = {
    type: 'FeatureCollection',
    features: []
  };
  for (const fc of collections) {
    if (fc && fc.features) {
      merged.features = merged.features.concat(fc.features);
    }
  }
  return merged;
}

// Helper to fetch GeoJSON from multiple states and merge
async function fetchAndMergeStates(filename) {
  const collections = [];
  for (const state of availableStates) {
    try {
      const resp = await fetch(`data_out/${state.name}/${filename}`);
      if (resp.ok) {
        collections.push(await resp.json());
      }
    } catch (e) {
      console.warn(`Failed to load ${filename} for ${state.name}`);
    }
  }
  return mergeGeoJSON(collections);
}

async function loadState(stateName) {
  currentState = stateName;

  try {
    let hospitalsData, combinedData, popData, farmsData;
    let scaleData, diversityData, qualityData, accessibilityData;

    if (stateName === 'all') {
      // Load and merge data from all available states
      // Skip dimension layers (scale, diversity, quality, accessibility, population)
      // to avoid browser memory crash (~1.6GB total)
      console.log('Loading all states (hospitals + farmshed only)...');
      allStatesMode = true;

      hospitalsData = await fetchAndMergeStates('hospitals_with_farmshed.geojson');
      combinedData = await fetchAndMergeStates('farmshed_combined.geojson');
      farmsData = await fetchAndMergeStates('farm_points_unified.geojson');

      // Set these to null - dimension layers disabled in All States mode
      popData = null;
      scaleData = null;
      diversityData = null;
      qualityData = null;
      accessibilityData = null;

    } else {
      // Single state mode - only load essential data upfront
      // Other layers loaded on-demand when user toggles them
      allStatesMode = false;
      const basePath = `data_out/${stateName}`;

      const hospitalsResp = await fetch(`${basePath}/hospitals_with_farmshed.geojson`);
      if (!hospitalsResp.ok) throw new Error('Hospitals not found');
      hospitalsData = await hospitalsResp.json();

      const combinedResp = await fetch(`${basePath}/farmshed_combined.geojson`);
      combinedData = await combinedResp.json();

      const farmsResp = await fetch(`${basePath}/farm_points_unified.geojson`);
      farmsData = await farmsResp.json();

      // Set dimension layers to null - load on demand
      popData = null;
      scaleData = null;
      diversityData = null;
      qualityData = null;
      accessibilityData = null;
    }

    // Reset loaded layers tracking for new state
    loadedLayers.clear();
    loadedLayers.add('combinedFarmshed'); // combinedFarmshed is always loaded
    currentPolygonLayer = 'combinedFarmshed';

    // Clear legends for polygon layers and reset checkboxes
    polygonLayers.forEach(layer => {
      activeLegends.delete(layer);
      const checkbox = document.getElementById(getCheckboxId(layer));
      if (checkbox) checkbox.checked = (layer === 'combinedFarmshed');
    });
    // Add back combinedFarmshed legend
    activeLegends.add('combinedFarmshed');

    if (map.getSource('hospitals')) {
      map.getSource('hospitals').setData(hospitalsData);
    } else {
      map.addSource('hospitals', { type: 'geojson', data: hospitalsData });
    }

    // Load combined farmshed
    const farmshedScoreField = getNormalizedField('farmshed_score');

    if (map.getSource('combinedFarmshed')) {
      map.getSource('combinedFarmshed').setData(combinedData);
      // Update paint property with current normalization mode
      map.setPaintProperty('combinedFarmshed', 'fill-color', [
        'interpolate', ['linear'], ['get', farmshedScoreField],
        0, '#d73027',
        10, '#f46d43',
        20, '#fdae61',
        35, '#fee08b',
        50, '#ffffbf',
        65, '#d9ef8b',
        80, '#a6d96a',
        90, '#66bd63',
        100, '#1a9850'
      ]);
    } else {
      map.addSource('combinedFarmshed', { type: 'geojson', data: combinedData });

      map.addLayer({
        id: 'combinedFarmshed',
        type: 'fill',
        source: 'combinedFarmshed',
        layout: { visibility: 'visible' },
        paint: {
          'fill-color': [
            'interpolate', ['linear'], ['get', farmshedScoreField],
            0, '#d73027',
            10, '#f46d43',
            20, '#fdae61',
            35, '#fee08b',
            50, '#ffffbf',
            65, '#d9ef8b',
            80, '#a6d96a',
            90, '#66bd63',
            100, '#1a9850'
          ],
          'fill-opacity': 1.0
        }
      });
    }

    // Set combined farmshed as visible and add legend
    if (map.getLayer('combinedFarmshed')) {
      map.setLayoutProperty('combinedFarmshed', 'visibility', 'visible');
      document.getElementById('toggle-combined-farmshed').checked = true;
      addLegend('combinedFarmshed');
    }

    // Load scale, diversity, quality, accessibility layers using pre-loaded data
    loadDimensionLayerWithData('scale', scaleData, 'scale_normalized',
      ['#f7fbff', '#deebf7', '#c6dbef', '#9ecae1', '#6baed6', '#4292c6', '#2171b5', '#08519c', '#08306b']);

    loadDimensionLayerWithData('diversity', diversityData, 'diversity_normalized',
      ['#fff7ec', '#fee8c8', '#fdd49e', '#fdbb84', '#fc8d59', '#ef6548', '#d7301f', '#b30000', '#7f0000']);

    loadDimensionLayerWithData('quality', qualityData, 'quality_normalized',
      ['#f7fcf5', '#e5f5e0', '#c7e9c0', '#a1d99b', '#74c476', '#41ab5d', '#238b45', '#006d2c', '#00441b']);

    loadDimensionLayerWithData('accessibility', accessibilityData, 'accessibility_normalized',
      ['#fcfbfd', '#efedf5', '#dadaeb', '#bcbddc', '#9e9ac8', '#807dba', '#6a51a3', '#54278f', '#3f007d']);

    // Load population (skip in All States mode)
    if (popData) {
      if (map.getSource('population')) {
        map.getSource('population').setData(popData);
      } else {
        map.addSource('population', { type: 'geojson', data: popData });

        map.addLayer({
          id: 'population',
          type: 'fill',
          source: 'population',
          layout: { visibility: 'none' },
          paint: {
            'fill-color': [
              'step', ['get', 'pop_density'],
              '#fff5eb', 500,
              '#fee6ce', 1000,
              '#fdd0a2', 2000,
              '#fdae6b', 4000,
              '#fd8d3c', 8000,
              '#e6550d', 12000,
              '#a63603'
            ],
            'fill-opacity': 1.0
          }
        });
      }
    }

    // Load farm points
    if (map.getSource('farmPoints')) {
      map.getSource('farmPoints').setData(farmsData);
    } else {
      map.addSource('farmPoints', { type: 'geojson', data: farmsData });

      // Organic / regenerative points (default hidden)
      map.addLayer({
        id: 'organicRegenPoints',
        type: 'circle',
        source: 'farmPoints',
        layout: { visibility: 'none' },
        paint: {
          'circle-radius': 4,
          'circle-color': [
            'case',
            ['get', 'is_organic'], '#2166ac',
            ['get', 'is_regenerative'], '#1b7837',
            '#999999'
          ],
          'circle-opacity': 1.0,
          'circle-stroke-width': 1,
          'circle-stroke-color': '#ffffff'
        },
        filter: ['any', ['==', ['get', 'is_organic'], true], ['==', ['get', 'is_regenerative'], true]]
      });

      // All farm points (default hidden) - sized/colored by product count
      map.addLayer({
        id: 'allFarmPoints',
        type: 'circle',
        source: 'farmPoints',
        layout: { visibility: 'none' },
        paint: {
          'circle-radius': [
            'interpolate', ['linear'], ['coalesce', ['get', 'products_flat_count'], 1],
            0, 3,
            3, 5,
            6, 8,
            10, 10,
            20, 14
          ],
          'circle-color': [
            'interpolate', ['linear'], ['coalesce', ['get', 'products_flat_count'], 0],
            0, '#edf8fb',
            3, '#b2e2e2',
            6, '#66c2a4',
            10, '#2ca25f',
            20, '#006d2c'
          ],
          'circle-opacity': 1.0,
          'circle-stroke-width': 1,
          'circle-stroke-color': '#ffffff'
        }
      });

      // CSA / Farmers Market points (default hidden) - sized by product count, colored by type
      map.addLayer({
        id: 'csaMarketPoints',
        type: 'circle',
        source: 'farmPoints',
        layout: { visibility: 'none' },
        paint: {
          'circle-radius': [
            'interpolate', ['linear'], ['coalesce', ['get', 'products_flat_count'], 1],
            0, 3,
            5, 5,
            15, 7,
            30, 10
          ],
          'circle-color': [
            'case',
            ['get', 'is_csa'], '#e6550d',
            ['get', 'is_farmers_market'], '#3182bd',
            '#9e9ac8'
          ],
          'circle-opacity': 1.0,
          'circle-stroke-width': 1.5,
          'circle-stroke-color': '#ffffff'
        },
        filter: ['any', ['==', ['get', 'is_csa'], true], ['==', ['get', 'is_farmers_market'], true]]
      });
    }

    // Add hospitals layer (DEFAULT VISIBLE)
    const hospitalScoreField = getNormalizedField('farmshed_score');

    if (!map.getLayer('hospitals')) {
      map.addLayer({
        id: 'hospitals',
        type: 'circle',
        source: 'hospitals',
        layout: { visibility: 'visible' },
        paint: {
          'circle-radius': [
            'interpolate', ['linear'], ['coalesce', ['get', hospitalScoreField], 0],
            0, 6,
            25, 8,
            50, 10,
            75, 12,
            100, 14
          ],
          'circle-color': [
            'interpolate', ['linear'], ['coalesce', ['get', hospitalScoreField], 0],
            0, '#d73027',
            25, '#fc8d59',
            50, '#fee08b',
            75, '#91cf60',
            100, '#1a9850'
          ],
          'circle-opacity': 1.0,
          'circle-stroke-width': 2,
          'circle-stroke-color': '#ffffff'
        }
      });
    } else {
      // Update hospital paint properties with current normalization mode
      updateHospitalSymbology('farmshed_score');
    }

    // Show hospital legend by default
    renderHospitalLegend(true);

    // Zoom to state bounds
    const bounds = turf.bbox(hospitalsData);
    map.fitBounds(bounds, { padding: 50 });

    setupEventListeners();

  } catch (error) {
    console.error('Error loading state:', error);
  }
}

// Loading spinner helpers
function showLoadingSpinner(message = 'Loading layer...') {
  const overlay = document.getElementById('loading-overlay');
  const text = overlay.querySelector('.loading-text');
  if (text) text.textContent = message;
  overlay.classList.remove('hidden');
}

function hideLoadingSpinner() {
  const overlay = document.getElementById('loading-overlay');
  overlay.classList.add('hidden');
}

// Helper to get checkbox ID from layer ID
function getCheckboxId(layerId) {
  const layerToCheckbox = {
    'scale': 'toggle-scale',
    'diversity': 'toggle-diversity',
    'quality': 'toggle-quality',
    'accessibility': 'toggle-accessibility',
    'combinedFarmshed': 'toggle-combined-farmshed',
    'population': 'toggle-population'
  };
  return layerToCheckbox[layerId] || `toggle-${layerId}`;
}

// Lazy load a polygon layer with mutual exclusion
async function lazyLoadPolygonLayer(layerId, checkbox) {
  if (isLoadingLayer) {
    // Prevent double-loading, revert checkbox
    checkbox.checked = false;
    return;
  }

  // Hide current polygon layer first
  if (currentPolygonLayer && currentPolygonLayer !== layerId) {
    const prevCheckbox = document.getElementById(getCheckboxId(currentPolygonLayer));
    if (prevCheckbox) prevCheckbox.checked = false;
    if (map.getLayer(currentPolygonLayer)) {
      map.setLayoutProperty(currentPolygonLayer, 'visibility', 'none');
    }
    // Remove legend for previous layer
    if (activeLegends.has(currentPolygonLayer)) {
      activeLegends.delete(currentPolygonLayer);
    }
  }

  // If already loaded, just show it
  if (loadedLayers.has(layerId)) {
    map.setLayoutProperty(layerId, 'visibility', 'visible');
    currentPolygonLayer = layerId;
    activeLegends.add(layerId);
    renderAllLegends();
    return;
  }

  // Need to load the layer
  isLoadingLayer = true;
  showLoadingSpinner(`Loading ${layerId}...`);

  try {
    let data;

    if (allStatesMode) {
      // Load and merge from all states
      data = await fetchAndMergeStates(`blockgroup_${layerId}.geojson`);
    } else {
      // Load from single state
      const basePath = `data_out/${currentState}`;
      const resp = await fetch(`${basePath}/blockgroup_${layerId}.geojson`);
      if (!resp.ok) throw new Error(`Failed to load ${layerId}`);
      data = await resp.json();
    }

    // Special handling for population layer
    if (layerId === 'population') {
      if (allStatesMode) {
        data = await fetchAndMergeStates('population_density.geojson');
      } else {
        const basePath = `data_out/${currentState}`;
        const resp = await fetch(`${basePath}/population_density.geojson`);
        data = await resp.json();
      }
      loadPopulationLayer(data);
    } else {
      // Get colors for this layer
      const layerConfig = getLayerConfig(layerId);
      loadDimensionLayerWithData(layerId, data, layerConfig.field, layerConfig.colors);
    }

    // Show the layer
    map.setLayoutProperty(layerId, 'visibility', 'visible');
    loadedLayers.add(layerId);
    currentPolygonLayer = layerId;
    activeLegends.add(layerId);
    renderAllLegends();

  } catch (e) {
    console.error(`Failed to load ${layerId}:`, e);
    checkbox.checked = false;
  } finally {
    isLoadingLayer = false;
    hideLoadingSpinner();
  }
}

// Get layer configuration (colors and field)
function getLayerConfig(layerId) {
  const configs = {
    'scale': { field: 'scale_normalized', colors: ['#f7fbff', '#deebf7', '#c6dbef', '#9ecae1', '#6baed6', '#4292c6', '#2171b5', '#08519c', '#08306b'] },
    'diversity': { field: 'diversity_normalized', colors: ['#fff7ec', '#fee8c8', '#fdd49e', '#fdbb84', '#fc8d59', '#ef6548', '#d7301f', '#b30000', '#7f0000'] },
    'quality': { field: 'quality_normalized', colors: ['#f7fcf5', '#e5f5e0', '#c7e9c0', '#a1d99b', '#74c476', '#41ab5d', '#238b45', '#006d2c', '#00441b'] },
    'accessibility': { field: 'accessibility_normalized', colors: ['#fcfbfd', '#efedf5', '#dadaeb', '#bcbddc', '#9e9ac8', '#807dba', '#6a51a3', '#54278f', '#3f007d'] }
  };
  return configs[layerId] || configs['scale'];
}

// Load population layer helper
function loadPopulationLayer(data) {
  if (!data) return;

  if (map.getSource('population')) {
    map.getSource('population').setData(data);
  } else {
    map.addSource('population', { type: 'geojson', data });

    map.addLayer({
      id: 'population',
      type: 'fill',
      source: 'population',
      layout: { visibility: 'none' },
      paint: {
        'fill-color': [
          'step', ['get', 'pop_density'],
          '#fff5eb', 500,
          '#fee6ce', 1000,
          '#fdd0a2', 2000,
          '#fdae6b', 4000,
          '#fd8d3c', 8000,
          '#e6550d', 12000,
          '#a63603'
        ],
        'fill-opacity': 1.0
      }
    });
  }
}

async function loadDimensionLayer(layerId, basePath, scoreField, colors) {
  try {
    const resp = await fetch(`${basePath}/blockgroup_${layerId}.geojson`);
    const data = await resp.json();
    loadDimensionLayerWithData(layerId, data, scoreField, colors);
  } catch (e) {
    console.warn(`Failed to load ${layerId}:`, e);
  }
}

// Version that takes pre-loaded data (used for "All States" mode)
function loadDimensionLayerWithData(layerId, data, scoreField, colors) {
  if (!data || !data.features) return;

  // Get the appropriate field name based on current normalization mode
  const fieldName = getNormalizedField(scoreField);

  if (map.getSource(layerId)) {
    map.getSource(layerId).setData(data);
    // Also update the paint property in case normalization mode changed
    map.setPaintProperty(layerId, 'fill-color', [
      'interpolate', ['linear'], ['get', fieldName],
      0, colors[0],
      5, colors[1],
      10, colors[2],
      20, colors[3],
      30, colors[4],
      40, colors[5],
      60, colors[6],
      80, colors[7],
      100, colors[8]
    ]);
  } else {
    map.addSource(layerId, { type: 'geojson', data });

    map.addLayer({
      id: layerId,
      type: 'fill',
      source: layerId,
      layout: { visibility: 'none' },
      paint: {
        'fill-color': [
          'interpolate', ['linear'], ['get', fieldName],
          0, colors[0],
          5, colors[1],
          10, colors[2],
          20, colors[3],
          30, colors[4],
          40, colors[5],
          60, colors[6],
          80, colors[7],
          100, colors[8]
        ],
        'fill-opacity': 1.0
      }
    });
  }
}

function setupEventListeners() {
  // Remove old listeners by cloning
  const toggleOrganicPoints = document.getElementById('toggle-organic-points');
  if (toggleOrganicPoints) {
    const newToggleOrganic = toggleOrganicPoints.cloneNode(true);
    toggleOrganicPoints.replaceWith(newToggleOrganic);
    document.getElementById('toggle-organic-points').addEventListener('change', (e) => {
      if (map.getLayer('organicRegenPoints')) {
        const vis = e.target.checked ? 'visible' : 'none';
        map.setLayoutProperty('organicRegenPoints', 'visibility', vis);
        if (e.target.checked) {
          addLegend('organicRegenPoints');
        } else {
          removeLegend('organicRegenPoints');
        }
      }
    });
  }

  const toggleAllFarms = document.getElementById('toggle-all-farms');
  if (toggleAllFarms) {
    const newToggleAllFarms = toggleAllFarms.cloneNode(true);
    toggleAllFarms.replaceWith(newToggleAllFarms);
    document.getElementById('toggle-all-farms').addEventListener('change', (e) => {
      if (map.getLayer('allFarmPoints')) {
        const vis = e.target.checked ? 'visible' : 'none';
        map.setLayoutProperty('allFarmPoints', 'visibility', vis);
        if (e.target.checked) {
          addLegend('allFarmPoints');
        } else {
          removeLegend('allFarmPoints');
        }
      }
    });
  }

  const toggleCsaMarkets = document.getElementById('toggle-csa-markets');
  if (toggleCsaMarkets) {
    const newToggleCsaMarkets = toggleCsaMarkets.cloneNode(true);
    toggleCsaMarkets.replaceWith(newToggleCsaMarkets);
    document.getElementById('toggle-csa-markets').addEventListener('change', (e) => {
      if (map.getLayer('csaMarketPoints')) {
        const vis = e.target.checked ? 'visible' : 'none';
        map.setLayoutProperty('csaMarketPoints', 'visibility', vis);
        if (e.target.checked) {
          addLegend('csaMarketPoints');
        } else {
          removeLegend('csaMarketPoints');
        }
      }
    });
  }

  document.getElementById('toggle-hospitals').addEventListener('change', (e) => {
    const vis = e.target.checked ? 'visible' : 'none';
    if (map.getLayer('hospitals')) {
      map.setLayoutProperty('hospitals', 'visibility', vis);
      renderHospitalLegend(e.target.checked);
    }
  });

  // Polygon layer handlers with mutual exclusion and lazy loading
  // Map checkbox IDs to layer IDs
  const polygonCheckboxMap = {
    'toggle-scale': 'scale',
    'toggle-diversity': 'diversity',
    'toggle-quality': 'quality',
    'toggle-accessibility': 'accessibility',
    'toggle-combined-farmshed': 'combinedFarmshed',
    'toggle-population': 'population'
  };

  // Set up lazy loading handlers for all polygon layers
  Object.entries(polygonCheckboxMap).forEach(([checkboxId, layerId]) => {
    const checkbox = document.getElementById(checkboxId);
    if (checkbox) {
      // Clone to remove old listeners
      const newCheckbox = checkbox.cloneNode(true);
      checkbox.replaceWith(newCheckbox);

      document.getElementById(checkboxId).addEventListener('change', async (e) => {
        if (e.target.checked) {
          // Load and show this layer (will hide others due to mutual exclusion)
          await lazyLoadPolygonLayer(layerId, e.target);
        } else {
          // User unchecked - just hide the layer
          if (map.getLayer(layerId)) {
            map.setLayoutProperty(layerId, 'visibility', 'none');
          }
          if (currentPolygonLayer === layerId) {
            currentPolygonLayer = null;
          }
          activeLegends.delete(layerId);
          renderAllLegends();
        }
      });
    }
  });

  // Hospital parameter selector - changes which score is used for coloring
  const hospitalParamSelect = document.getElementById('hospital-parameter');
  if (hospitalParamSelect) {
    hospitalParamSelect.addEventListener('change', (e) => {
      updateHospitalSymbology(e.target.value);
    });
  }

  // Hospital type filter
  const hospitalTypeFilter = document.getElementById('hospital-type-filter');
  if (hospitalTypeFilter) {
    hospitalTypeFilter.addEventListener('change', (e) => {
      if (!map.getLayer('hospitals')) return;
      const filterValue = e.target.value;
      if (filterValue === 'all') {
        map.setFilter('hospitals', null);
      } else {
        map.setFilter('hospitals', ['==', ['get', 'hospital_type'], filterValue]);
      }
    });
  }

  setupPopupHandlers();
}

function setupPopupHandlers() {
  const hospitalPopup = new maplibregl.Popup({
    closeButton: true,
    closeOnClick: false,
    className: 'hospital-popup'
  });

  // Hospital click handler
  map.on('click', 'hospitals', (e) => {
    const props = e.features[0].properties;

    // CMS Hospital Info
    const hospitalType = props.hospital_type || 'Unknown';
    const ownership = props.ownership || 'Unknown';
    const emergency = props.emergency || 'Unknown';
    const rating = props.rating && props.rating !== 'Not Available' ? props.rating + ' / 5' : 'Not Rated';
    const phone = props.phone || '';
    const address = props.address || '';
    const city = props.city || '';
    const state = props.state || '';
    const zipCode = props.zip_code || '';
    const fullAddress = [address, city, state, zipCode].filter(x => x).join(', ');

    // Farmshed Scores
    const scaleScore = props.scale_score ? parseFloat(props.scale_score).toFixed(1) : 'N/A';
    const diversityScore = props.diversity_score ? parseFloat(props.diversity_score).toFixed(1) : 'N/A';
    const qualityScore = props.quality_score ? parseFloat(props.quality_score).toFixed(1) : 'N/A';
    const accessibilityScore = props.accessibility_score ? parseFloat(props.accessibility_score).toFixed(1) : 'N/A';
    const combinedScore = props.farmshed_score ? parseFloat(props.farmshed_score).toFixed(1) : 'N/A';
    const rawProducts = (props.product_list && props.product_list !== 'none')
      ? props.product_list
      : (props.available_products || props.products || props.products_flat || '');
    const products = parseProducts(rawProducts || 'Not listed');
    const productCount = props.unique_products || props.products_flat_count || props.product_count || 0;
    const qualityCount = props.quality_count || 0;
    const organicCount = props.organic_count || 0;
    const regenCount = props.regenerative_count || 0;
    const csaCount = props.csa_count || 0;
    const marketCount = props.farmers_market_count || 0;
    const accessibilityCount = props.accessibility_count || 0;

    hospitalPopup
      .setLngLat(e.lngLat)
      .setHTML(`
        <div style="min-width: 320px; max-width: 420px;">
          <strong style="font-size: 1.15em;">${props.name || 'Hospital'}</strong><br/>
          <span style="font-size: 0.85em; color: #666;">${hospitalType}</span><br/><br/>

          <div style="background: #f0f7ff; padding: 8px; border-radius: 4px; margin-bottom: 10px;">
            <strong>Hospital Information</strong><br/>
            <span style="font-size: 0.9em;">
              ${fullAddress ? `<strong>Address:</strong> ${fullAddress}<br/>` : ''}
              ${phone ? `<strong>Phone:</strong> ${phone}<br/>` : ''}
              <strong>Ownership:</strong> ${ownership}<br/>
              <strong>Emergency Services:</strong> ${emergency}<br/>
              <strong>CMS Quality Rating:</strong> ${rating}
            </span>
          </div>

          <strong>📊 Combined Farmshed Score:</strong> ${combinedScore} / 100<br/><br/>

          <strong>📏 Scale (Acreage):</strong> ${scaleScore} / 100<br/><br/>

          <strong>🥬 Diversity (Products):</strong> ${diversityScore} / 100<br/>
          Unique products: ${productCount}<br/><br/>

          <strong>🌱 Quality (Organic/Regen):</strong> ${qualityScore} / 100<br/>
          Total quality farms: ${qualityCount} (${organicCount} organic, ${regenCount} regenerative)<br/><br/>

          <strong>🚜 Accessibility (CSA/Markets):</strong> ${accessibilityScore} / 100<br/>
          CSAs: ${csaCount} | Markets: ${marketCount} | Total: ${accessibilityCount}<br/><br/>

          <strong>Available Products:</strong><br/>
          <div style="max-height: 150px; overflow-y: auto; font-size: 0.9em; padding: 5px; background: #f9f9f9; border-radius: 3px; word-wrap: break-word;">
            ${products}
          </div>
        </div>
      `)
      .addTo(map);
  });

  map.on('mouseenter', 'hospitals', () => {
    map.getCanvas().style.cursor = 'pointer';
  });

  map.on('mouseleave', 'hospitals', () => {
    map.getCanvas().style.cursor = '';
  });

  // CSA / Farmers Market points click handler
  map.on('click', 'csaMarketPoints', (e) => {
    const props = e.features[0].properties;
    const isCSA = props.is_csa === true || props.is_csa === 'true';
    const isMarket = props.is_farmers_market === true || props.is_farmers_market === 'true';
    const type = isCSA && isMarket ? 'CSA & Farmers Market' : isCSA ? 'CSA' : isMarket ? 'Farmers Market' : 'Farm';
    const products = parseProducts(props.products || props.products_flat || 'Not listed');
    const productCount = props.products_flat_count || props.product_count || 0;

    hospitalPopup
      .setLngLat(e.lngLat)
      .setHTML(`
        <div style="min-width: 250px; max-width: 320px;">
          <strong style="font-size: 1.1em;">${props.name || type}</strong><br/><br/>

          <strong>Type:</strong> ${type}<br/>
          <strong>Product Count:</strong> ${productCount}<br/><br/>

          <strong>Products:</strong><br/>
          <div style="max-height: 120px; overflow-y: auto; font-size: 0.9em; padding: 5px; background: #f9f9f9; border-radius: 3px;">
            ${products}
          </div>
        </div>
      `)
      .addTo(map);
  });

  map.on('mouseenter', 'csaMarketPoints', () => {
    map.getCanvas().style.cursor = 'pointer';
  });

  map.on('mouseleave', 'csaMarketPoints', () => {
    map.getCanvas().style.cursor = '';
  });

  // All farm points click handler
  map.on('click', 'allFarmPoints', (e) => {
    const props = e.features[0].properties;
    const products = parseProducts(props.products || props.products_flat || 'Not listed');
    const productCount = props.products_flat_count || props.product_count || 0;
    const isOrganic = props.is_organic === true || props.is_organic === 'true';
    const isRegen = props.is_regenerative === true || props.is_regenerative === 'true';
    const isCSA = props.is_csa === true || props.is_csa === 'true';
    const isMarket = props.is_farmers_market === true || props.is_farmers_market === 'true';

    let typeLabels = [];
    if (isOrganic) typeLabels.push('Organic');
    if (isRegen) typeLabels.push('Regenerative');
    if (isCSA) typeLabels.push('CSA');
    if (isMarket) typeLabels.push('Farmers Market');
    const typeDisplay = typeLabels.length > 0 ? typeLabels.join(', ') : 'Farm';

    hospitalPopup
      .setLngLat(e.lngLat)
      .setHTML(`
        <div style="min-width: 250px; max-width: 320px;">
          <strong style="font-size: 1.1em;">${props.name || 'Farm'}</strong><br/><br/>

          <strong>Type:</strong> ${typeDisplay}<br/>
          <strong>Product Count:</strong> ${productCount}<br/><br/>

          <strong>Products:</strong><br/>
          <div style="max-height: 120px; overflow-y: auto; font-size: 0.9em; padding: 5px; background: #f9f9f9; border-radius: 3px;">
            ${products}
          </div>
        </div>
      `)
      .addTo(map);
  });

  map.on('mouseenter', 'allFarmPoints', () => {
    map.getCanvas().style.cursor = 'pointer';
  });

  map.on('mouseleave', 'allFarmPoints', () => {
    map.getCanvas().style.cursor = '';
  });
}

function setupHoverToggleButton() {
  const btn = document.getElementById('toggle-hover-button');
  if (!btn) return;

  btn.addEventListener('click', () => {
    nonHospitalHoverEnabled = !nonHospitalHoverEnabled;
    btn.classList.toggle('active');
    btn.setAttribute('aria-pressed', nonHospitalHoverEnabled);
    btn.textContent = nonHospitalHoverEnabled
      ? 'Disable hover on other layers'
      : 'Enable hover on other layers';
  });
}

function setupHospitalControls() {
  // Hospital controls implementation (existing code)
}

// Initialize app on load
map.on('load', () => {
  initializeApp();
  setupHoverToggleButton();
  setupHospitalControls();
  setupSizePlotInteraction();
});
