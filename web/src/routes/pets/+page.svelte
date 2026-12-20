<script>
  // Pets: GPS tracker (position on the map), cat flap (inside/outside) and batteries – per pet
  // from the module "pets".
  import { items, list } from '$lib/config.svelte.js';
  import { attr, entity, isOn, name, num, st } from '$lib/ha.svelte.js';
  import { t } from '$lib/i18n.svelte.js';
  import { fmt, fmtAgo, label } from '$lib/format.js';
  import { load } from '$lib/session.svelte.js';
  import { iconPath } from '$lib/iconNames.js';
  import * as i from '$lib/icons.js';
  import Arrange from '$lib/ui/Arrange.svelte';
  import MapView from '$lib/ui/MapView.svelte';
  import PetStats from '$lib/ui/PetStats.svelte';
  import Section from '$lib/ui/Section.svelte';
  import Tile from '$lib/ui/Tile.svelte';

  const KIND = { dog: i.mdiDog, cat: i.mdiCat };
  const pets = $derived(items('pets', 'pets').map((p, n) => ({ ...p, key: `${p.name}-${n}`, path: iconPath(p.icon, KIND[p.kind] ?? i.mdiPaw) })));
  const battery = (b) => ({
    icon: b == null ? i.mdiBattery : b < 20 ? i.mdiBatteryAlert : b < 60 ? i.mdiBattery50 : i.mdiBattery,
    tone: b == null ? 'off' : b < 20 ? 'red' : b < 40 ? 'yellow' : 'green'
  });
  // Statistik: Ausflüge, die das Dashboard aus dem HA-Verlauf mitschreibt
  const RANGES = [7, 30, 90];
  let days = $state(30);
  let stats = $state(null);
  let error = $state('');
  let now = $state(Date.now());
  async function refresh() {
    try {
      stats = (await load(`/pets/stats?days=${days}`)).pets;
      now = Date.now();
      error = '';
    } catch (e) {
      error = e.message;
    }
  }
  $effect(() => {
    days;
    refresh();
    const timer = setInterval(refresh, 300_000);
    return () => clearInterval(timer);
  });
  // Kurz nach jedem Hinaus und Herein neu laden
  const signal = $derived(pets.map((p) => st(p.presence || p.tracker)).join());
  $effect(() => {
    signal;
    const timer = setTimeout(refresh, 5000);
    return () => clearTimeout(timer);
  });
  const statsOf = (p) => stats?.find((s) => s.name === p.name);

  const pos = (p) =>
    p.tracker && attr(p.tracker, 'latitude') != null
      ? [{ lat: attr(p.tracker, 'latitude'), lng: attr(p.tracker, 'longitude'), label: p.name, accuracy: attr(p.tracker, 'gps_accuracy') }]
      : [];
</script>

{#if !pets.length}
  <p class="muted">{t('Noch keine Tiere eingerichtet – unter Einstellungen → Einrichtung → Tiere.')}</p>
{/if}

<Arrange page="pets">
  {#each pets as p (p.key)}
    <Section icon={p.path} title={p.name}>
      <div class="stack-sm">
        {#if p.tracker}
          <Tile icon={p.path} tone={st(p.tracker) === 'home' ? 'green' : 'yellow'} title={p.name}
            sub="{label(st(p.tracker))} · {t('seit')} {fmtAgo(entity(p.tracker)?.last_changed)}" />
          <MapView points={pos(p)} />
        {/if}
        {#if p.presence}
          {@const since = attr(p.presence, 'since') ?? entity(p.presence)?.last_changed}
          <Tile icon={p.path} tone={isOn(p.presence) ? 'green' : 'yellow'} title={p.tracker ? t('Klappe') : p.name}
            sub="{isOn(p.presence) ? t('zuhause') : t('draußen')}{since ? ` · ${t('seit')} ${fmtAgo(since)}` : ''}" />
        {/if}
        {#each list(p.battery) as b (b)}
          {@const v = num(b)}
          <Tile {...battery(v)} title={name(b)}
            sub="{fmt(v, 0)} %{attr(b, 'voltage') ? ` · ${fmt(attr(b, 'voltage'), 2)} V` : ''}{v != null && v < 30 ? ` · ${t('bitte laden oder tauschen')}` : ''}" />
        {/each}
      </div>
    </Section>
    {#if p.presence || p.tracker}
      <Section icon={i.mdiChartBar} title={t('{name}: Statistik', { name: p.name })} id="stats-{p.key}">
        {#snippet actions()}
          <div class="seg" role="group" aria-label={t('Zeitraum')}>
            {#each RANGES as d (d)}
              <button aria-pressed={days === d} onclick={() => (days = d)}>{t('{days} T.', { days: d })}</button>
            {/each}
          </div>
        {/snippet}
        {#if error}
          <p class="problem small">{t('Statistik nicht geladen: {error}', { error })}</p>
        {:else if statsOf(p)}
          <PetStats pet={statsOf(p)} {days} {now} />
        {:else}
          <p class="empty">{t('Lädt …')}</p>
        {/if}
      </Section>
    {/if}
  {/each}
</Arrange>

<style>
  .stack-sm { display: grid; gap: 0.6rem; }
</style>
