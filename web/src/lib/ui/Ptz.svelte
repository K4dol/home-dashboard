<script>
  import { t } from '$lib/i18n.svelte.js';
  // Schwenken und Zoomen einer Reolink-Kamera (button.<cam>_ptz_*, number.<cam>_zoom).
  // Die Kamera dreht nach „PTZ links“ so lange weiter, bis „Stopp“ kommt: Gedrückthalten dreht,
  // Loslassen hält an; kurzes Antippen dreht ein kleines Stück.
  import { attr, call, entity, isNone, num } from '$lib/ha.svelte.js';
  import * as i from '$lib/icons.js';
  import { session } from '$lib/session.svelte.js';
  import Icon from './Icon.svelte';

  /** cam: Präfix der Entitäten (eye, kamaroschka); extra: Positionen, Tracking … rechts daneben */
  let { cam, extra = null } = $props();

  const NUDGE_MS = 350;
  const DIRS = [
    ['up', t('Hoch'), i.mdiArrowUp],
    ['left', t('Links'), i.mdiArrowLeft],
    ['right', t('Rechts'), i.mdiArrowRight],
    ['down', t('Runter'), i.mdiArrowDown]
  ];

  const may = $derived(!!session.perms?.control);
  const zoom = $derived(`number.${cam}_zoom`);
  const hasZoom = $derived(!!entity(zoom));

  // ---- Schwenken ------------------------------------------------------------------------------
  let moving = $state('');
  let since = 0;
  let stopTimer;

  function press(dir, ev) {
    if (ev.pointerId != null) ev.currentTarget.setPointerCapture?.(ev.pointerId);
    clearTimeout(stopTimer);
    moving = dir;
    since = Date.now();
    call('button', 'press', `button.${cam}_ptz_${dir}`);
  }
  function release() {
    if (!moving) return;
    const wait = Math.max(0, NUDGE_MS - (Date.now() - since));
    moving = '';
    stopTimer = setTimeout(() => call('button', 'press', `button.${cam}_ptz_stop`), wait);
  }
  // Tastatur: Enter/Leertaste wie ein kurzes Antippen
  function key(dir, ev) {
    if (ev.key !== 'Enter' && ev.key !== ' ') return;
    ev.preventDefault();
    press(dir, ev);
    release();
  }

  // ---- Zoom -----------------------------------------------------------------------------------
  const min = $derived(attr(zoom, 'min') ?? 0);
  const max = $derived(attr(zoom, 'max') ?? 100);
  const span = $derived(max - min || 1);
  let pending = $state(null);
  let zoomTimer;
  const shown = $derived(pending ?? num(zoom) ?? min);
  const pct = $derived(Math.round(((shown - min) / span) * 100));

  function setZoom(v) {
    pending = Math.min(max, Math.max(min, Math.round(v)));
    clearTimeout(zoomTimer);
    zoomTimer = setTimeout(async () => {
      await call('number', 'set_value', zoom, { value: pending });
      pending = null;
    }, 400);
  }
  // Ein Schritt = ein Zehntel des Bereichs
  const bump = (d) => setZoom(shown + (d * span) / 10);
</script>

<div class="ptz">
  <div class="pad" role="group" aria-label={t('Kamera schwenken – gedrückt halten zum Drehen')}>
    {#each DIRS as [dir, text, icon] (dir)}
      <button
        class={dir}
        class:on={moving === dir}
        disabled={!may}
        aria-label={text}
        title={t('{text} – gedrückt halten', { text })}
        onpointerdown={(ev) => press(dir, ev)}
        onpointerup={release}
        onpointercancel={release}
        onlostpointercapture={release}
        onkeydown={(ev) => key(dir, ev)}
        oncontextmenu={(ev) => ev.preventDefault()}
      ><Icon path={icon} /></button>
    {/each}
    <button class="stop" disabled={!may} onclick={() => call('button', 'press', `button.${cam}_ptz_stop`)} aria-label={t('Stopp')}><Icon path={i.mdiStop} /></button>
  </div>

  <div class="side">
    {#if hasZoom}
      <div class="zoom">
        <div class="spread">
          <span class="name">{t('Zoom')}</span>
          <span class="muted small num">{isNone(zoom) ? t('nicht erreichbar') : `${pct} %`}</span>
        </div>
        <div class="zrow">
          <button class="icon-btn" onclick={() => bump(-1)} disabled={!may || shown <= min} aria-label={t('Wegzoomen')}><Icon path={i.mdiMagnifyMinusOutline} /></button>
          <input type="range" {min} {max} step="1" value={shown} disabled={!may || isNone(zoom)}
            style="--fill: {pct}%" aria-label={t('Zoom')}
            oninput={(e) => (pending = +e.currentTarget.value)} onchange={(e) => setZoom(+e.currentTarget.value)} />
          <button class="icon-btn" onclick={() => bump(1)} disabled={!may || shown >= max} aria-label={t('Heranzoomen')}><Icon path={i.mdiMagnifyPlusOutline} /></button>
        </div>
      </div>
    {/if}
    {@render extra?.()}
    {#if !may}<p class="muted small">{t('Schwenken und Zoomen braucht das Recht „Schalten“.')}</p>{/if}
  </div>
</div>

<style>
  .ptz { display: grid; grid-template-columns: auto minmax(0, 1fr); gap: 0.6rem 1.5rem; align-items: center; }
  .pad {
    display: grid; grid-template-columns: repeat(3, 3.1rem); grid-template-rows: repeat(3, 3.1rem); gap: 0.35rem;
    justify-content: center;
    grid-template-areas: '. up .' 'left stop right' '. down .';
  }
  /* Halten statt Scrollen, kein Markieren beim langen Drücken am Handy */
  .pad button { display: grid; place-items: center; padding: 0; touch-action: none; user-select: none; -webkit-user-select: none; -webkit-touch-callout: none; }
  .pad button.on { background: var(--chapter); color: var(--on-chapter); border-color: var(--chapter); }
  .pad :global(svg) { width: 1.4rem; height: 1.4rem; }
  .up { grid-area: up; } .left { grid-area: left; } .stop { grid-area: stop; } .right { grid-area: right; } .down { grid-area: down; }
  .side { display: grid; gap: 0.5rem; align-content: center; min-width: 0; }
  .name { font-weight: 640; font-stretch: 94%; }
  .zrow { display: grid; grid-template-columns: auto 1fr auto; gap: 0.5rem; align-items: center; margin-top: 0.25rem; }
  .zrow :global(svg) { width: 1.25rem; height: 1.25rem; }
  @media (max-width: 599px) {
    .ptz { grid-template-columns: 1fr; }
  }
</style>
