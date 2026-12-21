<script>
  // Laser engraver (module "laser"): state from GRBL, progress of the job on the SD card and its
  // estimated end, the power switch and the power of the last 24 hours.
  import { ent } from '$lib/config.svelte.js';
  import { fmt, fmtClock, fmtHours, fmtW } from '$lib/format.js';
  import { isOn } from '$lib/ha.svelte.js';
  import { t } from '$lib/i18n.svelte.js';
  import * as i from '$lib/icons.js';
  import { laser, laserStatus, watchLaser } from '$lib/laser.svelte.js';
  import Chip from './Chip.svelte';
  import Chips from './Chips.svelte';
  import HistoryChart from './HistoryChart.svelte';
  import Toggle from './Toggle.svelte';
  import Values from './Values.svelte';

  $effect(() => watchLaser());

  const d = $derived(laser.data);
  const s = $derived(laserStatus(d));
  const job = $derived(d?.job);
  const sw = $derived(ent('laser', 'switch'));
  const power = $derived(ent('laser', 'power'));
</script>

{#if sw}
  <Toggle entity={sw} label={t('Laser')} icon={i.mdiLaserPointer} tone="red" confirmOff={s.running}
    sub={s.running ? `${s.word} · ${s.sub}` : isOn(sw) ? s.sub || s.word : t('Aus')} />
{/if}

<Chips>
  <Chip icon={i.mdiLaserPointer} tone={s.tone} text={s.word} />
  {#if job?.end && !job.paused}<Chip icon={i.mdiTimerSand} tone="accent" text={t('fertig ca. {time}', { time: fmtClock(job.end) })} />{/if}
</Chips>

{#if job}
  {#if job.progress != null}
    <div class="bar" role="progressbar" aria-valuenow={Math.round(job.progress)} aria-valuemin="0" aria-valuemax="100" aria-label={t('Fortschritt')}>
      <span style="width: {job.progress}%"></span>
    </div>
  {/if}
  <div class="values">
    {#if job.progress != null}<div><div class="label">{t('Fortschritt')}</div><div class="v">{fmt(job.progress, 0)} %</div></div>{/if}
    <div><div class="label">{t('Gestartet')}</div><div class="v">{fmtClock(job.start)}</div></div>
    <div>
      <div class="label">{t('Restzeit')}</div>
      <div class="v">{job.remaining_s != null ? `≈ ${fmtHours(job.remaining_s / 3600)}` : job.progress != null ? t('wird geschätzt …') : '–'}</div>
    </div>
    <div><div class="label">{t('Fertig um')}</div><div class="v">{job.end && !job.paused ? `≈ ${fmtClock(job.end)}` : '–'}</div></div>
    {#if job.file}<div class="file"><div class="label">{t('Datei')}</div><div class="v">{job.file}</div></div>{/if}
  </div>
  {#if job.progress == null}
    <p class="muted small">{t('Auftrag kommt vom Rechner – ohne Fortschritt, daher keine Endzeit.')}</p>
  {/if}
{:else if d?.last}
  <p class="muted small">{s.sub}{d.last.file ? ` · ${d.last.file}` : ''}</p>
{/if}

{#if laser.error && !d}
  <p class="problem small">{laser.error}</p>
{/if}

{#if power}
  <Values items={[{ entity: power, label: t('Leistung'), format: (v) => fmtW(v) }]} />
  <h3 class="label">{t('Leistung 24 h')}</h3>
  <HistoryChart hours={24} source="statistics" period="5minute" kind="area" unit="W" digits={0} height={130}
    label={t('Leistung {name} 24 Stunden', { name: t('Laser') })}
    items={[{ entity: power, name: t('Leistung'), color: 'var(--s1)' }]} />
{/if}

<style>
  .bar { height: 0.55rem; margin: 0.7rem 0 0.2rem; background: var(--sunk); border-radius: 1px; overflow: hidden; }
  .bar span { display: block; height: 100%; background: var(--s1); transition: width 0.4s var(--ease-out); }
  .file { grid-column: 1 / -1; }
  h3.label { margin: 0.9rem 0 0.2rem; font-weight: 600; }
</style>
