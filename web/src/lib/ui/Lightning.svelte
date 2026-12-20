<script>
  import { t } from '$lib/i18n.svelte.js';
  // Blitze (z. B. Ecowitt WH57): Kennzahlen, Lage (Gewitter aktiv, kommt näher, zieht ab) und eine Zeitachse
  // mit der Entfernung jeder Meldung. Jede neue Zeit des letzten Blitzes ist eine Meldung; der
  // Zähler sagt, wie viele Blitze darin stecken. Der WH57 misst nur die Entfernung, keine Richtung.
  import { untrack } from 'svelte';
  import { num, st } from '$lib/ha.svelte.js';
  import { fmt, fmtAgo, fmtClock, fmtDay } from '$lib/format.js';
  import { load } from '$lib/session.svelte.js';

  // Entities: time of the last strike, its distance, and (optional) a strike counter
  let { last: LAST, distance: DIST, count: COUNT } = $props();
  // So lange gilt ein Gewitter als aktiv
  const ACTIVE_MIN = 30;
  // Bis hierher reicht der Sensor
  const RANGE_KM = 40;
  const NEAR_KM = 10;
  const RANGES = [
    { hours: 3, label: '3 h' },
    { hours: 24, label: '24 h' },
    { hours: 72, label: t('3 Tage') }
  ];

  let hours = $state(24);
  let picked = false;
  let strikes = $state([]);
  let error = $state('');
  let now = $state(Date.now());
  let range = $state({ start: Date.now() - 864e5, end: Date.now() });

  const lastTime = $derived(Date.parse(st(LAST)));
  const hasLast = $derived(Number.isFinite(lastTime));
  const ageMin = $derived(hasLast ? (now - lastTime) / 6e4 : null);
  const active = $derived(ageMin != null && ageMin < ACTIVE_MIN);

  // Zustand bis kurz nach t (Entfernung und Zähler kommen im selben Datenpaket)
  function at(rows, t) {
    let v = null;
    for (const p of rows) {
      if (p.t <= t + 5000) v = p.v;
      else break;
    }
    return v;
  }
  function before(rows, t) {
    let v = null;
    for (const p of rows) {
      if (p.t < t - 2000) v = p.v;
      else break;
    }
    return v;
  }
  const numbers = (rows = []) =>
    rows.map((p) => ({ t: Date.parse(p.t), v: parseFloat(p.s) })).filter((p) => Number.isFinite(p.v));

  async function refresh() {
    try {
      const data = await load(`/history?entity_id=${[LAST, DIST, COUNT].filter(Boolean).join(',')}&hours=${hours}`);
      const dist = numbers(data[DIST]);
      const count = numbers(data[COUNT]);
      const start = Date.now() - hours * 36e5;
      const seen = new Set();
      const out = [];
      for (const p of data[LAST] ?? []) {
        const t = Date.parse(p.s);
        // Nach einem Neustart von HA kommt derselbe Zeitpunkt nochmal – kein neuer Blitz
        if (!Number.isFinite(t) || seen.has(p.s)) continue;
        seen.add(p.s);
        if (t < start) continue;
        const changed = Date.parse(p.t);
        const km = at(dist, changed);
        const c = at(count, changed);
        const prev = before(count, changed);
        // Zähler gestiegen: so viele Blitze; um Mitternacht zurückgesetzt: alle seither
        let n = 1;
        if (c != null && prev != null) n = c > prev ? c - prev : c < prev && c > 0 ? c : 1;
        if (km != null) out.push({ t, km, n });
      }
      strikes = out;
      range = { start, end: Date.now() };
      error = '';
    } catch (e) {
      error = e.message;
    }
  }

  // Beim ersten Laden: mitten im Gewitter gleich die letzten 3 Stunden zeigen
  $effect(() => {
    if (!picked && hasLast) {
      picked = true;
      if (Date.now() - lastTime < 3 * 36e5) hours = 3;
    }
  });

  $effect(() => {
    hours;
    untrack(refresh);
    const timer = setInterval(refresh, 300000);
    return () => clearInterval(timer);
  });

  // Neuer Blitz: kurz warten, bis Entfernung und Zähler auch da sind
  $effect(() => {
    if (!hasLast) return;
    lastTime;
    const t = setTimeout(refresh, 4000);
    return () => clearTimeout(t);
  });

  $effect(() => {
    const timer = setInterval(() => (now = Date.now()), 30000);
    return () => clearInterval(timer);
  });

  // Lage aus den Meldungen der letzten Stunde: erste gegen letzte Entfernung
  const trend = $derived.by(() => {
    if (!active) return null;
    const recent = strikes.filter((s) => s.t > now - 36e5);
    if (recent.length < 2) return null;
    const d = recent.at(-1).km - recent[0].km;
    if (d <= -3) return { text: t('kommt näher'), tone: 'red' };
    if (d >= 3) return { text: t('zieht ab'), tone: 'green' };
    return { text: t('bleibt gleich weit'), tone: 'yellow' };
  });
  const nearest = $derived(strikes.length ? Math.min(...strikes.map((s) => s.km)) : null);
  const total = $derived(strikes.reduce((a, s) => a + s.n, 0));

  // ---- Zeitachse ----------------------------------------------------------------------------
  let width = $state(0);
  const height = 170;
  const P = { l: 44, r: 10, t: 10, b: 22 };
  const top = $derived(Math.max(RANGE_KM, ...strikes.map((s) => s.km)));
  const iw = $derived(Math.max(10, width - P.l - P.r));
  const ih = height - P.t - P.b;
  const x = (t) => P.l + ((t - range.start) / (range.end - range.start || 1)) * iw;
  // 0 km unten: ein Gewitter, das näher kommt, sinkt zum Haus hin
  const y = (km) => P.t + (1 - km / top) * ih;
  const kmTicks = $derived(Array.from({ length: Math.floor(top / 10) + 1 }, (_, k) => k * 10));
  const timeTicks = $derived.by(() => {
    const stepH = hours <= 3 ? 0.5 : hours <= 24 ? 6 : 24;
    const step = stepH * 36e5;
    const out = [];
    const d = new Date(range.start);
    d.setMinutes(stepH < 1 ? Math.ceil(d.getMinutes() / 30) * 30 : 0, 0, 0);
    if (stepH >= 1) d.setHours(Math.ceil(d.getHours() / stepH) * stepH);
    for (let t = d.getTime(); t <= range.end; t += step) if (t >= range.start) out.push(t);
    const every = Math.ceil(out.length / Math.max(2, Math.floor(iw / 56)));
    return out.filter((_, i) => i % every === 0);
  });
  const tickLabel = (t) => (hours > 24 ? fmtDay(t) : fmtClock(t));
  const radius = (n) => Math.min(9, 3.5 + 1.6 * Math.sqrt(n - 1));
  const color = (km) => (km <= NEAR_KM ? 'var(--critical)' : 'var(--s1)');

  let hover = $state(null);
  function move(e) {
    const r = e.currentTarget.getBoundingClientRect();
    const mx = e.clientX - r.left;
    const my = e.clientY - r.top;
    let best = null;
    let d = 30 ** 2;
    for (const s of strikes) {
      const dd = (x(s.t) - mx) ** 2 + (y(s.km) - my) ** 2;
      if (dd < d) [best, d] = [s, dd];
    }
    hover = best;
  }
  const tipLeft = $derived(hover ? Math.min(Math.max(x(hover.t) - 70, 0), Math.max(0, width - 150)) : 0);
  const summary = $derived(
    strikes.length
      ? t('{total} Blitze in {hours} Stunden, der nächste {a} km entfernt', { total, hours, a: fmt(nearest, 0) })
      : t('Keine Blitze in {hours} Stunden', { hours })
  );
</script>

<div class="state">
  {#if active}
    <span class="pill red">{t('Gewitter')}</span>
    {#if trend}<span class="pill {trend.tone}">{trend.text}</span>{/if}
  {:else}
    <span class="pill neutral">{t('Kein Gewitter')}</span>
  {/if}
</div>

<div class="values">
  <div>
    <div class="label">{t('Letzter Blitz')}</div>
    <div class="v">{hasLast ? fmtAgo(lastTime) : '–'}</div>
    {#if hasLast}<div class="small muted">{ageMin < 1440 ? fmtClock(lastTime) : fmtDay(lastTime)}</div>{/if}
  </div>
  <div>
    <div class="label">{t('Entfernung')}</div>
    <div class="v">{fmt(num(DIST), 0)} km</div>
  </div>
  <div>
    <div class="label">{t('Blitze heute')}</div>
    <div class="v">{fmt(num(COUNT), 0)}</div>
  </div>
  <div>
    <div class="label">{t('Am nächsten')}</div>
    <div class="v">{nearest == null ? '–' : `${fmt(nearest, 0)} km`}</div>
  </div>
</div>

<div class="top">
  <span class="label">{t('Entfernung je Meldung')}</span>
  <div class="seg" role="group" aria-label={t('Zeitraum Blitze')}>
    {#each RANGES as r}
      <button aria-pressed={hours === r.hours} onclick={() => ((hours = r.hours), (picked = true))}>{r.label}</button>
    {/each}
  </div>
</div>

{#if error}
  <p class="problem small">{t('Verlauf nicht geladen: {error}', { error })}</p>
{:else}
  <div class="chart" bind:clientWidth={width} style="height: {height}px">
    {#if width}
      <svg {width} {height} role="img" aria-label={summary} onpointermove={move} onpointerleave={() => (hover = null)}>
        <rect class="near" x={P.l} y={y(NEAR_KM)} width={iw} height={y(0) - y(NEAR_KM)} />
        {#each kmTicks as v}
          <line class="grid" x1={P.l} x2={width - P.r} y1={y(v)} y2={y(v)} />
          <text class="ax" x={P.l - 6} y={y(v) + 4} text-anchor="end">{v} km</text>
        {/each}
        {#each timeTicks as t}
          <text class="ax" x={x(t)} y={height - 5} text-anchor="middle">{tickLabel(t)}</text>
        {/each}
        {#each strikes as s, k (s.t)}
          {@const last = k === strikes.length - 1}
          {#if last && active}
            <circle class="pulse" cx={x(s.t)} cy={y(s.km)} r={radius(s.n) + 5} stroke={color(s.km)} />
          {/if}
          <circle cx={x(s.t)} cy={y(s.km)} r={hover === s ? radius(s.n) + 1.5 : radius(s.n)} fill={color(s.km)}
            opacity={hover && hover !== s ? 0.35 : 0.85} stroke="var(--surface)" stroke-width="1" />
        {/each}
        <rect x={P.l} y={P.t} width={iw} height={ih} fill="transparent" />
      </svg>
      {#if !strikes.length}
        <p class="none muted small">{t('Keine Blitze in diesem Zeitraum.')}</p>
      {/if}
      {#if hover}
        <div class="tip" style="left: {tipLeft}px">
          <div class="muted">{hours > 24 ? `${fmtDay(hover.t)} ${fmtClock(hover.t)}` : fmtClock(hover.t)}</div>
          <div class="tr"><span>{t('Entfernung')}</span><b>{fmt(hover.km, 0)} km</b></div>
          <div class="tr"><span>{t('Blitze')}</span><b>{fmt(hover.n, 0)}</b></div>
        </div>
      {/if}
    {/if}
  </div>
  <p class="small muted note">
    {#if strikes.length}{t('{total} {a} gemeldet{b}', { total, a: total === 1 ? t('Blitz') : t('Blitze'), b: ' · ' })}{/if}{t('Rot: näher als {NEAR_KM} km · der Sensor misst bis etwa {RANGE_KM} km, ohne Richtung', { NEAR_KM, RANGE_KM })}
  </p>
{/if}

<style>
  .state { display: flex; flex-wrap: wrap; gap: 0.35rem; margin-bottom: 0.5rem; }
  .top { display: flex; align-items: center; justify-content: space-between; gap: 0.75rem; margin: 0.6rem 0 0.3rem; }
  .seg button { padding-inline: 0.7rem; font-size: 0.85rem; }
  .chart { position: relative; width: 100%; touch-action: pan-y; }
  svg { display: block; overflow: visible; }
  .near { fill: var(--loss-bg); opacity: 0.6; }
  .grid { stroke: var(--grid); stroke-width: 1; }
  .ax { fill: var(--muted); font-size: 11px; font-variant-numeric: tabular-nums; }
  .pulse { fill: none; stroke-width: 1.5; transform-box: fill-box; transform-origin: center; animation: pulse 2s var(--ease-out) infinite; }
  @keyframes pulse { from { opacity: 0.9; transform: scale(0.6); } to { opacity: 0; transform: scale(1.4); } }
  @media (prefers-reduced-motion: reduce) { .pulse { animation: none; opacity: 0.6; } }
  .none { position: absolute; inset: 0 0 22px 44px; display: grid; place-items: center; margin: 0; pointer-events: none; }
  .note { margin: 0.35rem 0 0; }
  .tip {
    position: absolute; top: 0; pointer-events: none; min-width: 9rem;
    background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius);
    box-shadow: 0 4px 14px var(--shade); padding: 0.4rem 0.55rem; font-size: 0.8rem;
    font-variant-numeric: tabular-nums;
  }
  .tr { display: flex; align-items: center; gap: 0.4rem; }
  .tr b { margin-left: auto; font-weight: 650; }
</style>
