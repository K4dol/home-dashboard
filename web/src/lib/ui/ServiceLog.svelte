<script>
  import { t } from '$lib/i18n.svelte.js';
  // Journal der Dienste im LXC (Dashboard, Kamera-Live), nur für Admins
  import { getLogs, Unauthorized } from '$lib/api.js';
  import * as i from '$lib/icons.js';
  import { session } from '$lib/session.svelte.js';
  import Icon from './Icon.svelte';

  const LEVELS = [['info', t('Alles')], ['warning', t('Warnungen')], ['error', t('Fehler')]];
  const LIMIT = 300;
  const stamp = new Intl.DateTimeFormat('de-AT', {
    day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit', second: '2-digit'
  });

  let units = $state({ homedash: 'Dashboard', go2rtc: t('Kamera-Live') });
  let unit = $state('homedash');
  let level = $state('info');
  let noisy = $state(false);
  let q = $state('');
  let entries = $state([]);
  let loaded = $state(false);
  let busy = $state(false);
  let error = $state('');
  let seq = 0;

  async function load() {
    const mine = ++seq;
    busy = true;
    error = '';
    try {
      const r = await getLogs({ unit, level, quiet: !noisy, q: q.trim(), limit: LIMIT });
      if (mine !== seq) return;
      units = r.units;
      entries = r.entries;
    } catch (e) {
      if (mine !== seq) return;
      if (e instanceof Unauthorized) session.user = null;
      error = e.message;
      entries = [];
    }
    busy = false;
    loaded = true;
  }

  // Neu laden bei jeder Auswahl; die Suche erst, wenn das Tippen kurz ruht
  $effect(() => {
    void [unit, level, noisy];
    load();
  });

  let timer;
  function search() {
    clearTimeout(timer);
    timer = setTimeout(load, 400);
  }
</script>

<div class="controls">
  <div class="seg" role="group" aria-label={t('Dienst')}>
    {#each Object.entries(units) as [key, text] (key)}
      <button aria-pressed={unit === key} onclick={() => (unit = key)}>{text}</button>
    {/each}
  </div>
  <div class="seg" role="group" aria-label={t('Stufe')}>
    {#each LEVELS as [key, text] (key)}
      <button aria-pressed={level === key} onclick={() => (level = key)}>{text}</button>
    {/each}
  </div>
  <label class="check">
    <input type="checkbox" bind:checked={noisy} />
    <span class="small">{t('Zugriffe zeigen')}</span>
  </label>
  <div class="find">
    <input type="search" bind:value={q} oninput={search} placeholder={t('Suchen …')} aria-label={t('Im Protokoll suchen')} maxlength="100" />
    <button class="icon" onclick={load} disabled={busy} aria-label={t('Neu laden')}><Icon path={i.mdiRefresh} /></button>
  </div>
</div>

{#if error}
  <p class="problem" role="alert">{error}</p>
{:else if !loaded}
  <p class="empty">{t('Lade Protokoll …')}</p>
{:else if !entries.length}
  <p class="empty">{t('Keine Einträge.')}</p>
{:else}
  <p class="muted small count">
    {t('{a}, neueste oben', { a: entries.length === LIMIT ? t('Die letzten {LIMIT} Einträge', { LIMIT }) : t('{length} Einträge', { length: entries.length }) })}
  </p>
  <ol class="log" aria-busy={busy}>
    {#each entries as e, n (n)}
      <li class="lv-{e.level}">
        <time class="num" datetime={e.time}>{stamp.format(new Date(e.time))}</time>
        {#if e.level === 'error'}<span class="pill red">{t('Fehler')}</span>
        {:else if e.level === 'warning'}<span class="pill yellow">{t('Warnung')}</span>{/if}
        <span class="src">{e.source}</span>
        <span class="text">{e.text}</span>
      </li>
    {/each}
  </ol>
{/if}

<style>
  .controls { display: flex; flex-wrap: wrap; gap: 0.5rem 0.75rem; align-items: center; margin-bottom: 0.5rem; }
  .seg button { padding-inline: 0.75rem; }
  .check { display: inline-flex; align-items: center; gap: 0.4rem; }
  .check input { min-height: 0; width: 1.05rem; height: 1.05rem; }
  .find { display: flex; gap: 0.5rem; flex: 1 1 14rem; }
  .find input { flex: 1; min-width: 0; }
  .icon { display: inline-grid; place-items: center; padding-inline: 0.6rem; }
  .icon :global(svg) { width: 1.15rem; height: 1.15rem; }
  .count { margin: 0 0 0.35rem; }
  .log {
    list-style: none; margin: 0; padding: 0;
    max-height: 70vh; overflow: auto;
    border-top: 1px solid var(--rule);
    font-size: 0.82rem; line-height: 1.45;
  }
  .text, li time { font-family: ui-monospace, 'SF Mono', 'Cascadia Mono', Menlo, monospace; font-size: 0.95em; }
  .log[aria-busy='true'] { opacity: 0.6; }
  li { padding: 0.35rem 0; border-bottom: 1px solid var(--rule); }
  li time, .src { color: var(--muted); margin-right: 0.5rem; }
  .src { font-weight: 600; }
  .pill { margin-right: 0.5rem; }
  .text { white-space: pre-wrap; overflow-wrap: anywhere; }
  .lv-error .text { color: var(--red); }
</style>
