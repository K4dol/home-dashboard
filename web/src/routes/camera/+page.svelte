<script>
  // Camera (module "camera"): live view over go2rtc or the picture through HA, recordings from the
  // NAS, detections with snapshots. With a Reolink device name: pan/tilt, zoom, night vision and
  // the camera's own switches.
  import { entity, isOn, st } from '$lib/ha.svelte.js';
  import { ent, ents, items, on, opt } from '$lib/config.svelte.js';
  import { fmtAgo, label } from '$lib/format.js';
  import { t } from '$lib/i18n.svelte.js';
  import { ICONS, iconPath } from '$lib/iconNames.js';
  import * as i from '$lib/icons.js';
  import { load } from '$lib/session.svelte.js';
  import BabyCard from '$lib/ui/BabyCard.svelte';
  import Camera from '$lib/ui/Camera.svelte';
  import CameraEvents from '$lib/ui/CameraEvents.svelte';
  import Chip from '$lib/ui/Chip.svelte';
  import Chips from '$lib/ui/Chips.svelte';
  import Icon from '$lib/ui/Icon.svelte';
  import Light from '$lib/ui/Light.svelte';
  import LivePlayer from '$lib/ui/LivePlayer.svelte';
  import NightVision from '$lib/ui/NightVision.svelte';
  import NumberCtl from '$lib/ui/NumberCtl.svelte';
  import Playback from '$lib/ui/Playback.svelte';
  import Ptz from '$lib/ui/Ptz.svelte';
  import Section from '$lib/ui/Section.svelte';
  import Select from '$lib/ui/Select.svelte';
  import Slot from '$lib/ui/Slot.svelte';
  import Toggle from '$lib/ui/Toggle.svelte';
  import Control from '$lib/ui/Control.svelte';

  const C = (role) => ent('camera', role);
  const K = $derived(opt('camera', 'device') || '');
  // go2rtc streams (live: in dashboard.yaml); entity = picture through HA as fallback
  const streams = $derived(
    [
      opt('camera', 'stream') && { id: opt('camera', 'stream'), label: t('Weitwinkel'), entity: C('camera') },
      opt('camera', 'stream_tele') && { id: opt('camera', 'stream_tele'), label: t('Tele'), entity: C('camera_tele') }
    ].filter(Boolean)
  );
  // Detections: configured, otherwise the usual ones of a Reolink camera
  const REOLINK = [
    ['person', t('Person'), 'account'],
    ['vehicle', t('Fahrzeug'), 'car'],
    ['pet', t('Tier'), 'paw'],
    ['motion', t('Bewegung'), 'motion-sensor']
  ];
  const detect = $derived(
    items('camera', 'detections').length
      ? items('camera', 'detections').map((d) => ({ id: d.entity, text: d.name ?? '', icon: iconPath(d.icon, ICONS['motion-sensor']) }))
      : K
        ? REOLINK.map(([k, text, icon]) => ({ id: `binary_sensor.${K}_${k}`, text: t(text), icon: iconPath(icon) })).filter((d) => entity(d.id))
        : []
  );
  const person = $derived(detect[0]?.id);
  const reo = (domain, suffix) => (K && entity(`${domain}.${K}_${suffix}`) ? `${domain}.${K}_${suffix}` : undefined);

  // Playback from the NAS, only when one is set up and has recordings
  let mode = $state('live');
  let days = $state([]);
  let daysError = $state('');
  let jump = $state(null);
  $effect(() => {
    load('/recordings/days')
      .then((r) => (days = r.days))
      .catch((e) => (daysError = e.message));
  });
  function playAt(time) {
    mode = 'playback';
    jump = { time };
    window.scrollTo({ top: 0, behavior: 'smooth' });
  }

  // New detection: reload the snapshots shortly after (the backend saves them on detection)
  let refreshKey = $state(0);
  $effect(() => {
    if (!detect.slice(0, 2).some((d) => isOn(d.id))) return;
    const timer = setTimeout(() => refreshKey++, 4000);
    return () => clearTimeout(timer);
  });
  const dayNight = $derived(C('day_night') ?? reo('sensor', 'day_night_state'));
  const flood = $derived(C('floodlight') ?? reo('light', 'floodlight'));
  const siren = $derived(C('siren') ?? reo('siren', 'siren'));
</script>

{#if dayNight}
  <p class="muted small daynight">{t('Bildmodus')}: {label(st(dayNight))}</p>
{/if}

<div class="layout">
  <div class="main">
    <div class="card">
      {#if days.length || daysError}
        <div class="modes spread">
          <div class="seg" role="group" aria-label={t('Ansicht')}>
            <button aria-pressed={mode === 'live'} onclick={() => (mode = 'live')}>
              <Icon path={i.mdiVideo} /> {t('Live')}
            </button>
            <button aria-pressed={mode === 'playback'} onclick={() => (mode = 'playback')} disabled={!days.length}>
              <Icon path={i.mdiFilmstripBox} /> {t('Wiedergabe')}
            </button>
          </div>
          {#if daysError}<span class="small problem">{daysError}</span>{/if}
        </div>
      {/if}
      {#if mode === 'playback' && days.length}
        <Playback {days} {jump} />
      {:else}
        {#if streams.length}
          <LivePlayer {streams} talkStream={opt('camera', 'talk') || null} alt={t('Kamera live')} controlsTitle={t('Sprechen')} />
        {:else}
          <Camera entity={C('camera')} allowLive={false} interval={3000} alt={t('Kamera')} />
        {/if}
        {#if K && entity(`button.${K}_ptz_left`)}
          <div class="ptz-box">
            <Ptz cam={K}>
              {#snippet extra()}
                {#if reo('select', 'ptz_preset')}<Select entity={reo('select', 'ptz_preset')} label={t('Position')} icon={i.mdiCrosshairsGps} />{/if}
                {#if reo('switch', 'auto_tracking')}<Toggle entity={reo('switch', 'auto_tracking')} label={t('Auto-Tracking')} icon={i.mdiTarget} />{/if}
              {/snippet}
            </Ptz>
          </div>
        {/if}
      {/if}
      {#if detect.length}
        <Chips>
          {#each detect as d (d.id)}
            <Chip icon={d.icon} tone={isOn(d.id) ? 'red' : 'off'} text={d.text} title="{d.text}: {isOn(d.id) ? t('erkannt') : t('nichts')}" />
          {/each}
          <span class="muted small last">
            {isOn(person) ? t('{what} im Bild', { what: detect[0].text }) : t('Zuletzt {what} {ago}', { what: detect[0].text, ago: fmtAgo(entity(person)?.last_changed) })}
          </span>
        </Chips>
      {/if}
    </div>
    <Section icon={i.mdiAccountClock} title={t('Erkennungen')}>
      <CameraEvents {refreshKey} onplay={days.length ? playAt : null} />
    </Section>
    <Slot name="camera" />
  </div>

  <div class="side">
    {#if on('babycam')}
      <Section icon={i.mdiBabyFaceOutline} title={t('Babyphone')}>
        <BabyCard />
      </Section>
    {/if}

    {#if flood || siren || ents('camera', 'controls').length || reo('switch', 'siren_on_event')}
      <Section icon={i.mdiOutdoorLamp} title={t('Licht & Alarm')}>
        {#if flood}<Light entity={flood} label={t('Flutlicht')} />{/if}
        {#if reo('select', 'floodlight_mode')}<Select entity={reo('select', 'floodlight_mode')} label={t('Flutlicht-Modus')} icon={i.mdiLightbulbGroup} />{/if}
        {#if siren}<Toggle entity={siren} label={t('Sirene')} icon={i.mdiAlarmLight} tone="red" confirm />{/if}
        {#if reo('switch', 'siren_on_event')}<Toggle entity={reo('switch', 'siren_on_event')} label={t('Sirene bei Ereignis')} icon={i.mdiAlarmLight} tone="red" />{/if}
        {#if reo('switch', 'push_notifications')}<Toggle entity={reo('switch', 'push_notifications')} label={t('Meldungen der Kamera-App')} icon={i.mdiBellRing} />{/if}
        {#each ents('camera', 'controls') as id (id)}
          <Control entity={id} />
        {/each}
        <p class="muted small hint">{t('Meldungen von diesem Dashboard')}: <a href="/settings/">{t('Einstellungen')}</a>.</p>
      </Section>
    {/if}

    {#if K}
      <Section icon={i.mdiWeatherNight} title={t('Nachtsicht')}>
        <NightVision cam={K} />
      </Section>
    {/if}

    {#if reo('number', 'ai_person_sensitivity') || reo('number', 'motion_sensitivity')}
      <Section icon={i.mdiTuneVariant} title={t('Empfindlichkeit')}>
        {#if reo('number', 'ai_person_sensitivity')}<NumberCtl entity={reo('number', 'ai_person_sensitivity')} label={t('Person')} icon={i.mdiAccount} slider />{/if}
        {#if reo('number', 'motion_sensitivity')}<NumberCtl entity={reo('number', 'motion_sensitivity')} label={t('Bewegung')} icon={i.mdiMotionSensor} slider />{/if}
      </Section>
    {/if}
  </div>
</div>

<style>
  .daynight { margin: -0.3rem 0 0.8rem; }
  .layout { display: grid; gap: 0.75rem; grid-template-columns: minmax(0, 2fr) minmax(300px, 1fr); align-items: start; }
  .main, .side { display: grid; gap: 0.75rem; }
  .card :global(.player), .card :global(.playback) { margin-bottom: 0.6rem; }
  .modes { margin-bottom: 0.6rem; }
  .modes .seg button { display: inline-flex; gap: 0.35rem; align-items: center; padding-inline: 0.9rem; }
  .last { align-self: center; margin-left: auto; }
  .hint { margin: 0.2rem 0 0; }
  .ptz-box { padding: 0.2rem 0 0.7rem; border-bottom: 1px solid var(--rule); margin-bottom: 0.6rem; }
  @media (max-width: 899px) {
    .layout { grid-template-columns: 1fr; }
  }
</style>
