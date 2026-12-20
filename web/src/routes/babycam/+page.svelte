<script>
  // Baby monitor large: live view with sound (go2rtc), talk-back, below every detection with its
  // time, so nothing is missed. The baby monitor switch puts it on top of the overview.
  import { isOn, st } from '$lib/ha.svelte.js';
  import { ent } from '$lib/config.svelte.js';
  import { label } from '$lib/format.js';
  import { t } from '$lib/i18n.svelte.js';
  import * as i from '$lib/icons.js';
  import { babyActive, babyActiveId, babyCrying, babyDetect, babyDevice, babyKnown, babyStreams, babyTalk } from '$lib/babycam.js';
  import BabyTimeline from '$lib/ui/BabyTimeline.svelte';
  import Camera from '$lib/ui/Camera.svelte';
  import Chip from '$lib/ui/Chip.svelte';
  import Chips from '$lib/ui/Chips.svelte';
  import LivePlayer from '$lib/ui/LivePlayer.svelte';
  import NightVision from '$lib/ui/NightVision.svelte';
  import NumberCtl from '$lib/ui/NumberCtl.svelte';
  import Ptz from '$lib/ui/Ptz.svelte';
  import Section from '$lib/ui/Section.svelte';
  import Toggle from '$lib/ui/Toggle.svelte';

  const B = (role) => ent('babycam', role);
  const crying = $derived(babyCrying());
  const dev = $derived(babyDevice());
</script>

{#if B('day_night')}
  <p class="muted small daynight">{t('Bildmodus')}: {label(st(B('day_night')))}</p>
{/if}

<div class="layout">
  <div class="main">
    <div class="card" class:crying>
      {#if babyStreams().length}
        <LivePlayer streams={babyStreams()} talkStream={babyTalk()} alt={t('Babyphone live')} controlsTitle={t('Sprechen')} />
      {:else}
        <Camera entity={B('camera')} allowLive={false} interval={3000} alt={t('Babyphone')} />
      {/if}
      {#if dev}<div class="ptz-box"><Ptz cam={dev} /></div>{/if}
      {#if babyKnown()}
        <Chips>
          {#each babyDetect() as d (d.id)}
            <Chip icon={d.icon} tone={isOn(d.id) ? d.tone : 'off'} text={t(d.label)} title="{t(d.label)}: {isOn(d.id) ? t('erkannt') : t('nichts')}" />
          {/each}
          {#if crying}<strong class="alert last" role="status">{t('Baby weint')}</strong>{/if}
        </Chips>
      {/if}
    </div>
    <Section icon={i.mdiHistory} title={t('Verlauf')}>
      <BabyTimeline />
    </Section>
  </div>

  <div class="side">
    {#if babyActiveId()}
      <Section icon={i.mdiBabyFaceOutline} title={t('Babyphone')}>
        <Toggle entity={babyActiveId()} label={t('Als Babyphone aktiv')} icon={i.mdiBabyFaceOutline}
          sub={babyActive() ? t('Ganz oben auf der Übersicht, Meldungen an') : t('Aus – keine Meldungen')} />
        <p class="muted small hint">
          {t('Gemeldet wird nur, solange das Babyphone an ist. Ein- und ausschalten je Handy unter Einstellungen → Meldungen.')}
        </p>
      </Section>
    {/if}

    {#if dev}
      <Section icon={i.mdiWeatherNight} title={t('Nachtsicht')}>
        <NightVision cam={dev} />
      </Section>
    {/if}

    {#if B('cry_sensitivity') || B('motion_sensitivity')}
      <Section icon={i.mdiTuneVariant} title={t('Empfindlichkeit')}>
        {#if B('cry_sensitivity')}<NumberCtl entity={B('cry_sensitivity')} label={t('Geschrei')} icon={i.mdiEmoticonCryOutline} slider />{/if}
        {#if B('motion_sensitivity')}<NumberCtl entity={B('motion_sensitivity')} label={t('Bewegung')} icon={i.mdiMotionSensor} slider />{/if}
      </Section>
    {/if}
  </div>
</div>

<style>
  .daynight { margin: -0.3rem 0 0.8rem; }
  .ptz-box { padding: 0.2rem 0 0.7rem; border-bottom: 1px solid var(--rule); margin-bottom: 0.6rem; }
  .layout { display: grid; gap: 0.75rem; grid-template-columns: minmax(0, 2fr) minmax(300px, 1fr); align-items: start; }
  .main, .side { display: grid; gap: 0.75rem; }
  .card :global(.player) { margin-bottom: 0.6rem; }
  .card.crying { border-color: var(--red); box-shadow: inset 0 0 0 1px var(--red); }
  .alert { color: var(--red); }
  .last { align-self: center; margin-left: auto; }
  .hint { margin: 0.3rem 0 0; }
  @media (max-width: 899px) {
    .layout { grid-template-columns: 1fr; }
  }
</style>
