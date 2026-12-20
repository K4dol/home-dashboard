<script>
  // Babykamera als Karte: Standbild (Tippen öffnet die Babykamera-Seite mit Live-Bild, Ton und
  // ganzem Verlauf), was sie gerade erkennt, die letzten Erkennungen und der Babyphone-Schalter.
  import { isOn } from '$lib/ha.svelte.js';
  import * as i from '$lib/icons.js';
  import { babyActive, babyActiveId, babyCamera, babyCrying, babyDetect, babyKnown } from '$lib/babycam.js';
  import { t } from '$lib/i18n.svelte.js';
  import BabyTimeline from './BabyTimeline.svelte';
  import Camera from './Camera.svelte';
  import Chip from './Chip.svelte';
  import Chips from './Chips.svelte';
  import Toggle from './Toggle.svelte';

  /** wide: Bild links, Erkennungen rechts (Zuhause, volle Breite) */
  let { wide = false, recent = 3 } = $props();

  const crying = $derived(babyCrying());
</script>

<div class="baby" class:wide class:crying>
  <div class="pic">
    <Camera entity={babyCamera()} href="/babycam/" allowLive={false} interval={3000} alt={t('Babyphone – tippen für Live-Bild und Verlauf')} />
    {#if crying}<span class="alarm" role="status">{t('Baby weint')}</span>{/if}
  </div>
  <div class="info">
    {#if babyKnown()}
      <Chips>
        {#each babyDetect() as d (d.id)}
          <Chip icon={d.icon} tone={isOn(d.id) ? d.tone : 'off'} text={t(d.label)} title="{t(d.label)}: {isOn(d.id) ? t('erkannt') : t('nichts')}" />
        {/each}
      </Chips>
    {/if}
    {#if recent}
      <BabyTimeline compact limit={recent} />
      <a class="small all" href="/babycam/">{t('Live-Bild und ganzer Verlauf →')}</a>
    {/if}
    {#if babyActiveId()}
      <Toggle entity={babyActiveId()} label={t('Babyphone')} icon={i.mdiBabyFaceOutline}
        sub={babyActive() ? t('Steht auf der Übersicht ganz oben, meldet Geschrei und Bewegung') : t('Aus – keine Meldungen')} />
    {/if}
  </div>
</div>

<style>
  .baby { display: grid; gap: 0.6rem; }
  .pic { position: relative; }
  .alarm {
    position: absolute; top: 0.5rem; left: 0.5rem; padding: 0.3rem 0.7rem; border-radius: 3px;
    background: var(--danger); color: var(--on-danger); font-weight: 700; font-size: 0.85rem;
    animation: pulse 1.4s ease-in-out infinite;
  }
  @keyframes pulse { 50% { opacity: 0.6; } }
  @media (prefers-reduced-motion: reduce) { .alarm { animation: none; } }
  .info { display: grid; gap: 0.2rem; align-content: start; min-width: 0; }
  .all { justify-self: start; margin: 0.1rem 0 0.2rem; }
  .wide { grid-template-columns: minmax(0, 3fr) minmax(0, 2fr); gap: 1rem; align-items: start; }
  @media (max-width: 759px) {
    .wide { grid-template-columns: 1fr; gap: 0.6rem; }
  }
</style>
