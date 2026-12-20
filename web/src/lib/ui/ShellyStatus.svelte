<script>
  import { t } from '$lib/i18n.svelte.js';
  // Shellys (Backend homedash.shelly): erreicht HA sie, antworten sie direkt? Fehlt einer in HA,
  // schaltet das Dashboard ihn direkt; dafür muss die Firewall das Dashboard ins Shelly-Netz lassen.
  import { fmtAgo, fmtDateTime } from '$lib/format.js';
  import * as i from '$lib/icons.js';
  import { shellyOverview } from '$lib/lan.js';
  import Icon from './Icon.svelte';
  import Section from './Section.svelte';

  let data = $state(null);
  let error = $state('');
  let all = $state(false);

  async function refresh() {
    try {
      data = await shellyOverview();
      error = '';
    } catch (e) {
      error = e.message;
    }
  }

  $effect(() => {
    refresh();
    const timer = setInterval(refresh, 60000);
    return () => clearInterval(timer);
  });

  const devices = $derived(data?.devices ?? []);
  const lost = $derived(devices.filter((d) => d.ha === false && !d.ignored && !d.battery));
  const shown = $derived(all ? devices : lost);

  function status(d) {
    if (d.battery) return { tone: 'off', text: t('Batterie, schläft meist') };
    if (d.ha === null) return { tone: 'off', text: t('HA getrennt') };
    if (d.ha) return { tone: 'green', text: t('in HA') };
    if (d.direct) return { tone: 'yellow', text: t('fehlt in HA, direkt erreichbar') };
    return { tone: 'red', text: t('nicht erreichbar') };
  }

  const outputs = (d) =>
    Object.entries(d.outputs ?? {})
      .map(([k, on]) => `${d.channels.length > 1 ? `${k.replace(/^\w+:/, 'Kanal ')} ` : ''}${on ? 'an' : 'aus'}`)
      .join(', ');
</script>

<Section icon={i.mdiLanConnect} title={t('Shellys')}>
  {#snippet actions()}
    {#if data}
      <span class="pill {lost.length ? 'red' : 'green'}">{lost.length ? t('{length} fehlt in HA', { length: lost.length }) : t('alle in HA')}</span>
    {/if}
  {/snippet}
  {#if error}
    <p class="problem small">{t('Shellys nicht geladen: {error}', { error })}</p>
  {:else if !data}
    <p class="muted small">{t('Wird geladen …')}</p>
  {:else if !devices.length}
    <p class="muted small">{t('Noch keine Shellys aus Home Assistant gelesen.')}</p>
  {:else}
    {#if data.route === false}
      <p class="note small">
        {t('Direkt antwortet kein Shelly: Die Firewall lässt das Dashboard nicht ins Shelly-Netz. Bis dahin geht Schalten nur über Home Assistant.')}
      </p>
    {/if}
    <ul class="list">
      {#each shown as d (d.mac)}
        {@const s = status(d)}
        <li>
          <span class="ico tone-{s.tone}"><Icon path={d.ha === false && !d.battery ? i.mdiLanDisconnect : i.mdiLanConnect} /></span>
          <div class="grow">
            <div class="name">{d.name}</div>
            <div class="muted small">
              {#each [d.model, d.host, outputs(d) && t('direkt {a}', { a: outputs(d) }), d.ignored && t('ohne Meldung')].filter(Boolean) as part, k (k)}{k ? ' · ' : ''}<span class="nw">{part}</span>{/each}
            </div>
          </div>
          <div class="right small">
            <span class="pill {s.tone === 'off' ? 'neutral' : s.tone}">{s.text}</span>
            {#if d.since}<div class="muted since" title={fmtDateTime(d.since)}>{fmtAgo(d.since)}</div>{/if}
          </div>
        </li>
      {:else}
        <li class="muted small">{t('Alle {a} Shellys mit Strom sind in Home Assistant erreichbar.', { a: devices.filter((d) => !d.battery).length })}</li>
      {/each}
    </ul>
    <div class="foot">
      <button class="link small" onclick={() => (all = !all)}>{all ? t('Nur Ausfälle zeigen') : t('Alle {length} zeigen', { length: devices.length })}</button>
      {#if data.checked}<span class="muted small">{t('geprüft {a}', { a: fmtAgo(data.checked) })}</span>{/if}
    </div>
  {/if}
</Section>

<style>
  .list { list-style: none; margin: 0; padding: 0; }
  .list li { display: flex; align-items: center; gap: 0.6rem; padding: 0.45rem 0; border-top: 1px solid var(--rule); }
  .list li:first-child { border-top: 0; }
  .grow { flex: 1; min-width: 0; }
  .name { font-weight: 640; font-stretch: 94%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .nw { white-space: nowrap; }
  .right { text-align: right; flex: none; }
  .since { margin-top: 0.15rem; }
  .note { margin: 0 0 0.5rem; color: var(--warn); }
  .foot { display: flex; justify-content: space-between; align-items: center; gap: 0.6rem; margin-top: 0.5rem; }
  .link { background: none; border: 0; padding: 0; color: var(--accent); font: inherit; cursor: pointer; text-decoration: underline; text-underline-offset: 2px; }
</style>
