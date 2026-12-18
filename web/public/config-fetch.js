// config-fetch.js
// Written by Group 5 (IE 421 Spring 2025: Kaan Yigit, Jonathan Wang, Maison Wu, Bartu Koksal).
// Changed by Group 11 (2026-12-11): loads live_feed.js before the tracker;
// (2026-12-17) and history.js (trails and the click panel) after it.
fetch('/config')
  .then(r => r.json())
  .then(cfg => {
    window.CESIUM_ION_TOKEN = cfg.CESIUM_ION_TOKEN;  // expose token to next script
    // Dynamically load the main logic
    const feed = document.createElement('script');
    feed.src = 'live_feed.js';
    feed.onload = () => {
      const s = document.createElement('script');
      s.src = 'atc_collision_tracker.js';
      s.onload = () => {  // Group 11: history.js uses the tracker's viewer
        const h = document.createElement('script');
        h.src = 'history.js';
        document.body.appendChild(h);
      };
      document.body.appendChild(s);
    };
    document.body.appendChild(feed);
  })
  .catch(err => {
    console.error('Failed to load config:', err);
    document.getElementById('collisionBox').innerHTML =
      '<h3>❌ Configuration Error</h3>';
  });