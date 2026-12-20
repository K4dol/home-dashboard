<script>
  // Karte (Leaflet, Carto-Kacheln hell/dunkel) mit Punkten und Genauigkeitskreis.
  // points: [{ lat, lng, label, accuracy? }]
  import 'leaflet/dist/leaflet.css';

  let { points = [], zoom = 15, height = 260 } = $props();

  let el = $state();
  let map;
  let layer;
  let L;

  $effect(() => {
    let cancelled = false;
    import('leaflet').then((mod) => {
      if (cancelled) return;
      L = mod.default ?? mod;
      map = L.map(el, { zoomControl: true, attributionControl: true, scrollWheelZoom: false });
      L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
        className: 'base-tiles',
        maxZoom: 19,
        attribution: '© OpenStreetMap',
        // OSM sperrt Kachel-Abrufe ohne Referer; die Seite selbst sendet sonst keinen (same-origin)
        referrerPolicy: 'strict-origin-when-cross-origin'
      }).addTo(map);
      layer = L.layerGroup().addTo(map);
      draw(points, true);
    });
    return () => {
      cancelled = true;
      map?.remove();
      map = null;
    };
  });

  function draw(pts, fit) {
    if (!map) return;
    layer.clearLayers();
    const accent = getComputedStyle(document.documentElement).getPropertyValue('--accent').trim() || '#b0402a';
    for (const p of pts) {
      if (p.accuracy) L.circle([p.lat, p.lng], { radius: p.accuracy, color: accent, weight: 1, fillOpacity: 0.1 }).addTo(layer);
      L.circleMarker([p.lat, p.lng], { radius: 8, color: '#fff', weight: 2, fillColor: accent, fillOpacity: 1 })
        .bindTooltip(p.label, { permanent: false })
        .addTo(layer);
    }
    if (fit && pts.length) map.setView([pts[0].lat, pts[0].lng], zoom);
  }

  // Neue Position: Punkt versetzen, Ausschnitt nur beim ersten Mal setzen
  $effect(() => {
    const pts = points.map((p) => ({ ...p }));
    draw(pts, false);
  });
</script>

<div class="map" bind:this={el} style="height: {height}px"></div>

<style>
  /* Dunkles Design: Kartenkacheln invertieren statt eines zweiten Kachel-Anbieters */
  @media (prefers-color-scheme: dark) {
    :global(:root:not([data-theme='light'])) .map :global(.base-tiles) { filter: invert(1) hue-rotate(180deg) brightness(0.9) contrast(0.9); }
  }
  :global(:root[data-theme='dark']) .map :global(.base-tiles) { filter: invert(1) hue-rotate(180deg) brightness(0.9) contrast(0.9); }
  .map { width: 100%; border-radius: 3px; overflow: hidden; z-index: 0; background: var(--bg); }
  .map :global(.leaflet-control-attribution) { font-size: 10px; }
</style>
