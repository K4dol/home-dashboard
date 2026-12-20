<script>
  import { t } from '$lib/i18n.svelte.js';
  // Rechte eines Benutzers: Administrator, Schalten, Kamerabilder, sichtbare Seiten.
  // Administratoren dürfen alles – dann sind die übrigen Schalter gesetzt und gesperrt.
  // guest: Rechte für Gäste – ohne Administrator-Schalter.
  import * as i from '$lib/icons.js';
  import { pageLabel, shownPages } from '$lib/pages.js';
  import Icon from './Icon.svelte';

  let { value = $bindable(), lockAdmin = false, guest = false } = $props();

  const flags = [
    { key: 'admin', label: t('Administrator'), sub: t('Darf alles und verwaltet Benutzer'), icon: i.mdiShieldAccount, tone: 'purple' },
    { key: 'control', label: t('Schalten'), sub: t('Licht, Rollos, Geräte bedienen – sonst nur ansehen'), icon: i.mdiGestureTapButton, tone: 'accent' },
    { key: 'camera', label: t('Kamerabilder'), sub: t('Eingang, Babykamera, Staubsauger-Karte, Drucker'), icon: i.mdiCctv, tone: 'blue' }
  ];

  const admin = $derived(!!value.admin);
  const checked = (key) => admin || value[key];
  const pageOn = (key) => admin || value.pages.includes(key);

  function flip(key) {
    value[key] = !value[key];
  }

  function flipPage(key) {
    value.pages = value.pages.includes(key) ? value.pages.filter((p) => p !== key) : [...value.pages, key];
  }
</script>

<div class="perms">
  {#each guest ? flags.slice(1) : flags as f}
    {@const locked = f.key === 'admin' ? lockAdmin : admin}
    <div class="ctl">
      <span class="ico tone-{checked(f.key) ? f.tone : 'off'}"><Icon path={f.icon} /></span>
      <div>
        <div class="name">{f.label}</div>
        <div class="sub">{f.key === 'admin' && lockAdmin ? t('Eigene Rechte bleiben erhalten') : f.sub}</div>
      </div>
      <button type="button" class="switch" role="switch" aria-checked={checked(f.key)} aria-label={f.label}
        disabled={locked} onclick={() => flip(f.key)}></button>
    </div>
  {/each}

  <div class="pages">
    <div class="label">{t('Seiten')}</div>
    <div class="chips" role="group" aria-label={t('Sichtbare Seiten')}>
      {#each shownPages() as p (p.key)}
        {@const needsCamera = ['camera', 'babycam'].includes(p.key) && !checked('camera')}
        <button type="button" class="chip" aria-pressed={pageOn(p.key) && !needsCamera} disabled={admin || needsCamera}
          title={needsCamera ? t('Braucht das Recht Kamerabilder') : undefined} onclick={() => flipPage(p.key)}>
          <Icon path={p.icon} /> {pageLabel(p)}
        </button>
      {/each}
    </div>
    <p class="muted small hint">
      {admin ? t('Administratoren sehen alle Seiten.') : t('Blendet Seiten aus; geschützt sind Schalten und Kamerabilder.')}
    </p>
  </div>
</div>

<style>
  .pages { padding-top: 0.6rem; border-top: 1px solid var(--border); }
  .chips { display: flex; flex-wrap: wrap; gap: 0.4rem; margin: 0.4rem 0; }
  .chip {
    display: inline-flex; align-items: center; gap: 0.35rem;
    padding: 0.3rem 0.75rem 0.3rem 0.55rem; min-height: 2.1rem;
    border-radius: 3px; font-size: 0.87rem; font-weight: 580; font-stretch: 94%; color: var(--muted);
  }
  .chip :global(svg) { width: 1.05rem; height: 1.05rem; }
  .chip[aria-pressed='true'] { background: var(--chapter); border-color: var(--chapter); color: var(--on-chapter); }
  .chip[aria-pressed='true'] :global(svg) { color: var(--on-chapter); }
  .chip:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
  .hint { margin: 0; }
  @media (pointer: coarse) {
    .chip { min-height: 2.5rem; }
  }
</style>
