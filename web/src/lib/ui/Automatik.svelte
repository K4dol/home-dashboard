<script>
  // Automation at a glance: light, wake-up, blinds – one row each with state and reason, sorted by
  // time of day (light first in the morning, wake-up in the evening). Tapping opens the settings.
  // The logic runs in Home Assistant; this only explains what happens (module "automation").
  import { call, isOn, num } from '$lib/ha.svelte.js';
  import { ent, ents, has } from '$lib/config.svelte.js';
  import { fmt } from '$lib/format.js';
  import { t } from '$lib/i18n.svelte.js';
  import {
    BOEN, DRINNEN_DUNKEL, DRINNEN_HELL, DUNKEL_MIN, HELL_AB, SCHATTEN_LUX, SCHATTEN_TEMP, blindStatus, earlyNight, lightAuto, lightStatus,
    luxText, order, phase, resumeNight, wakeStatus
  } from '$lib/automatik.js';
  import * as i from '$lib/icons.js';
  import Icon from './Icon.svelte';
  import TimeStep from './TimeStep.svelte';
  import Toggle from './Toggle.svelte';
  import WakeSettings from './WakeSettings.svelte';

  const A = (role) => ent('automation', role);
  const ROWS = {
    licht: { title: t('Licht'), icon: i.mdiLightbulbAuto, role: 'light_phase' },
    wecken: { title: t('Wecken'), icon: i.mdiWeatherSunsetUp, role: 'wake_light' },
    rollos: { title: t('Rollos'), icon: i.mdiBlindsHorizontal, role: 'blind_auto' }
  };

  let now = $state(new Date());
  $effect(() => {
    const timer = setInterval(() => (now = new Date()), 30000);
    return () => clearInterval(timer);
  });

  const status = $derived({ licht: lightStatus(now), wecken: wakeStatus(now), rollos: blindStatus() });
  // Only rows whose helpers are set up
  const seq = $derived(order(now).filter((k) => has('automation', ROWS[k].role)));
  let open = $state(null);

  const blinds = $derived(ents('automation', 'blinds'));
  const flip = (id) => call('input_boolean', isOn(id) ? 'turn_off' : 'turn_on', id);
</script>

{#if seq.length}
<div class="card auto">
  {#each seq as key (key)}
    {@const s = status[key]}
    <div class="item">
      <!-- Die ganze Zeile klappt auf (Knopf rechts spannt sich über die Zeile), der Schnellknopf liegt darüber -->
      <div class="head">
        <span class="ico tone-{s.tone}"><Icon path={ROWS[key].icon} /></span>
        <span class="txt">
          <span class="name">{t(ROWS[key].title)}<span class="tag tone-{s.tone}">{s.word}</span></span>
          <span class="sub">{s.text}</span>
        </span>
        {#if key === 'wecken' && s.running}
          <!-- Lampe aus beendet auch das Skript (es prüft alle 30 s) -->
          <button class="quick" onclick={() => call('light', 'turn_off', A('wake_lamp'))}>
            <Icon path={i.mdiLightbulbOff} /> {t('Wecklicht aus')}
          </button>
        {:else if key === 'wecken' && A('sleep_in')}
          <button class="quick" aria-pressed={isOn(A('sleep_in'))} onclick={() => flip(A('sleep_in'))}>
            <Icon path={i.mdiSleep} /> {t('Ausschlafen')}
          </button>
        {:else if key === 'licht' && A('light_pause') && (lightAuto() || phase() === 'pause')}
          <button class="quick" aria-pressed={phase() === 'pause'} onclick={() => flip(A('light_pause'))}>
            {#if phase() === 'pause'}<Icon path={i.mdiPlay} /> {t('Weiter')}{:else}<Icon path={i.mdiPause} /> {t('Pause')}{/if}
          </button>
        {:else if key === 'licht' && earlyNight(now)}
          <!-- „Alle Lichter aus“ versehentlich oder schon vor dem Heimkommen gedrückt -->
          <button class="quick" onclick={resumeNight}>
            <Icon path={i.mdiPlay} /> {t('Weiter')}
          </button>
        {:else if key === 'rollos' && isOn(A('blind_pause'))}
          <button class="quick" onclick={() => call('input_boolean', 'turn_off', A('blind_pause'))}>
            <Icon path={i.mdiPlay} /> {t('Weiter')}
          </button>
        {/if}
        <button class="exp" aria-expanded={open === key} aria-controls="auto-{key}"
          aria-label={t('{name}: Einstellungen', { name: t(ROWS[key].title) })} onclick={() => (open = open === key ? null : key)}>
          <Icon path={open === key ? i.mdiChevronUp : i.mdiChevronDown} />
        </button>
      </div>

      {#if open === key}
        <div class="more" id="auto-{key}">
          {#if key === 'licht'}
            <p class="note">
              {luxText()} · {t('voll unter 20 lx, aus ab {lux} lx.', { lux: fmt(HELL_AB, 0) })}
              {#if A('indoor_light')}{t('Ist es drinnen höchstens {dark} lx hell, bleibt das Licht an (mindestens {min} %), bis es {bright} lx sind.', { dark: DRINNEN_DUNKEL, min: DUNKEL_MIN, bright: DRINNEN_HELL })}{/if}
              {t('Wer ein Licht direkt schaltet oder alle Modi ausmacht, pausiert die Automatik. „Alle Lichter aus“ zieht „Licht aus“ vor: 1 min ausblenden, dann Nacht bis zur Morgenrampe.')}
            </p>
            <Toggle entity={A('light_auto')} label={t('Lichtautomatik')} icon={i.mdiLightbulbAuto}
              sub={t('Licht nach Tageszeit und Außenlicht')} />
            <TimeStep entity={A('lights_off_at')} label={t('Licht aus')} icon={i.mdiWeatherNight}
              sub={t('Blendet 10 min aus, dann alle Modi aus')} />
          {:else if key === 'wecken'}
            <WakeSettings />
          {:else}
            <div class="values">
              <div><div class="label">{t('Außen')}</div><div class="v">{fmt(num(A('temperature')), 1)} °C</div></div>
              <div><div class="label">{t('Sonne')}</div><div class="v">{fmt(num(A('outdoor_light')), 0)} lx</div></div>
              <div><div class="label">{t('Böen')}</div><div class="v">{fmt(num(A('wind_gust')), 0)} km/h</div></div>
              <div><div class="label">{t('Regen')}</div><div class="v">{fmt(num(A('rain_rate')), 1)} mm/h</div></div>
            </div>
            {#if blinds.length}
              <div class="moves">
                <button onclick={() => call('cover', 'open_cover', blinds)}><Icon path={i.mdiArrowUpBox} /> {t('Hoch')}</button>
                <button onclick={() => call('cover', 'close_cover', blinds)}><Icon path={i.mdiArrowDownBox} /> {t('Runter')}</button>
              </div>
            {/if}
            <Toggle entity={A('blind_auto')} label={t('Rolloautomatik')} icon={i.mdiBlindsHorizontal} />
            <p class="note">
              {t('Runter ab {temp} °C und {lux} lx. Hoch bei Regen, Böen ab {gust} km/h, ohne Wetterstation und zum Sonnenuntergang. Von Hand gefahren: Pause bis 04:00.', { temp: SCHATTEN_TEMP, lux: fmt(SCHATTEN_LUX, 0), gust: BOEN })}
            </p>
          {/if}
        </div>
      {/if}
    </div>
  {/each}
</div>
{/if}

<style>
  .auto { padding-block: 0.15rem; }
  .item + .item { border-top: 1px solid var(--rule); }
  .head {
    position: relative;
    display: grid;
    grid-template-columns: auto minmax(0, 1fr) auto auto;
    align-items: center;
    gap: 0 0.75rem;
    padding: 0.65rem 0;
  }
  .txt { display: grid; min-width: 0; grid-column: 2; }
  .exp {
    grid-column: 4;
    display: inline-grid;
    place-items: center;
    width: 2rem;
    min-height: 2.5rem;
    padding: 0;
    border: 0;
    background: none;
    color: var(--muted);
    transition: color 0.15s;
  }
  /* Klickfläche über die ganze Zeile */
  .exp::after { content: ''; position: absolute; inset: 0; }
  .exp:active:not(:disabled) { transform: none; }
  .exp:focus-visible { outline: none; }
  .head:has(.exp:focus-visible) { outline: 2px solid var(--accent); outline-offset: 2px; border-radius: 2px; }
  @media (hover: hover) { .head:hover .exp { color: var(--text); } }
  .exp :global(svg) { width: 1.2rem; height: 1.2rem; }
  .name { display: flex; align-items: center; gap: 0.45rem; font-weight: 660; font-stretch: 94%; line-height: 1.3; }
  .sub { color: var(--muted); font-size: 0.85rem; line-height: 1.35; font-variant-numeric: tabular-nums; }
  .tag {
    padding: 0.08rem 0.4rem;
    border-radius: 2px;
    background: var(--tone-bg);
    color: var(--tone);
    font-size: 0.68rem;
    font-weight: 740;
    font-stretch: 84%;
    letter-spacing: 0.07em;
    text-transform: uppercase;
    font-variant-numeric: tabular-nums;
    white-space: nowrap;
  }
  .quick {
    position: relative;
    z-index: 1;
    grid-column: 3;
    display: inline-flex;
    align-items: center;
    gap: 0.3rem;
    flex: none;
    padding-inline: 0.6rem 0.75rem;
    font-size: 0.85rem;
    font-weight: 620;
  }
  .quick :global(svg) { width: 1.05rem; height: 1.05rem; }
  .quick[aria-pressed='true'] { background: var(--chapter); border-color: var(--chapter); color: var(--on-chapter); }
  .more { padding: 0 0 0.6rem; border-top: 1px dashed var(--rule); }
  .note { margin: 0.6rem 0 0.2rem; color: var(--muted); font-size: 0.85rem; line-height: 1.4; }
  .values { margin-top: 0.4rem; }
  .moves { display: grid; grid-template-columns: 1fr 1fr; gap: 0.5rem; margin: 0.6rem 0 0.3rem; }
  .moves button { display: inline-flex; align-items: center; justify-content: center; gap: 0.35rem; font-weight: 620; }
  .moves :global(svg) { width: 1.1rem; height: 1.1rem; }
  @media (max-width: 400px) {
    .quick { padding-inline: 0.5rem; }
    .quick :global(svg) { display: none; }
  }
</style>
