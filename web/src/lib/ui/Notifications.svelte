<script>
  import { t } from '$lib/i18n.svelte.js';
  // Meldungen für genau dieses Gerät ein- und ausschalten
  import * as i from '$lib/icons.js';
  import { notifyIcon } from '$lib/notify.js';
  import { pushState, pushSupport, sendTestPush, setPushEvents } from '$lib/push.js';
  import Icon from './Icon.svelte';

  const support = pushSupport();

  let available = $state([]);
  let events = $state([]);
  let loaded = $state(false);
  let busy = $state(false);
  let error = $state('');
  let note = $state('');

  $effect(() => {
    if (support !== 'ok') return;
    pushState()
      .then((s) => ((available = s.available), (events = s.events), (loaded = true)))
      .catch((e) => (error = e.message));
  });

  async function flip(kind) {
    error = '';
    note = '';
    busy = true;
    const next = events.includes(kind) ? events.filter((k) => k !== kind) : [...events, kind];
    try {
      events = await setPushEvents(next);
    } catch (e) {
      error = e.message;
    }
    busy = false;
  }

  async function test() {
    error = '';
    note = '';
    busy = true;
    try {
      await sendTestPush();
      note = t('Testmeldung verschickt – sie sollte gleich erscheinen.');
    } catch (e) {
      error = e.message;
    }
    busy = false;
  }
</script>

{#if support === 'ios-install'}
  <p class="muted small">
    {t('Am iPhone kommen Meldungen nur in der Web-App: in Safari auf')} <b>{t('Teilen → Zum Home-Bildschirm')}</b>{t(', dann von dort öffnen und hier einschalten.')}
  </p>
{:else if support === 'insecure'}
  <p class="muted small">{t('Meldungen gehen nur über HTTPS.')}</p>
{:else if support === 'unsupported'}
  <p class="muted small">{t('Dieser Browser kann keine Meldungen empfangen.')}</p>
{:else}
  <p class="muted small lead">{t('Gilt nur für dieses Gerät. Ein Tippen öffnet die passende Seite, Kamera-Meldungen kommen mit Standbild.')}</p>
  {#each available as ev (ev.kind)}
    {@const on = events.includes(ev.kind)}
    <div class="ctl">
      <span class="ico tone-{on ? 'accent' : 'off'}"><Icon path={notifyIcon(ev.kind, ev.icon)} /></span>
      <div>
        <div class="name">{ev.title}</div>
        <div class="sub info">{ev.info || (on ? t('Meldung an') : t('Keine Meldung'))}</div>
      </div>
      <button class="switch" role="switch" aria-checked={on} aria-label={ev.title} disabled={busy || !loaded} onclick={() => flip(ev.kind)}></button>
    </div>
  {/each}
  {#if events.length}
    <div class="row actions"><button onclick={test} disabled={busy}><Icon path={i.mdiBellOutline} /> {t('Testmeldung')}</button></div>
  {/if}
  {#if error}<p class="problem" role="alert">{error}</p>{/if}
  {#if note}<p class="ok" role="status">{note}</p>{/if}
{/if}

<style>
  .lead { margin: 0 0 0.3rem; }
  /* Was der Schalter meldet: darf umbrechen, Zahlen normal statt Tabellenziffern */
  .info { font-variant-numeric: normal; line-height: 1.35; margin-top: 0.1rem; text-wrap: pretty; }
  .actions { margin-top: 0.5rem; }
  .ok { color: var(--green); margin: 0.4rem 0 0; }
  .actions button { display: inline-flex; align-items: center; gap: 0.4rem; }
  .actions :global(svg) { width: 1.1rem; height: 1.1rem; }
</style>
