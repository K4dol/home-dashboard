<script>
  import { t } from '$lib/i18n.svelte.js';
  // Gastzugang (nur Administratoren): QR-Code zum Ausdrucken, Code erneuern, Rechte der Gäste.
  // Wer den Code scannt, ist für `hours` Stunden als Gast angemeldet; ein neuer Scan verlängert.
  import { renderSVG } from 'uqr';
  import { getGuest, rotateGuest, Unauthorized, updateGuest } from '$lib/api.js';
  import { fmtDate, fmtDateTime } from '$lib/format.js';
  import * as i from '$lib/icons.js';
  import { guestLink, session } from '$lib/session.svelte.js';
  import Icon from './Icon.svelte';
  import PermissionsForm from './PermissionsForm.svelte';
  import Section from './Section.svelte';

  let guest = $state(null);
  let perms = $state(null);
  let error = $state('');
  let note = $state('');
  let busy = $state(false);
  let confirmRotate = $state(false);

  const link = $derived(guest ? guestLink(guest.token) : '');
  const qr = $derived(link ? renderSVG(link, { ecc: 'M', border: 2 }) : '');

  function take(g) {
    guest = g;
    perms = { control: g.control, camera: g.camera, pages: [...g.pages] };
  }

  async function run(fn) {
    busy = true;
    error = '';
    note = '';
    try {
      take(await fn());
      return true;
    } catch (e) {
      if (e instanceof Unauthorized) session.user = null;
      error = e.message;
      return false;
    } finally {
      busy = false;
    }
  }

  $effect(() => {
    run(getGuest);
  });

  async function setEnabled() {
    const on = !guest.enabled;
    if (await run(() => updateGuest({ ...perms, enabled: on }))) {
      note = on ? t('Gastzugang an. Der ausgedruckte Code gilt wieder.') : t('Gastzugang aus. Alle Gäste sind abgemeldet.');
    }
  }

  async function savePerms() {
    if (await run(() => updateGuest({ ...perms, enabled: guest.enabled }))) {
      note = t('Rechte gespeichert. Sie gelten sofort, auch für angemeldete Gäste.');
    }
  }

  async function rotate() {
    // Erneuern erst nach zweitem Tippen: der Ausdruck am Kühlschrank gilt danach nicht mehr
    if (!confirmRotate) {
      confirmRotate = true;
      setTimeout(() => (confirmRotate = false), 4000);
      return;
    }
    confirmRotate = false;
    if (await run(rotateGuest)) note = t('Neuer Code. Bitte neu ausdrucken – der alte gilt nicht mehr, alle Gäste sind abgemeldet.');
  }

  function print() {
    const root = document.documentElement;
    root.dataset.print = 'qr';
    addEventListener('afterprint', () => delete root.dataset.print, { once: true });
    window.print();
  }
</script>

<Section icon={i.mdiQrcode} title={t('Gastzugang')}>
  {#if !guest}
    {#if error}<p class="problem" role="alert">{error}</p>{:else}<p class="empty">{t('Lade Gastzugang …')}</p>{/if}
  {:else}
    <div class="ctl">
      <span class="ico tone-{guest.enabled ? 'accent' : 'off'}"><Icon path={i.mdiAccountClock} /></span>
      <div>
        <div class="name">{t('Anmeldung per QR-Code')}</div>
        <div class="sub">{guest.enabled ? t('Ein Scan gilt {hours} Stunden, nochmal scannen verlängert', { hours: guest.hours }) : t('Aus – der Code meldet niemanden an')}</div>
      </div>
      <button type="button" class="switch" role="switch" aria-checked={guest.enabled} aria-label={t('Gastzugang')}
        disabled={busy} onclick={setEnabled}></button>
    </div>

    {#if guest.enabled}
      <div class="code">
        <div class="sheet">
          <div class="print-only band"><span class="mark">{t('Zuhause')}</span><span class="stamp">{t('Gast')}</span></div>
          <p class="print-only title">{t('Gastzugang')}</p>
          <p class="print-only lead">{t('Mit der Handykamera scannen.')}</p>
          <div class="qr" role="img" aria-label={t('QR-Code für den Gastzugang')}>
            {@html qr}
            <svg class="aim" viewBox="0 0 120 120" aria-hidden="true">
              <path d="M1 22V1h21M98 1h21v21M119 98v21H98M22 119H1V98" />
            </svg>
          </div>
          <p class="print-only note">{t('Gilt {hours} Stunden – danach einfach nochmal scannen.', { hours: guest.hours })}</p>
          <div class="print-only foot">
            <span>{t('Erstellt {a}', { a: fmtDate(guest.created * 1000) })}</span>
            <span class="chapters" aria-hidden="true"><i></i><i></i><i></i><i></i><i></i><i></i></span>
          </div>
        </div>
        <div class="about">
          <p class="small muted">{t('Erstellt {a}. Wer den Code scannt, sieht nur, was unten freigegeben ist.', { a: fmtDateTime(guest.created * 1000) })}</p>
          <div class="buttons">
            <button type="button" onclick={print}><Icon path={i.mdiPrinter} /> {t('Drucken')}</button>
            <button type="button" class={confirmRotate ? 'danger' : ''} disabled={busy} onclick={rotate}>
              <Icon path={i.mdiRefresh} /> {confirmRotate ? t('Wirklich erneuern') : t('Code erneuern')}
            </button>
          </div>
          {#if confirmRotate}<p class="small muted">{t('Der Ausdruck gilt dann nicht mehr und alle Gäste werden abgemeldet.')}</p>{/if}
        </div>
      </div>
    {/if}

    <div class="perms">
      <h3 class="label">{t('Was Gäste dürfen')}</h3>
      <PermissionsForm bind:value={perms} guest />
      <div class="buttons">
        <button class="primary" disabled={busy} onclick={savePerms}>{t('Rechte speichern')}</button>
      </div>
    </div>

    {#if error}<p class="problem" role="alert">{error}</p>{/if}
    {#if note}<p class="ok" role="status">{note}</p>{/if}
  {/if}
</Section>

<style>
  .code { display: grid; grid-template-columns: 9.5rem 1fr; gap: 1rem; align-items: start; padding: 0.75rem 0; border-top: 1px solid var(--rule); }
  /* Immer schwarz auf weiß, auch im dunklen Design – sonst liest die Kamera es schlecht */
  .qr { background: #fff; border-radius: 3px; line-height: 0; }
  .qr :global(svg) { width: 100%; height: auto; }
  .about { display: grid; gap: 0.6rem; }
  .about p { margin: 0; }
  .buttons { display: flex; gap: 0.5rem; flex-wrap: wrap; }
  .perms .buttons { justify-content: flex-end; margin-top: 0.5rem; }
  .buttons button { display: inline-flex; align-items: center; gap: 0.35rem; }
  .buttons :global(svg) { width: 1.1rem; height: 1.1rem; }
  .perms { display: grid; gap: 0.4rem; padding-top: 0.75rem; border-top: 1px solid var(--rule); }
  h3.label { margin: 0; font-weight: 600; }
  .ok { color: var(--green); margin: 0.6rem 0 0; }
  .problem { margin: 0.6rem 0 0; }
  .print-only, .aim { display: none; }

  @media (max-width: 420px) {
    .code { grid-template-columns: 1fr; }
    .qr { width: min(14rem, 100%); }
  }

  /* Drucken: ein Blatt für den Kühlschrank im Hausdesign – Kopfband in Ziegel wie die Kopfzeile,
     Code mit Sucherecken, unten die Kapitelfarben. Papier ist immer hell, daher feste helle Werte
     statt der Tokens (die im dunklen Design dunkel wären).
     Alles außer dem Weg zum Blatt fällt aus dem Layout, sonst druckt der Rest der Seite leere
     Folgeseiten. Das SVG kommt per {@html} und trägt keine Svelte-Klasse – daher global. */
  @media print {
    :global(:root[data-print='qr'] body *:not(:has(.sheet), .sheet, .sheet *)) { display: none; }
    :global(:root[data-print='qr'] body *:has(.sheet)) { min-height: 0; height: auto; margin: 0; padding: 0; }
    /* Im dunklen Design malt der Browser sonst den Seitenrand dunkel */
    :global(:root[data-print='qr']) { color-scheme: light; }
    :global(:root[data-print='qr']), :global(:root[data-print='qr'] body) { background: #fff; }
    :global(:root[data-print='qr']) .sheet {
      --ziegel: #b9442c; --ink: #16140f; --muted: #5f5b53; --rule: #dedbd4;
      position: fixed; inset: 0;
      display: grid; grid-template-rows: auto 1fr auto auto auto 1fr auto; justify-items: center;
      background: #fff; color: var(--ink); text-align: center;
      font-family: var(--font); font-size: 13pt; line-height: 1.35;
      print-color-adjust: exact; -webkit-print-color-adjust: exact;
    }
    .print-only { display: block; margin: 0; }

    .band {
      grid-row: 1; justify-self: stretch;
      display: flex; align-items: center; justify-content: space-between;
      padding: 0 9mm; height: 24mm;
      background: var(--ziegel); color: #fff;
    }
    .mark { font-size: 26pt; font-weight: 800; font-stretch: 75%; letter-spacing: 0.01em; text-transform: uppercase; }
    .stamp {
      font-size: 11pt; font-weight: 750; font-stretch: 80%; letter-spacing: 0.12em; text-transform: uppercase;
      padding: 0.15em 0.55em 0.1em; border: 1.5pt solid currentColor; border-radius: 2px;
    }

    .title {
      grid-row: 3;
      font-size: 46pt; font-weight: 800; font-stretch: 75%; letter-spacing: -0.012em; line-height: 1;
    }
    .lead { grid-row: 4; margin-top: 4mm; font-size: 16pt; font-weight: 600; font-stretch: 92%; }

    /* Sucherecken in Ziegel: hier die Kamera draufhalten */
    .sheet .qr {
      grid-row: 5; position: relative; width: 10.5cm; margin: 14mm 0 10mm; border-radius: 0;
    }
    .sheet .qr .aim {
      display: block; position: absolute; inset: -6mm; width: auto; height: auto;
      fill: none; stroke: var(--ziegel); stroke-width: 1.6;
    }

    .note { grid-row: 6; align-self: start; color: var(--muted); max-width: 12cm; text-wrap: balance; }

    .foot {
      grid-row: 7; justify-self: stretch;
      display: flex; align-items: center; justify-content: space-between; gap: 6mm;
      padding: 4mm 9mm 2mm; border-top: 0.5pt solid var(--rule);
      color: var(--muted); font-size: 10pt; font-variant-numeric: tabular-nums;
    }
    .chapters { display: flex; }
    .chapters i { width: 9mm; height: 4mm; }
    .chapters i:nth-child(1) { background: #b9442c; }
    .chapters i:nth-child(2) { background: #7a3a72; }
    .chapters i:nth-child(3) { background: #e8b923; }
    .chapters i:nth-child(4) { background: #34408a; }
    .chapters i:nth-child(5) { background: #3d7a3c; }
    .chapters i:nth-child(6) { background: #3a3833; }
  }
</style>
