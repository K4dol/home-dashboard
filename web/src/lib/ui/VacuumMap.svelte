<script>
  import { t } from '$lib/i18n.svelte.js';
  // Karte des Staubsaugers: Bild der Integration, auf die Räume zugeschnitten, darüber ein
  // Knopf je Raum zum Auswählen. Tippen irgendwo in einen Raum wählt ihn ebenfalls.
  // Neu geladen wird nur, wenn die Karte sich ändert (Zustand der Kamera) und sie sichtbar ist.
  import { mdiCheck } from '$lib/icons.js';
  import { attr, st } from '$lib/ha.svelte.js';
  import { projector } from '$lib/vacuum.js';
  import Icon from './Icon.svelte';

  let { map, rooms, selected, ontoggle, current = null, disabled = false } = $props();

  const PAD = 24; // Pixel Rand um die Räume

  let el = $state();
  let visible = $state(false);
  let foreground = $state(true);
  let src = $state('');
  let size = $state(null); // { w, h } des Bildes
  let failed = $state(false);

  $effect(() => {
    const io = new IntersectionObserver(([e]) => (visible = e.isIntersecting));
    io.observe(el);
    const vis = () => (foreground = document.visibilityState === 'visible');
    document.addEventListener('visibilitychange', vis);
    return () => {
      io.disconnect();
      document.removeEventListener('visibilitychange', vis);
    };
  });

  const version = $derived(st(map));
  $effect(() => {
    if (!visible || !foreground || !version) return;
    let stop = false;
    let retry;
    const load = () => {
      // Erst vollständig laden, dann tauschen – sonst flackert das Bild
      const img = new Image();
      img.onload = () => {
        if (stop) return;
        src = img.src;
        size = { w: img.naturalWidth, h: img.naturalHeight };
        failed = false;
      };
      img.onerror = () => {
        if (stop) return;
        failed = true;
        retry = setTimeout(load, 30000);
      };
      img.src = `/api/camera/${map}?v=${encodeURIComponent(version)}`;
    };
    load();
    return () => {
      stop = true;
      clearTimeout(retry);
    };
  });

  const project = $derived(projector(attr(map, 'calibration_points')));

  // Räume in Bildpixeln: Rechteck (für Tippen) und Mitte (für den Knopf)
  const placed = $derived.by(() => {
    if (!project) return [];
    return rooms.map((r) => {
      const a = project(r.x0, r.y0);
      const b = project(r.x1, r.y1);
      return {
        ...r,
        box: { x0: Math.min(a.x, b.x), y0: Math.min(a.y, b.y), x1: Math.max(a.x, b.x), y1: Math.max(a.y, b.y) },
        at: project(r.x, r.y)
      };
    });
  });

  // Ausschnitt: alle Räume plus Rand, innerhalb des Bildes
  const crop = $derived.by(() => {
    if (!size || !placed.length) return null;
    const x0 = Math.max(0, Math.min(...placed.map((r) => r.box.x0)) - PAD);
    const y0 = Math.max(0, Math.min(...placed.map((r) => r.box.y0)) - PAD);
    const x1 = Math.min(size.w, Math.max(...placed.map((r) => r.box.x1)) + PAD);
    const y1 = Math.min(size.h, Math.max(...placed.map((r) => r.box.y1)) + PAD);
    return x1 > x0 && y1 > y0 ? { x: x0, y: y0, w: x1 - x0, h: y1 - y0 } : null;
  });

  const pct = (v, total) => `${(v / total) * 100}%`;

  // Tippen ins Bild: kleinster Raum, dessen Rechteck den Punkt enthält (Rechtecke überlappen)
  function pick(e) {
    if (disabled || !crop || e.target.closest('button')) return;
    const rect = el.getBoundingClientRect();
    const x = crop.x + ((e.clientX - rect.left) / rect.width) * crop.w;
    const y = crop.y + ((e.clientY - rect.top) / rect.height) * crop.h;
    const hit = placed
      .filter((r) => x >= r.box.x0 && x <= r.box.x1 && y >= r.box.y0 && y <= r.box.y1)
      .sort((a, b) => (a.box.x1 - a.box.x0) * (a.box.y1 - a.box.y0) - (b.box.x1 - b.box.x0) * (b.box.y1 - b.box.y0))[0];
    if (hit) ontoggle(hit.id);
  }
</script>

<!-- Tippen ins Bild ist nur eine Abkürzung; per Tastatur gehen die Raum-Knöpfe -->
<!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_static_element_interactions -->
<div
  class="map"
  class:empty={!crop || !src}
  bind:this={el}
  onclick={pick}
  style={crop ? `aspect-ratio: ${crop.w} / ${crop.h}; max-width: calc(62vh * ${crop.w / crop.h})` : ''}
>
  {#if crop && src}
    <img
      {src}
      alt={t('Karte des Staubsaugers')}
      style="width: {pct(size.w, crop.w)}; left: {pct(-crop.x, crop.w)}; top: {pct(-crop.y, crop.h)}"
    />
    {#each placed as r (r.id)}
      {@const on = selected.includes(r.id)}
      <button
        class="pin"
        class:on
        style="left: {pct(r.at.x - crop.x, crop.w)}; top: {pct(r.at.y - crop.y, crop.h)}"
        aria-pressed={on}
        {disabled}
        onclick={() => ontoggle(r.id)}
      >
        {#if on}<Icon path={mdiCheck} />{/if}
        {r.name}
        {#if current === r.id}<span class="now" title={t('Gerade hier')}></span>{/if}
      </button>
    {/each}
  {:else}
    <p class="muted small">{failed ? t('Karte gerade nicht verfügbar.') : t('Karte lädt …')}</p>
  {/if}
</div>

<style>
  .map {
    position: relative;
    overflow: hidden;
    width: 100%;
    margin: 0.4rem auto 0;
    border: 1px solid var(--rule);
    border-radius: var(--radius);
    background: var(--sunk);
    cursor: pointer;
  }
  .map.empty { aspect-ratio: 1 / 1; display: grid; place-items: center; cursor: default; }
  img { position: absolute; max-width: none; height: auto; pointer-events: none; user-select: none; }
  .pin {
    position: absolute;
    translate: -50% -50%;
    display: inline-flex;
    align-items: center;
    gap: 0.2rem;
    min-height: 0;
    padding: 0.2rem 0.5rem;
    border: 1px solid var(--rule-strong);
    border-radius: 999px;
    background: var(--surface);
    color: var(--text);
    font-size: 0.75rem;
    font-weight: 620;
    font-stretch: 90%;
    line-height: 1.2;
    white-space: nowrap;
  }
  .pin:active:not(:disabled) { transform: none; scale: 0.96; }
  .pin.on { background: var(--chapter); border-color: var(--chapter); color: var(--on-chapter); }
  .pin :global(svg) { width: 0.85rem; height: 0.85rem; margin-left: -0.15rem; }
  .now { width: 0.45rem; height: 0.45rem; border-radius: 50%; background: var(--green); box-shadow: 0 0 0 2px var(--surface); }
  .pin:disabled { opacity: 1; }
  @media (pointer: coarse) {
    .pin { min-height: 0; padding: 0.3rem 0.6rem; }
  }
</style>
