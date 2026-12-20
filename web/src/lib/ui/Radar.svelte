<script>
  import { t } from '$lib/i18n.svelte.js';
  // Regenradar (RainViewer) der letzten zwei Stunden als Animation über einer Karte
  import 'leaflet/dist/leaflet.css';
  import { fmtClock } from '$lib/format.js';
  import { mdiPause, mdiPlay } from '$lib/icons.js';
  import Icon from './Icon.svelte';

  let { lat, lng, zoom = 7, height = 320 } = $props();

  let el = $state();
  let frames = $state([]);
  let index = $state(0);
  let playing = $state(true);
  let error = $state('');
  let map;
  let L;
  let layers = [];

  $effect(() => {
    let cancelled = false;
    (async () => {
      try {
        const mod = await import('leaflet');
        L = mod.default ?? mod;
        if (cancelled) return;
        map = L.map(el, { scrollWheelZoom: false, maxZoom: 10, minZoom: 4 }).setView([lat, lng], zoom);
        L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
          className: 'base-tiles',
          // OSM tile policy wants a referrer; the rest of the app sends none to other sites
          referrerPolicy: 'strict-origin-when-cross-origin',
          attribution: '© OpenStreetMap, Radar © RainViewer'
        }).addTo(map);
        L.circleMarker([lat, lng], { radius: 6, color: '#fff', weight: 2, fillColor: getComputedStyle(document.documentElement).getPropertyValue('--accent').trim() || '#2f6a2f', fillOpacity: 1 }).addTo(map);
        const meta = await (await fetch('https://api.rainviewer.com/public/weather-maps.json')).json();
        if (cancelled) return;
        const past = meta.radar?.past ?? [];
        layers = past.map((f) =>
          L.tileLayer(`${meta.host}${f.path}/256/{z}/{x}/{y}/2/1_1.png`, { opacity: 0, maxNativeZoom: 7, zIndex: 5 }).addTo(map)
        );
        frames = past.map((f) => f.time * 1000);
        index = frames.length - 1;
      } catch {
        error = t('Radar nicht verfügbar.');
      }
    })();
    return () => {
      cancelled = true;
      map?.remove();
    };
  });

  $effect(() => {
    layers.forEach((l, i) => l.setOpacity(i === index ? 0.75 : 0));
  });

  $effect(() => {
    if (!playing || frames.length < 2) return;
    const timer = setInterval(() => {
      // Am letzten Bild kurz stehen bleiben
      index = index >= frames.length - 1 ? 0 : index + 1;
    }, index === frames.length - 1 ? 1500 : 500);
    return () => clearInterval(timer);
  });
</script>

<div class="wrap">
  <div class="map" bind:this={el} style="height: {height}px"></div>
  {#if error}<p class="problem small">{error}</p>{/if}
  {#if frames.length}
    <div class="bar">
      <button class="icon-btn" onclick={() => (playing = !playing)} aria-label={playing ? t('Anhalten') : t('Abspielen')}>
        <Icon path={playing ? mdiPause : mdiPlay} />
      </button>
      <input type="range" min="0" max={frames.length - 1} bind:value={index} oninput={() => (playing = false)}
        style="--fill: {(index / Math.max(1, frames.length - 1)) * 100}%" aria-label={t('Zeitpunkt')} />
      <span class="small muted time">{fmtClock(frames[index])}</span>
    </div>
  {/if}
</div>

<style>
  /* Dunkles Design: Kartenkacheln invertieren statt eines zweiten Kachel-Anbieters */
  @media (prefers-color-scheme: dark) {
    :global(:root:not([data-theme='light'])) .map :global(.base-tiles) { filter: invert(1) hue-rotate(180deg) brightness(0.9) contrast(0.9); }
  }
  :global(:root[data-theme='dark']) .map :global(.base-tiles) { filter: invert(1) hue-rotate(180deg) brightness(0.9) contrast(0.9); }
  .map { width: 100%; border-radius: 3px; overflow: hidden; z-index: 0; background: var(--bg); }
  .bar { display: flex; align-items: center; gap: 0.6rem; margin-top: 0.5rem; }
  .time { min-width: 3rem; text-align: right; font-variant-numeric: tabular-nums; }
</style>
