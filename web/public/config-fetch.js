// config-fetch.js
fetch('/config')
  .then(r => r.json())
  .then(cfg => {
    window.CESIUM_ION_TOKEN = cfg.CESIUM_ION_TOKEN;  // expose token to next script
    // Dynamically load the main logic
    const s = document.createElement('script');
    s.src = 'atc_collision_tracker.js';
    document.body.appendChild(s);
  })
  .catch(err => {
    console.error('Failed to load config:', err);
    document.getElementById('collisionBox').innerHTML =
      '<h3>❌ Configuration Error</h3>';
  });