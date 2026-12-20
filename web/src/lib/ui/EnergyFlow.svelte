<script>
  // Energiefluss: PV, Netz, Hausakku und Auto rund ums Haus. Punkte laufen in Flussrichtung.
  import { num, watts } from '$lib/ha.svelte.js';
  import { ent } from '$lib/config.svelte.js';
  import { t } from '$lib/i18n.svelte.js';
  import { fmtW } from '$lib/format.js';
  import { mdiCarElectric, mdiHome, mdiHomeBattery, mdiSolarPowerVariant, mdiTransmissionTower } from '$lib/icons.js';

  const pv = $derived(watts(ent('energy', 'pv_power')) ?? 0);
  const home = $derived(watts(ent('energy', 'home_power')) ?? 0);
  const grid = $derived(watts(ent('energy', 'grid_power')) ?? 0); // + Bezug, − Einspeisung
  const bat = $derived(watts(ent('energy', 'battery_power')) ?? 0); // + Entladen, − Laden
  const soc = $derived(num(ent('energy', 'battery_soc')));
  const car = $derived(watts(ent('car', 'charge_power')) ?? 0);
  const carSoc = $derived(num(ent('car', 'soc')));

  const MIN = 20; // darunter gilt als Stillstand
  // Only what is configured gets a node (no battery, no car … = no circle)
  const ROLE = $derived({
    pv: ent('energy', 'pv_power'),
    grid: ent('energy', 'grid_power'),
    bat: ent('energy', 'battery_power') || ent('energy', 'battery_soc'),
    car: ent('car', 'charge_power') || ent('car', 'soc')
  });
  // dir: +1 = zum Haus hin, −1 = vom Haus weg
  const nodes = $derived([
    { key: 'pv', x: 150, y: 60, icon: mdiSolarPowerVariant, tone: 'amber', label: 'PV', value: pv, dir: pv > MIN ? 1 : 0 },
    { key: 'grid', x: 40, y: 140, icon: mdiTransmissionTower, tone: grid > MIN ? 'red' : 'green', label: grid < -MIN ? t('Einspeisung') : t('Netz'),
      value: Math.abs(grid), dir: grid > MIN ? 1 : grid < -MIN ? -1 : 0 },
    { key: 'bat', x: 150, y: 220, icon: mdiHomeBattery, tone: 'green', label: soc != null ? t('Akku {a} %', { a: Math.round(soc) }) : t('Akku'),
      value: Math.abs(bat), dir: bat > MIN ? 1 : bat < -MIN ? -1 : 0 },
    { key: 'car', x: 260, y: 140, icon: mdiCarElectric, tone: 'blue', label: carSoc != null ? t('Auto {a} %', { a: Math.round(carSoc) }) : t('Auto'),
      value: car, dir: car > MIN ? -1 : 0 }
  ].filter((n) => ROLE[n.key]));
  const H = { x: 150, y: 140 };
</script>

<svg viewBox="0 0 300 280" role="img" aria-label={t('Energiefluss: PV {a}, Haus {b}, Netz {c}, Akku {d}', { a: fmtW(pv), b: fmtW(home), c: fmtW(grid), d: fmtW(bat) })}>
  {#each nodes as n (n.key)}
    <line x1={n.x} y1={n.y} x2={H.x} y2={H.y} class="wire" />
    {#if n.dir}
      <line x1={n.dir > 0 ? n.x : H.x} y1={n.dir > 0 ? n.y : H.y} x2={n.dir > 0 ? H.x : n.x} y2={n.dir > 0 ? H.y : n.y}
        class="flow tone-{n.tone}" style="animation-duration: {Math.max(0.6, 3 - Math.log10(Math.max(n.value, 10)) * 0.7)}s" />
    {/if}
  {/each}
  {#each nodes as n (n.key)}
    <g class="node tone-{n.dir ? n.tone : 'off'}" transform="translate({n.x} {n.y})">
      <circle r="22" />
      <path d={n.icon} transform="translate(-12 -12)" />
      <text y={n.key === 'pv' ? -30 : 38} class="val">{fmtW(n.value)}</text>
      <text y={n.key === 'pv' ? -45 : 52} class="lbl">{n.label}</text>
    </g>
  {/each}
  <g class="node home tone-accent" transform="translate({H.x} {H.y})">
    <circle r="27" />
    <path d={mdiHome} transform="translate(-12 -16)" />
    <text y="16" class="val small">{fmtW(home)}</text>
  </g>
</svg>

<style>
  svg { width: 100%; max-width: 420px; display: block; margin: 0 auto; }
  .wire { stroke: var(--border); stroke-width: 3; }
  .flow { stroke: var(--tone); stroke-width: 3; stroke-dasharray: 2 10; stroke-linecap: round; animation: run linear infinite; }
  @keyframes run { to { stroke-dashoffset: -24; } }
  .node circle { fill: var(--tone-bg); stroke: var(--surface); stroke-width: 3; }
  .node path { fill: var(--tone); }
  .home circle { stroke: var(--accent); stroke-width: 2; }
  text { text-anchor: middle; fill: var(--text); font-variant-numeric: tabular-nums; }
  .val { font-size: 13px; font-weight: 700; }
  .val.small { font-size: 10px; }
  .lbl { font-size: 10.5px; fill: var(--muted); }
  @media (prefers-reduced-motion: reduce) {
    .flow { animation: none; stroke-dasharray: none; }
  }
</style>
