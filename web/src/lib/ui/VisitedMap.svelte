<script>
  import { t } from '$lib/i18n.svelte.js';
  // Wo das Auto schon überall war (wie „Visited“ in TeslaMate/Grafana): alle gefahrenen Strecken
  // als Linien, jede Straße nur einmal. position: letzter bekannter Standort { lat, lng, t }
  import 'leaflet/dist/leaflet.css';
  import { carVisited, decodeLines } from '$lib/car.js';
  import { fmt, fmtAgo } from '$lib/format.js';

  let { position = null } = $props();

  const RANGES = [
    { days: 0, label: t('Alles') },
    { days: 365, label: t('Jahr') },
    { days: 90, label: '90 T.' },
    { days: 30, label: '30 T.' }
  ];

  let days = $state(0);
  let data = $state(null);
  let loading = $state(false);
  let error = $state('');

  let el = $state();
  let map = $state(null);
  let L;
  let routes;
  let car;

  $effect(() => {
    let cancelled = false;
    import('leaflet').then((mod) => {
      if (cancelled) return;
      L = mod.default ?? mod;
      const m = L.map(el, { zoomControl: true, scrollWheelZoom: false, preferCanvas: true, maxZoom: 16 });
      L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
        className: 'base-tiles',
        maxZoom: 16,
        attribution: '© OpenStreetMap',
        // OSM sperrt Kachel-Abrufe ohne Referer; die Seite selbst sendet sonst keinen (same-origin)
        referrerPolicy: 'strict-origin-when-cross-origin'
      }).addTo(m);
      m.setView([48.3, 14.3], 8);
      map = m;
    });
    return () => {
      cancelled = true;
      map?.remove();
      map = null;
    };
  });

  // Zeitraum gewechselt: Strecken laden; der erste Aufruf rechnet einige Sekunden
  $effect(() => {
    const d = days;
    let stale = false;
    loading = true;
    carVisited(d)
      .then((r) => {
        if (stale) return;
        data = r;
        error = '';
      })
      .catch((e) => {
        if (!stale) error = e.message;
      })
      .finally(() => {
        if (!stale) loading = false;
      });
    return () => (stale = true);
  });

  const css = (name, fallback) => getComputedStyle(document.documentElement).getPropertyValue(name).trim() || fallback;

  $effect(() => {
    if (!map || !data) return;
    routes?.remove();
    const lines = decodeLines(data.lines, data.grid);
    routes = L.polyline(lines, { color: css('--s1', '#2a78d6'), weight: 2.5, opacity: 0.85, interactive: false }).addTo(map);
    if (lines.length) map.fitBounds(routes.getBounds(), { padding: [16, 16] });
  });

  $effect(() => {
    if (!map) return;
    car?.remove();
    car = null;
    if (!position) return;
    car = L.circleMarker([position.lat, position.lng], { radius: 7, color: '#fff', weight: 2, fillColor: css('--s2', '#eb6834'), fillOpacity: 1 })
      .bindTooltip(t('Zuletzt hier · {a}', { a: fmtAgo(position.t) }))
      .addTo(map);
  });
</script>

<div class="top">
  <div class="seg" role="group" aria-label={t('Zeitraum Strecken')}>
    {#each RANGES as r}
      <button aria-pressed={days === r.days} onclick={() => (days = r.days)}>{r.label}</button>
    {/each}
  </div>
  {#if data}
    <span class="small muted">{t('{a} Fahrten · {b} km', { a: fmt(data.drives, 0), b: fmt(data.km, 0) })}</span>
  {/if}
</div>

<div class="wrap">
  <div class="map" bind:this={el} role="img" aria-label={t('Karte der gefahrenen Strecken')}></div>
  {#if loading}
    <div class="note small">{data ? t('Lädt …') : t('Strecken werden berechnet …')}</div>
  {/if}
</div>
{#if error}<p class="problem small">{t('Strecken nicht geladen: {error}', { error })}</p>{/if}

<style>
  .top { display: flex; align-items: center; justify-content: space-between; gap: 0.75rem; flex-wrap: wrap; margin-bottom: 0.6rem; }
  .wrap { position: relative; }
  .map { width: 100%; height: clamp(320px, 60vh, 560px); border-radius: 3px; overflow: hidden; z-index: 0; background: var(--bg); }
  .map :global(.leaflet-control-attribution) { font-size: 10px; }
  .note {
    position: absolute; top: 0.6rem; left: 50%; transform: translateX(-50%); z-index: 500;
    background: var(--surface); border: 1px solid var(--rule); border-radius: var(--radius);
    padding: 0.3rem 0.65rem; color: var(--muted);
  }
  /* Dunkles Design: Kacheln invertieren wie in MapView */
  @media (prefers-color-scheme: dark) {
    :global(:root:not([data-theme='light'])) .map :global(.base-tiles) { filter: invert(1) hue-rotate(180deg) brightness(0.9) contrast(0.9); }
  }
  :global(:root[data-theme='dark']) .map :global(.base-tiles) { filter: invert(1) hue-rotate(180deg) brightness(0.9) contrast(0.9); }
</style>
