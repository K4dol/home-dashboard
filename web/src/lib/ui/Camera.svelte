<script>
  import { t } from '$lib/i18n.svelte.js';
  // Kamerabild über das Backend: Standbild alle paar Sekunden, oder Live (MJPEG-Stream).
  // Lädt nur, solange das Bild sichtbar und der Tab im Vordergrund ist.
  import { mdiVideo, mdiVideoOff } from '$lib/icons.js';
  import { session } from '$lib/session.svelte.js';
  import Icon from './Icon.svelte';

  let { entity, live = false, interval = 3000, alt = t('Kamerabild'), href = null, ratio = '16 / 9', allowLive = true } = $props();

  // Ohne Kamera-Recht lehnt das Backend ab – dann gar nicht erst anfragen
  const permitted = $derived(!!session.perms?.camera);
  let el = $state();
  let visible = $state(false);
  let foreground = $state(true);
  let src = $state('');
  let failed = $state(false);
  let streaming = $state(false);
  $effect(() => {
    streaming = live;
  });

  let note = $state('');
  function streamFailed() {
    if (!streaming) return;
    streaming = false;
    note = t('Live nicht verfügbar – zeige Standbilder.');
  }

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

  $effect(() => {
    if (!permitted) return;
    if (!visible || !foreground) {
      src = streaming ? '' : src; // Stream schließen, Standbild stehen lassen
      return;
    }
    if (streaming) {
      src = `/api/camera/${entity}/stream?t=${Date.now()}`;
      return () => (src = '');
    }
    let stop = false;
    let t;
    const next = () => {
      // Erst vollständig laden, dann tauschen – sonst flackert das Bild
      const img = new Image();
      img.onload = () => {
        if (stop) return;
        src = img.src;
        failed = false;
        t = setTimeout(next, interval);
      };
      img.onerror = () => {
        if (stop) return;
        failed = true;
        t = setTimeout(next, interval * 3);
      };
      img.src = `/api/camera/${entity}?t=${Date.now()}`;
    };
    next();
    return () => {
      stop = true;
      clearTimeout(t);
    };
  });
</script>

<div class="cam" bind:this={el} style="aspect-ratio: {ratio}">
  {#if src}
    {#if href}
      <a {href}><img {src} {alt} /></a>
    {:else}
      <img {src} {alt} onerror={streamFailed} />
    {/if}
  {:else}
    <div class="ph muted small">{!permitted ? t('Kamerabilder nicht freigegeben') : failed ? t('Kein Bild') : t('Lade Bild …')}</div>
  {/if}
  {#if note}<div class="badge">{note}</div>
  {:else if failed && src}<div class="badge">{t('Bild veraltet')}</div>{/if}
  {#if allowLive && permitted}
    <button class="live" class:on={streaming} onclick={() => ((streaming = !streaming), (note = ''))} aria-pressed={streaming} aria-label={streaming ? t('Live beenden') : t('Live ansehen')}>
      <Icon path={streaming ? mdiVideo : mdiVideoOff} /> {streaming ? 'Live' : t('Standbild')}
    </button>
  {/if}
</div>

<style>
  .cam { position: relative; background: var(--bg); border-radius: 3px; overflow: hidden; width: 100%; }
  img, a { display: block; width: 100%; height: 100%; object-fit: contain; }
  .ph { display: grid; place-items: center; height: 100%; }
  .badge, .live {
    position: absolute; border-radius: 3px; font-size: 0.75rem; font-weight: 650;
    background: rgb(0 0 0 / 0.55); color: #fff; border: none; padding: 0.25rem 0.6rem;
  }
  .badge { top: 0.5rem; left: 0.5rem; }
  .live { bottom: 0.5rem; right: 0.5rem; display: inline-flex; gap: 0.3rem; align-items: center; min-height: 0; }
  .live.on { background: var(--red-solid); }
</style>
