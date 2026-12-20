<script>
  import { t } from '$lib/i18n.svelte.js';
  // Energiefluss als Sankey: Quellen (PV, Akku, Netz) fließen in einen gemeinsamen Topf, aus dem
  // die Verbraucher, das Akku-Laden und die Einspeisung gespeist werden. Welche Quelle welches
  // Gerät versorgt, misst niemand – deshalb der Topf in der Mitte statt direkter Bänder.
  // „Jetzt“ nimmt die aktuellen Leistungen statt der Tageszähler.
  import { num, watts } from '$lib/ha.svelte.js';
  import { devices, deviceDays, energyDays, sum } from '$lib/energy.js';
  import { ent } from '$lib/config.svelte.js';
  import { fmt, fmtW } from '$lib/format.js';

  const RANGES = [
    { days: 0, label: t('Jetzt') },
    { days: 1, label: t('Gestern') },
    { days: 7, label: t('7 Tage') },
    { days: 30, label: t('30 Tage') }
  ];
  const BAR = 8;
  const GAP = 6;
  const MIN_SLOT = 30; // Platz für zwei Zeilen Beschriftung
  const SPAN = 220; // Höhe des Topfs in px
  const LW = 66;
  const RW = 152;

  const CAR = $derived(ent('car', 'charge_power'));
  const WP = $derived(ent('heating', 'power'));
  const DEVICES = $derived(devices());

  let days = $state(0);
  let rows = $state(null);
  let devs = $state(null);
  let error = $state('');
  let width = $state(340);
  let active = $state(null);

  async function refresh() {
    try {
      [rows, devs] = await Promise.all([energyDays(30), deviceDays(30)]);
      error = '';
    } catch (e) {
      error = e.message;
    }
  }

  $effect(() => {
    refresh();
    const timer = setInterval(refresh, 1800000);
    return () => clearInterval(timer);
  });

  const live = $derived(days === 0);

  // Gemeinsamer Aufbau für Tageswerte (kWh) und Jetzt (W); `min` blendet Stillstehendes aus
  function build({ pv, dis, imp, chg, exp, home, measured }, min) {
    const list = measured.filter((n) => n.v >= min).sort((a, b) => b.v - a.v);
    const known = list.reduce((s, n) => s + n.v, 0);
    const sinks = [
      ...list.map((n) => ({ ...n, tone: 'ink', share: true })),
      { key: 'rest', name: t('Übriges Haus'), v: Math.max(0, home - known), tone: 'ink', share: true },
      { key: 'chg', name: t('Akku laden'), v: chg, tone: 'green' },
      { key: 'exp', name: t('Einspeisung'), v: exp, tone: 'amber' }
    ].filter((n) => n.share || n.v >= min);
    const first = sinks.find((n) => !n.share);
    if (first) first.apart = true;
    const sources = [
      { key: 'pv', name: 'PV', v: pv, tone: 'amber' },
      { key: 'dis', name: t('Akku'), v: dis, tone: 'green' },
      { key: 'imp', name: t('Netz'), v: imp, tone: 'red' }
    ];
    return { sources, sinks, home, known };
  }

  function dayFlow() {
    const list = (rows ?? []).filter((r) => r.home != null).slice(-days);
    if (!list.length) return null;
    const dev = (key) => list.reduce((s, r) => s + (devs?.get(r.t)?.[key] ?? 0), 0);
    return build({
      pv: sum(list, 'pvSum'), dis: sum(list, 'dis'), imp: sum(list, 'imp'),
      chg: sum(list, 'chg'), exp: sum(list, 'exp'), home: sum(list, 'home'),
      measured: [
        { key: 'wp', name: t('Wärmepumpe'), v: sum(list, 'wp') },
        { key: 'car', name: t('Auto'), v: sum(list, 'car') },
        ...DEVICES.map((d) => ({ key: 'dev-' + d.key, name: d.name, v: dev(d.key) }))
      ]
    }, 0.05);
  }

  // evcc: Akku positiv = entlädt, Netz positiv = Bezug, Hausleistung ohne Ladepunkt
  function liveFlow() {
    const w = (id) => Math.max(0, watts(id) ?? 0);
    const bat = watts(ent('energy', 'battery_power')) ?? 0;
    const grid = watts(ent('energy', 'grid_power')) ?? 0;
    const car = Math.max(0, watts(CAR) ?? 0);
    const dev = Object.fromEntries(DEVICES.map((d) => [d.key, w(d.power)]));
    for (const d of DEVICES) if (d.in) dev[d.in] = Math.max(0, dev[d.in] - dev[d.key]);
    return build({
      pv: w(ent('energy', 'pv_power')), dis: Math.max(0, bat), imp: Math.max(0, grid),
      chg: Math.max(0, -bat), exp: Math.max(0, -grid), home: w(ent('energy', 'home_power')) + car,
      measured: [
        { key: 'wp', name: t('Wärmepumpe'), v: w(WP) },
        { key: 'car', name: t('Auto'), v: car },
        ...DEVICES.map((d) => ({ key: 'dev-' + d.key, name: d.name, v: dev[d.key] }))
      ]
    }, 5);
  }

  const flow = $derived(live ? liveFlow() : dayFlow());

  // Knoten untereinander: Balkenhöhe ∝ kWh, jeder Knoten mindestens so hoch wie seine Beschriftung
  function place(nodes, k) {
    let y = 0;
    return nodes.map((n) => {
      if (n.apart) y += GAP * 2;
      const h = n.v * k;
      const slot = Math.max(h, MIN_SLOT);
      const node = { ...n, h, y: y + (slot - h) / 2, cy: y + slot / 2 };
      y += slot + GAP;
      return node;
    });
  }

  const band = (x0, a, x1, b, h) => {
    const c = (x0 + x1) / 2;
    const d = Math.max(h, 0.8);
    return `M${x0},${a}C${c},${a} ${c},${b} ${x1},${b}L${x1},${b + d}C${c},${b + d} ${c},${a + d} ${x0},${a + d}Z`;
  };

  const g = $derived.by(() => {
    if (!flow) return null;
    const total = Math.max(sum(flow.sources, 'v'), sum(flow.sinks, 'v'), 1);
    const k = SPAN / total;
    const left = place(flow.sources, k);
    const right = place(flow.sinks, k);
    const bottom = (list) => Math.max(...list.map((n) => n.cy + Math.max(n.h, MIN_SLOT) / 2));
    const height = Math.max(bottom(left), bottom(right), SPAN) + 2;
    const xL = LW;
    const xR = Math.max(xL + 120, width - RW - BAR);
    const xM = (xL + BAR + xR) / 2 - BAR / 2;
    const top = (height - SPAN) / 2;
    let a = top;
    const inLinks = left.map((n) => {
      const l = { key: n.key, tone: n.tone, d: band(xL + BAR, n.y, xM, a, n.h) };
      a += n.h;
      return l;
    });
    let b = top;
    const outLinks = right.map((n) => {
      const l = { key: n.key, tone: n.tone, d: band(xM + BAR, b, xR, n.y, n.h) };
      b += n.h;
      return l;
    });
    return { left, right, inLinks, outLinks, height, xL, xR, xM, top, total };
  });

  const val = (v) => (live ? fmtW(v) : `${fmt(v, v < 10 ? 1 : 0)} kWh`);
  const pct = (v, of) => (of > 0 ? ` · ${fmt((v / of) * 100, 0)} %` : '');
  const toggle = (key) => (active = active === key ? null : key);
  const summary = $derived(
    flow
      ? t('Energiefluss {a}: ', { a: RANGES.find((r) => r.days === days)?.label }) +
          flow.sources.map((n) => `${n.name} ${val(n.v)}`).join(', ') +
          t('; nach ') +
          flow.sinks.map((n) => `${n.name} ${val(n.v)}`).join(', ')
      : ''
  );
</script>

<div class="top">
  <div class="seg" role="group" aria-label={t('Zeitraum Energiefluss')}>
    {#each RANGES as r}
      <button aria-pressed={days === r.days} onclick={() => (days = r.days)}>{r.label}</button>
    {/each}
  </div>
  {#if flow}
    <span class="small muted">
      {t('Haus {a} · {b} % einzeln gemessen', { a: val(flow.home), b: fmt(flow.home > 0 ? (flow.known / flow.home) * 100 : null, 0) })}
    </span>
  {/if}
</div>

{#if error && !live}
  <p class="problem small">{t('Statistik nicht geladen: {error}', { error })}</p>
{:else if g}
  <div class="wrap" bind:clientWidth={width}>
    <svg width={width} height={g.height} viewBox="0 0 {width} {g.height}" role="img" aria-label={summary}>
      {#each g.inLinks as l (l.key)}
        <path class="link tone-{l.tone}" class:dim={active && active !== l.key} d={l.d} />
      {/each}
      {#each g.outLinks as l (l.key)}
        <path class="link tone-{l.tone}" class:dim={active && active !== l.key} d={l.d} />
      {/each}
      <rect class="pot" x={g.xM} y={g.top} width={BAR} height={SPAN} />

      {#each g.left as n (n.key)}
        <g class="node tone-{n.tone}" role="button" tabindex="0" aria-label="{n.name} {val(n.v)}"
          onpointerenter={() => (active = n.key)} onpointerleave={() => (active = null)}
          onclick={() => toggle(n.key)} onkeydown={(e) => e.key === 'Enter' && toggle(n.key)}>
          <rect x={g.xL} y={n.y} width={BAR} height={Math.max(n.h, 1)} />
          <text class="name" x={g.xL - 6} y={n.cy - 3} text-anchor="end">{n.name}</text>
          <text class="num" x={g.xL - 6} y={n.cy + 11} text-anchor="end">{val(n.v)}</text>
        </g>
      {/each}
      {#each g.right as n (n.key)}
        <g class="node tone-{n.tone}" role="button" tabindex="0" aria-label="{n.name} {val(n.v)}"
          onpointerenter={() => (active = n.key)} onpointerleave={() => (active = null)}
          onclick={() => toggle(n.key)} onkeydown={(e) => e.key === 'Enter' && toggle(n.key)}>
          <rect x={g.xR} y={n.y} width={BAR} height={Math.max(n.h, 1)} />
          <text class="name" x={g.xR + BAR + 6} y={n.cy - 3}>{n.name}</text>
          <text class="num" x={g.xR + BAR + 6} y={n.cy + 11}>{val(n.v)}{n.share ? pct(n.v, flow.home) : ''}</text>
        </g>
      {/each}
    </svg>
  </div>
  <p class="small muted note">
    {t('Links die Quellen, rechts wohin der Strom {a}; % = Anteil am Hausverbrauch. {b} Welche Quelle welches Gerät versorgt, ist nicht messbar. Übriges Haus = nicht einzeln gemessen, mit Wandlungsverlusten.', { a: live ? t('gerade fließt') : 'ging', b: live ? t('Geräte unter 5 W sind ausgeblendet.') : '' })}
  </p>
{/if}

<style>
  .top { display: flex; flex-wrap: wrap; align-items: center; gap: 0.4rem 0.8rem; margin-bottom: 0.6rem; }
  .seg button { padding-inline: 0.7rem; font-size: 0.85rem; }
  .wrap { width: 100%; }
  svg { display: block; overflow: visible; }
  .tone-ink { --tone: var(--muted); }
  .link { fill: var(--tone); opacity: 0.3; transition: opacity 0.15s var(--ease-out); }
  .link.dim { opacity: 0.08; }
  .pot { fill: var(--text); }
  .node { cursor: pointer; outline: none; }
  .node rect { fill: var(--tone); }
  .tone-ink rect { fill: var(--text); }
  .node:focus-visible rect { stroke: var(--text); stroke-width: 2; }
  text { fill: var(--text); font-variant-numeric: tabular-nums; }
  .name { font-size: 11.5px; fill: var(--muted); }
  .num { font-size: 12.5px; font-weight: 680; font-stretch: 88%; }
  .note { margin: 0.5rem 0 0.9rem; }
</style>
