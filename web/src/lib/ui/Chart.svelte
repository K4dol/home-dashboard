<script>
  import { t } from '$lib/i18n.svelte.js';
  // Zeitreihen als SVG: Linie, Fläche oder Säulen (beide optional gestapelt). Ein y-Maßstab,
  // dünne Gitterlinien, Fadenkreuz mit Tooltip, Legende ab zwei Reihen.
  // refs: waagrechte Bezugslinien [{ v, label }]; daily: Tooltip nur mit Datum;
  // step: Linie als Treppe (Wert gilt bis zur nächsten Meldung); monthly: ein Punkt je Monat,
  // Achse und Tooltip mit Monatsnamen.
  // series: [{ name, color, points: [{ t: ms, v: number }], colorOf?: (v) => color, dash?: true,
  //   axis?: 'right', unit?, digits? }]; axis 'right' ist die Ausnahme für zwei Einheiten in einem
  // Diagramm: eigene Skala rechts, immer als Linie, nicht zusammen mit stacked.
  // Gestapelte Säulen: negative Werte stapeln von der Null nach unten; total: Name einer
  // Summenzeile im Tooltip.
  import { fmt, fmtClock, fmtDate, fmtDay, fmtMonth, fmtMonthLong, fmtWeekday } from '$lib/format.js';

  let {
    series = [],
    kind = 'line', // line | area | columns
    stacked = false,
    height = 180,
    unit = '',
    digits = 1,
    start = null,
    end = null,
    now = false,
    yMin = null,
    label = t('Diagramm'),
    legendExtra = null,
    refs = [],
    daily = false,
    monthly = false,
    step = false,
    // false: große Zahlen voll ausschreiben (Luftdruck 1012 statt 1k)
    compact = true,
    total = null
  } = $props();

  let width = $state(0);
  const isRight = (s) => s.axis === 'right';
  const rightPoints = $derived(series.filter(isRight).flatMap((s) => s.points));
  const P = $derived({ l: 44, r: rightPoints.length ? 36 : 8, t: 8, b: 22 });

  const all = $derived(series.flatMap((s) => s.points));
  const leftPoints = $derived(series.filter((s) => !isRight(s)).flatMap((s) => s.points));

  // Für gestapelte Flächen: gemeinsame Zeitpunkte, fehlende Werte = 0
  const times = $derived([...new Set(all.map((p) => p.t))].sort((a, b) => a - b));
  // Säulen stehen mittig auf ihrem Zeitpunkt: rundum Platz für eine halbe Säule, auch wenn der
  // erste Wert vor start liegt (HA liefert den angebrochenen ersten Tag ganz)
  const pad = $derived.by(() => {
    if (kind !== 'columns' || times.length < 2) return 0;
    let m = Infinity;
    for (let i = 1; i < times.length; i++) m = Math.min(m, times[i] - times[i - 1]);
    return m / 2;
  });
  const t0 = $derived.by(() => {
    if (!all.length) return start ?? Date.now() - 864e5;
    const first = Math.min(...all.map((p) => p.t)) - pad;
    return kind === 'columns' ? Math.min(start ?? first, first) : start ?? first;
  });
  const t1 = $derived.by(() => {
    if (!all.length) return end ?? Date.now();
    const last = Math.max(...all.map((p) => p.t)) + pad;
    return kind === 'columns' ? Math.max(end ?? last, last) : end ?? last;
  });
  const stacks = $derived.by(() => {
    if (!stacked) return null;
    const base = new Map(times.map((t) => [t, 0]));
    const below = new Map(times.map((t) => [t, 0]));
    return series.map((s) => {
      const byT = new Map(s.points.map((p) => [p.t, p.v]));
      return times.map((t) => {
        const v = byT.get(t) ?? 0;
        const m = kind === 'columns' && v < 0 ? below : base;
        const lo = m.get(t);
        const hi = lo + v;
        m.set(t, hi);
        return { t, lo, hi, v };
      });
    });
  });

  const refVs = $derived(refs.map((r) => r.v).filter(Number.isFinite));
  const vMax = $derived.by(() => {
    if (stacks) return Math.max(0, ...refVs, ...stacks.flat().map((p) => p.hi));
    return leftPoints.length ? Math.max(...refVs, ...leftPoints.map((p) => p.v)) : 1;
  });
  const dataMin = $derived(
    stacks ? Math.min(0, ...refVs, ...stacks.flat().map((p) => p.hi)) : leftPoints.length ? Math.min(...refVs, ...leftPoints.map((p) => p.v)) : 0
  );
  // Linien dürfen über 0 beginnen (Temperaturen); Flächen und Säulen stehen auf der Null
  const vMin = $derived(yMin ?? (kind === 'line' && !stacked ? dataMin : Math.min(0, dataMin)));

  function nice(lo, hi) {
    if (hi === lo) hi = lo + 1;
    const raw = (hi - lo) / 3;
    const mag = 10 ** Math.floor(Math.log10(raw));
    const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= raw);
    const a = Math.floor(lo / step) * step;
    const b = Math.ceil(hi / step) * step;
    const ticks = [];
    for (let v = a; v <= b + step / 2; v += step) ticks.push(+v.toFixed(10));
    return { a, b, ticks };
  }
  const yScale = $derived(nice(vMin, vMax));
  // Rechte Skala mit derselben Teilung wie links, damit die Gitterlinien für beide gelten
  const rightScale = $derived.by(() => {
    if (!rightPoints.length) return null;
    const vs = rightPoints.map((p) => p.v);
    const lo = Math.min(...vs);
    const hi = Math.max(...vs);
    const n = yScale.ticks.length - 1;
    const mag = 10 ** Math.floor(Math.log10((hi - lo || 1) / n));
    const step = [1, 2, 2.5, 5, 10, 20].map((m) => m * mag).find((s) => Math.floor(lo / s) * s + n * s >= hi);
    const a = Math.floor(lo / step) * step;
    return { a, b: a + n * step, ticks: yScale.ticks.map((_, i) => +(a + i * step).toFixed(10)) };
  });
  const iw = $derived(Math.max(10, width - P.l - P.r));
  const ih = $derived(height - P.t - P.b);
  const x = (t) => P.l + ((t - t0) / (t1 - t0 || 1)) * iw;
  const y = (v) => P.t + (1 - (v - yScale.a) / (yScale.b - yScale.a || 1)) * ih;
  const yRight = (v) => P.t + (1 - (v - rightScale.a) / (rightScale.b - rightScale.a)) * ih;
  const yOf = (s) => (isRight(s) ? yRight : y);

  const path = (pts, key = 'v', yy = y) => pts.map((p, i) => `${i ? (step ? `H${x(p.t).toFixed(1)}V` : 'L') : 'M'}${step && i ? '' : `${x(p.t).toFixed(1)},`}${yy(p[key]).toFixed(1)}`).join('');
  const areaPath = (pts) => {
    if (!pts.length) return '';
    if (stacked) {
      const up = path(pts, 'hi');
      const down = [...pts].reverse().map((p) => `L${x(p.t).toFixed(1)},${y(p.lo).toFixed(1)}`).join('');
      return `${up}${down}Z`;
    }
    return `${path(pts)}L${x(pts.at(-1).t).toFixed(1)},${y(Math.max(yScale.a, 0)).toFixed(1)}L${x(pts[0].t).toFixed(1)},${y(Math.max(yScale.a, 0)).toFixed(1)}Z`;
  };

  // Säulen: Breite aus dem kleinsten Abstand, höchstens 24 px, 2 px Luft (Gruppen: mehr zwischen den Tagen)
  const slot = $derived(pad ? ((pad * 2) / (t1 - t0 || 1)) * iw : iw / Math.max(1, times.length));
  const barW = $derived(Math.max(1, Math.min(24, stacks || series.length < 2 ? slot - 2 : (slot - 2) / series.length - 3)));
  const bar = (v, cx, from = 0) => {
    const base = y(Math.min(Math.max(from, yScale.a), yScale.b));
    const tip = y(from + v);
    const l = cx - barW / 2;
    const h = Math.abs(base - tip);
    const r = Math.min(4, barW / 2, h);
    if (v < 0) return `M${l},${base}H${l + barW}V${tip}H${l}Z`;
    // oben gerundet, an der Grundlinie eckig
    return `M${l},${base}V${tip + r}Q${l},${tip} ${l + r},${tip}H${l + barW - r}Q${l + barW},${tip} ${l + barW},${tip + r}V${base}Z`;
  };

  const spanDays = $derived((t1 - t0) / 864e5);
  const xTicks = $derived.by(() => {
    if (monthly) {
      const every = Math.ceil(times.length / Math.max(2, Math.floor(iw / 52)));
      return times.filter((_, i) => (times.length - 1 - i) % every === 0);
    }
    const out = [];
    const hour = 36e5;
    const stepH = spanDays > 3 ? 24 : spanDays > 1.2 ? 12 : spanDays > 0.6 ? 6 : 3;
    const d = new Date(t0);
    d.setMinutes(0, 0, 0);
    if (stepH === 24) d.setHours(0);
    else d.setHours(Math.ceil(d.getHours() / stepH) * stepH);
    for (let t = d.getTime(); t <= t1; t += stepH * hour) if (t >= t0) out.push(t);
    const maxTicks = Math.max(2, Math.floor(iw / 56));
    const every = Math.ceil(out.length / maxTicks);
    return out.filter((_, i) => i % every === 0);
  });
  const tickLabel = (t) => (monthly ? fmtMonth(t) : spanDays > 10 ? fmtDate(t) : spanDays > 3 ? fmtWeekday(t) : new Date(t).getHours() === 0 && spanDays > 1 ? fmtDay(t) : fmtClock(t));
  const yLabel = (v) => (!compact ? fmt(v, Math.abs(yScale.b - yScale.a) < 3 ? 2 : 0).replace(/\s/g, '') : Math.abs(v) >= 10000 ? `${fmt(v / 1000, 0)}k` : Math.abs(v) >= 1000 ? `${fmt(v / 1000, 1)}k` : fmt(v, Math.abs(yScale.b - yScale.a) < 3 ? 2 : 0));

  // Fadenkreuz
  let hover = $state(null);
  function move(e) {
    if (!times.length) return;
    const r = e.currentTarget.getBoundingClientRect();
    const t = t0 + ((e.clientX - r.left - P.l) / iw) * (t1 - t0);
    let best = times[0];
    for (const tt of times) if (Math.abs(tt - t) < Math.abs(best - t)) best = tt;
    hover = best;
  }
  const valueAt = (s, t) => {
    // letzter Wert bis t (Zustände gelten bis zur nächsten Änderung)
    let v = null;
    for (const p of s.points) {
      if (p.t <= t) v = p.v;
      else break;
    }
    return v;
  };
  const tip = $derived.by(() => {
    if (hover == null) return null;
    const rows = series.map((s) => ({ name: s.name, color: s.color, v: valueAt(s, hover), unit: s.unit ?? unit, digits: s.digits ?? digits }));
    const sum = total ? { name: total, v: rows.reduce((a, r) => a + (r.v ?? 0), 0), unit, digits, total: true } : null;
    return { t: hover, rows, sum };
  });
  const nowX = $derived(now ? x(Date.now()) : null);
  const tipLeft = $derived(tip ? Math.min(Math.max(x(tip.t) - 70, 0), Math.max(0, width - 150)) : 0);
</script>

{#if series.length > 1 || legendExtra}
  <div class="legend">
    {#if series.length > 1}
      {#each series as s}
        <span><i class:dash={s.dash} style="background: {s.dash ? `repeating-linear-gradient(90deg, ${s.color} 0 4px, transparent 4px 6px)` : s.color}"></i>{s.name}</span>
      {/each}
    {/if}
    {@render legendExtra?.()}
  </div>
{/if}

<div class="chart" bind:clientWidth={width} style="height: {height}px">
  {#if width && all.length}
    <svg {width} {height} role="img" aria-label={label} onpointermove={move} onpointerleave={() => (hover = null)}>
      {#each yScale.ticks as v}
        <line class="grid" x1={P.l} x2={width - P.r} y1={y(v)} y2={y(v)} />
        <text class="ax" x={P.l - 6} y={y(v) + 4} text-anchor="end">{yLabel(v)}</text>
      {/each}
      {#if rightScale}
        {#each rightScale.ticks as v}
          <text class="ax" x={width - P.r + 6} y={yRight(v) + 4} text-anchor="start">{fmt(v, 0)} {series.find(isRight).unit ?? ''}</text>
        {/each}
      {/if}
      {#each xTicks as t}
        <text class="ax" x={x(t)} y={height - 5} text-anchor="middle">{tickLabel(t)}</text>
      {/each}

      {#if kind === 'columns' && stacks}
        {#each stacks as pts, i}
          {#each pts as p}
            {#if p.v !== 0}
              <path d={bar(p.v, x(p.t), p.lo)} fill={series[i].color} stroke={barW >= 6 ? 'var(--surface)' : 'none'} stroke-width="1"
                opacity={hover != null && hover !== p.t ? 0.55 : 1} />
            {/if}
          {/each}
        {/each}
      {:else if kind === 'columns'}
        {#each series as s, si}
          {#each s.points as p}
            <path d={bar(p.v, x(p.t) + (si - (series.length - 1) / 2) * (barW + 2))} fill={s.colorOf ? s.colorOf(p.v) : s.color}
              opacity={hover != null && hover !== p.t ? 0.55 : 1} />
          {/each}
        {/each}
      {:else if stacks}
        {#each stacks as pts, i}
          <path d={areaPath(pts)} fill={series[i].color} opacity="0.85" stroke="var(--surface)" stroke-width="1" />
        {/each}
      {:else}
        {#each series as s}
          {#if kind === 'area' && !isRight(s)}<path d={areaPath(s.points)} fill={s.color} opacity="0.12" />{/if}
          <path d={path(s.points, 'v', yOf(s))} fill="none" stroke={s.color} stroke-width="2" stroke-linejoin="round" stroke-linecap="round"
            stroke-dasharray={s.dash ? '5 4' : undefined} />
        {/each}
      {/if}

      {#each refs as r}
        {#if Number.isFinite(r.v)}
          <line class="ref" x1={P.l} x2={width - P.r} y1={y(r.v)} y2={y(r.v)} />
          {#if r.label}<text class="ax ref-t" x={width - P.r} y={y(r.v) - 4} text-anchor="end">{r.label}</text>{/if}
        {/if}
      {/each}
      {#if nowX != null && nowX > P.l && nowX < width - P.r}
        <line class="now" x1={nowX} x2={nowX} y1={P.t} y2={P.t + ih} />
      {/if}
      {#if tip}
        <line class="cross" x1={x(tip.t)} x2={x(tip.t)} y1={P.t} y2={P.t + ih} />
        {#if kind !== 'columns' && !stacks}
          {#each series as s}
            {@const v = valueAt(s, tip.t)}
            {#if v != null}<circle cx={x(tip.t)} cy={yOf(s)(v)} r="4" fill={s.color} stroke="var(--surface)" stroke-width="2" />{/if}
          {/each}
        {/if}
      {/if}
      <rect x={P.l} y={P.t} width={iw} height={ih} fill="transparent" />
    </svg>
    {#if tip}
      <div class="tip" style="left: {tipLeft}px">
        <div class="muted">{monthly ? fmtMonthLong(tip.t) : daily ? fmtDay(tip.t) : spanDays > 1.5 ? `${fmtDay(tip.t)} ${fmtClock(tip.t)}` : fmtClock(tip.t)}</div>
        {#each tip.rows as r}
          <div class="tr">
            {#if tip.rows.length > 1}<i style="background: {r.color}"></i><span>{r.name}</span>{/if}
            <b>{r.v == null ? '–' : `${fmt(r.v, r.digits)} ${r.unit}`}</b>
          </div>
        {/each}
        {#if tip.sum}
          <div class="tr sum"><span>{tip.sum.name}</span><b>{fmt(tip.sum.v, tip.sum.digits)} {tip.sum.unit}</b></div>
        {/if}
      </div>
    {/if}
  {:else if width}
    <p class="empty">{t('Keine Daten.')}</p>
  {/if}
</div>

<style>
  .chart { position: relative; width: 100%; touch-action: pan-y; }
  svg { display: block; overflow: visible; }
  .grid { stroke: var(--grid); stroke-width: 1; }
  .ax { fill: var(--muted); font-size: 11px; font-variant-numeric: tabular-nums; }
  .ref { stroke: var(--muted); stroke-width: 1; stroke-dasharray: 4 3; }
  .ref-t { paint-order: stroke; stroke: var(--surface); stroke-width: 3px; }
  .now { stroke: var(--text); stroke-width: 1; opacity: 0.5; }
  .cross { stroke: var(--muted); stroke-width: 1; }
  .legend { display: flex; flex-wrap: wrap; gap: 0.3rem 0.9rem; font-size: 0.8rem; color: var(--muted); margin: 0.25rem 0 0.4rem; }
  .legend :global(span) { display: inline-flex; align-items: center; gap: 0.35rem; }
  .legend :global(i), .tr i { width: 0.7rem; height: 0.7rem; border-radius: 1px; display: inline-block; }
  .tip {
    position: absolute; top: 0; pointer-events: none; min-width: 9rem;
    background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius);
    box-shadow: 0 4px 14px var(--shade); padding: 0.4rem 0.55rem; font-size: 0.8rem;
    font-variant-numeric: tabular-nums;
  }
  .legend i.dash { width: 1rem; height: 3px; border-radius: 0; }
  .tr { display: flex; align-items: center; gap: 0.4rem; }
  .tr b { margin-left: auto; font-weight: 650; }
  .tr.sum { border-top: 1px solid var(--border); margin-top: 0.2rem; padding-top: 0.2rem; }
</style>
