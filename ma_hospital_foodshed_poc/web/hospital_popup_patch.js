  // Single-state mode - hospitals layer
  map.on('click', 'hospitals', (e) => {
    const props = e.features[0].properties;
    const score = props.farmshed_score ? parseFloat(props.farmshed_score).toFixed(1) : 'N/A';
    const organicScore = props.organic_farmshed_score ? parseFloat(props.organic_farmshed_score).toFixed(1) : 'N/A';
    const combinedScore = props.combined_farmshed_score ? parseFloat(props.combined_farmshed_score).toFixed(1) : 'N/A';
    const products = props.available_products || '';
    const productsDisplay = products ? products.substring(0, 200) + (products.length > 200 ? '...' : '') : 'None';

    hospitalPopup
      .setLngLat(e.lngLat)
      .setHTML(`
        <div style="min-width: 280px; max-width: 350px;">
          <strong style="font-size: 1.1em;">${props.name || 'Hospital'}</strong><br/><br/>

          <strong>🌾 Regular Farmshed:</strong><br/>
          Score: ${score} / 100 (${props.farmshed_category || 'N/A'})<br/>
          Farms: ${props.total_farm_count || 0}<br/><br/>

          <strong>🌱 Organic Farmshed:</strong><br/>
          Score: ${organicScore} / 100 (${props.organic_farmshed_category || 'N/A'})<br/>
          Organic farms: ${props.organic_farm_count || 0}<br/>
          - Certified: ${props.organic_certified_count || 0}<br/>
          - Regenerative: ${props.regenerative_count || 0}<br/><br/>

          <strong>📊 Combined Score:</strong><br/>
          ${combinedScore} / 200 (${props.combined_farmshed_category || 'N/A'})<br/><br/>

          <strong>🥬 Available Products:</strong><br/>
          <div style="max-height: 120px; overflow-y: auto; font-size: 0.9em; padding: 5px; background: #f9f9f9; border-radius: 3px;">
            ${productsDisplay}
          </div>
        </div>
      `)
      .addTo(map);
  });
