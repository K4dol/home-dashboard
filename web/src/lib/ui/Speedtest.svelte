<script>
  import { t } from '$lib/i18n.svelte.js';
  // Internet-Geschwindigkeit aus dem Speedtest Tracker: letzte Messung, Verlauf, Statistik und
  // ein Knopf für eine Messung von Hand (nur mit Schalten-Recht).
  import { fmt, fmtAgo, fmtDateTime } from '$lib/format.js';
  import * as i from '$lib/icons.js';
  import { runSpeedtest, sourceProblem, speedtest } from '$lib/lan.js';
  import { toast } from '$lib/ha.svelte.js';
  import { session } from '$lib/session.svelte.js';
  import Chart from './Chart.svelte';
  import Icon from './Icon.svelte';
  import Section from './Section.svelte';

  const RANGES = [
    { days: 1, label: '24 h' },
    { days: 7, label: t('7 Tage') },
    { days: 30, label: t('30 Tage') },
    { days: 90, label: t('90 Tage') }
  ];

  let days = $state(7);
  let data = $state(null);
  let error = $state('');
  // Gestartet, aber noch kein neues Ergebnis: id der Messung davor (die neue steht erst in der
  // Warteschlange des Trackers)
  let waitingFor = $state(undefined);

  async function refresh() {
    try {
      data = await speedtest(days);
      error = '';
      if (waitingFor !== undefined && !data.running && data.latest?.id !== waitingFor) waitingFor = undefined;
    } catch (e) {
      error = e.message;
    }
  }

  $effect(() => {
    days;
    refresh();
  });

  // Während einer Messung alle 10 s nachsehen, sonst jede Minute
  const busy = $derived(!!data?.running || waitingFor !== undefined);
  $effect(() => {
    const timer = setInterval(refresh, busy ? 10000 : 60000);
    return () => clearInterval(timer);
  });

  async function start() {
    const before = data?.latest?.id ?? null;
    waitingFor = before;
    try {
      await runSpeedtest();
      await refresh();
      // Hängt die Warteschlange, nicht ewig „Misst …“ zeigen
      setTimeout(() => waitingFor === before && (waitingFor = undefined), 180000);
    } catch (e) {
      waitingFor = undefined;
      toast(e.message);
    }
  }

  const problem = $derived(error || sourceProblem(data));
  const last = $derived(data?.latest);
  const ok = $derived((data?.results ?? []).filter((r) => r.status === 'completed'));
  const s = $derived(data?.stats);
  // Achse über den ganzen Zeitraum bis jetzt, neu bei jeder Abfrage
  const range = $derived.by(() => {
    data;
    const end = Date.now();
    return { start: end - days * 864e5, end };
  });
  const pts = (k) => ok.filter((r) => r[k] != null).map((r) => ({ t: r.t, v: r[k] }));
  const mbit = (v) => (v == null ? '–' : `${fmt(v, v < 10 ? 1 : 0)} Mbit/s`);
</script>

<Section icon={i.mdiSpeedometer} title={t('Internet-Geschwindigkeit')}>
  {#snippet actions()}
    {#if data?.token && session.perms?.control}
      <button type="button" onclick={start} disabled={busy}>
        <Icon path={i.mdiPlay} />{busy ? t('Misst …') : t('Jetzt messen')}
      </button>
    {:else if busy}
      <span class="pill neutral">{t('Misst …')}</span>
    {/if}
  {/snippet}

  {#if problem}
    <p class="problem small">{problem}</p>
  {:else if !data}
    <p class="muted small">{t('Wird geladen …')}</p>
  {:else}
    {#if last}
      <div class="lead">
        <div><div class="label">{t('Download')}</div><div class="value">{fmt(last.down, 0)} <span class="small">Mbit/s</span></div></div>
        <div><div class="label">{t('Upload')}</div><div class="value">{fmt(last.up, 0)} <span class="small">Mbit/s</span></div></div>
        <div><div class="label">{t('Ping')}</div><div class="value">{fmt(last.ping, 0)} <span class="small">ms</span></div></div>
        {#if last.status === 'failed'}
          <span class="pill red">{t('Fehlgeschlagen')}</span>
        {:else if last.healthy === false}
          <span class="pill yellow" title={t('Unter den Schwellen im Speedtest Tracker')}>{t('Langsam')}</span>
        {/if}
      </div>
      <p class="small muted when">
        <span title={fmtDateTime(last.t)}>{fmtAgo(last.t)}</span>{#if last.server} · {last.server}{last.location ? ` (${last.location})` : ''}{/if}{#if last.isp} · {last.isp}{/if}{#if last.link} · <a href={last.link} target="_blank" rel="noopener noreferrer">{t('Ergebnis')}</a>{/if}
      </p>
    {:else}
      <p class="muted small">{t('Noch keine Messung.')}</p>
    {/if}

    {#if data.token}
      <div class="seg range" role="group" aria-label={t('Zeitraum')}>
        {#each RANGES as r (r.days)}
          <button aria-pressed={days === r.days} onclick={() => (days = r.days)}>{r.label}</button>
        {/each}
      </div>
      {#if data.history_error}
        <p class="problem small">{data.history_error}</p>
      {:else if ok.length > 1}
        <Chart unit="Mbit/s" digits={0} height={150} yMin={0} {...range}
          label={t('Download und Upload je Messung')}
          series={[
            { name: t('Download'), color: 'var(--s1)', points: pts('down') },
            { name: t('Upload'), color: 'var(--s2)', points: pts('up') }
          ]} />
        <h3 class="label sub">{t('Ping')}</h3>
        <Chart unit="ms" digits={0} height={90} yMin={0} {...range}
          label={t('Ping je Messung')}
          series={[{ name: t('Ping'), color: 'var(--s3)', points: pts('ping') }]} />
      {:else}
        <p class="muted small">{t('Zu wenige Messungen in diesem Zeitraum.')}</p>
      {/if}
      {#if s?.count}
        <div class="values">
          <div><div class="label">{t('Download Ø')}</div><div class="v">{mbit(s.down.avg)}</div></div>
          <div><div class="label">{t('Download min / max')}</div><div class="v">{fmt(s.down.min, 0)} / {fmt(s.down.max, 0)}</div></div>
          <div><div class="label">{t('Upload Ø')}</div><div class="v">{mbit(s.up.avg)}</div></div>
          <div><div class="label">{t('Upload min / max')}</div><div class="v">{fmt(s.up.min, 0)} / {fmt(s.up.max, 0)}</div></div>
          <div><div class="label">{t('Ping Ø')}</div><div class="v">{fmt(s.ping.avg, 1)} ms</div></div>
          <div><div class="label">{t('Jitter Ø')}</div><div class="v">{s.jitter.avg == null ? '–' : `${fmt(s.jitter.avg, 1)} ms`}</div></div>
          <div><div class="label">{t('Messungen')}</div><div class="v">{fmt(s.count, 0)}</div></div>
          <div><div class="label">{t('Fehlgeschlagen / langsam')}</div><div class="v">{fmt(s.failed, 0)} / {fmt(s.unhealthy, 0)}</div></div>
        </div>
      {/if}
    {:else}
      <p class="small muted foot">{t('Für Verlauf, Statistik und Messen von Hand fehlt in der Server-.env SPEEDTEST_TOKEN (Speedtest Tracker → API-Tokens, „Read Results“ und „Run Speedtest“).')}</p>
    {/if}
  {/if}
</Section>

<style>
  .lead { display: flex; align-items: flex-end; gap: 0.6rem 1.4rem; flex-wrap: wrap; }
  .lead .pill { margin-left: auto; align-self: center; }
  .when { margin: 0.3rem 0 0; padding-bottom: 0.6rem; border-bottom: 1px solid var(--rule); }
  .range { margin: 0.7rem 0 0.4rem; }
  .range button { padding: 0 0.75rem; }
  h3.sub { margin: 0.6rem 0 0.2rem; font-weight: 600; }
  .values { margin-top: 0.5rem; }
  .foot { margin: 0.6rem 0 0; }
  button :global(svg) { width: 1.1rem; height: 1.1rem; }
</style>
