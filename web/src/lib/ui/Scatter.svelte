<script>
  import { t } from '$lib/i18n.svelte.js';
  // Punktwolke als SVG mit optionaler Ausgleichsgeraden. points: [{ x, y, t }]
  // fit: { a, b, x0, x1 } für y = a + b·x, gezeichnet von x0 bis x1 (sonst über alle Punkte).
  import { fmt, fmtDay } from '$lib/format.js';

  let {
    points = [],
    fit = null,
    xUnit = '',
    yUnit = '',
    xDigits = 1,
    yDigits = 1,
    height = 200,
    label = t('Punktwolke'),
    color = 'var(--s1)'
  } = $props();

  let width = $state(0);
  const P = { l: 44, r: 10, t: 8, b: 22 };

  function nice(lo, hi) {
    if (hi === lo) hi = lo + 1;
    const raw = (hi - lo) / 4;
    const mag = 10 ** Math.floor(Math.log10(raw));
    const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= raw);
    const a = Math.floor(lo / step) * step;
    const b = Math.ceil(hi / step) * step;
    const ticks = [];
    for (let v = a; v <= b + step / 2; v += step) ticks.push(+v.toFixed(10));
    return { a, b, ticks };
  }

  const xs = $derived(nice(Math.min(...points.map((p) => p.x)), Math.max(...points.map((p) => p.x))));
  const ys = $derived(nice(0, Math.max(1, ...points.map((p) => p.y))));
  const iw = $derived(Math.max(10, width - P.l - P.r));
  const ih = $derived(height - P.t - P.b);
  const x = (v) => P.l + ((v - xs.a) / (xs.b - xs.a || 1)) * iw;
  const y = (v) => P.t + (1 - (v - ys.a) / (ys.b - ys.a || 1)) * ih;

  // Gerade nur, wo sie im Diagramm liegt (y ≥ 0)
  const line = $derived.by(() => {
    if (!fit || !points.length) return null;
    const x0 = fit.x0 ?? Math.min(...points.map((p) => p.x));
    let x1 = fit.x1 ?? Math.max(...points.map((p) => p.x));
    if (fit.b < 0) x1 = Math.min(x1, -fit.a / fit.b);
    if (x1 <= x0) return null;
    return { x0, x1, y0: fit.a + fit.b * x0, y1: fit.a + fit.b * x1 };
  });

  let hover = $state(null);
  function move(e) {
    const r = e.currentTarget.getBoundingClientRect();
    const mx = e.clientX - r.left;
    const my = e.clientY - r.top;
    let best = null;
    let d = 28 ** 2;
    for (const p of points) {
      const dd = (x(p.x) - mx) ** 2 + (y(p.y) - my) ** 2;
      if (dd < d) [best, d] = [p, dd];
    }
    hover = best;
  }
  const tipLeft = $derived(hover ? Math.min(Math.max(x(hover.x) - 70, 0), Math.max(0, width - 150)) : 0);
</script>

<div class="chart" bind:clientWidth={width} style="height: {height}px">
  {#if width && points.length}
    <svg {width} {height} role="img" aria-label={label} onpointermove={move} onpointerleave={() => (hover = null)}>
      {#each ys.ticks as v}
        <line class="grid" x1={P.l} x2={width - P.r} y1={y(v)} y2={y(v)} />
        <text class="ax" x={P.l - 6} y={y(v) + 4} text-anchor="end">{fmt(v, 0)}</text>
      {/each}
      {#each xs.ticks as v}
        <text class="ax" x={x(v)} y={height - 5} text-anchor="middle">{fmt(v, 0)}{xUnit}</text>
      {/each}
      {#if line}
        <line class="fit" x1={x(line.x0)} y1={y(line.y0)} x2={x(line.x1)} y2={y(line.y1)} />
      {/if}
      {#each points as p}
        <circle cx={x(p.x)} cy={y(p.y)} r={hover === p ? 5.5 : 4} fill={color}
          opacity={hover && hover !== p ? 0.35 : 0.8} stroke="var(--surface)" stroke-width="1" />
      {/each}
      <rect x={P.l} y={P.t} width={iw} height={ih} fill="transparent" />
    </svg>
    {#if hover}
      <div class="tip" style="left: {tipLeft}px">
        <div class="muted">{fmtDay(hover.t)}</div>
        <div class="tr"><span>{t('Außen')}</span><b>{fmt(hover.x, xDigits)} {xUnit}</b></div>
        <div class="tr"><span>{t('Wärme')}</span><b>{fmt(hover.y, yDigits)} {yUnit}</b></div>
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
  .fit { stroke: var(--muted); stroke-width: 1.5; stroke-dasharray: 5 4; }
  .tip {
    position: absolute; top: 0; pointer-events: none; min-width: 9rem;
    background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius);
    box-shadow: 0 4px 14px var(--shade); padding: 0.4rem 0.55rem; font-size: 0.8rem;
    font-variant-numeric: tabular-nums;
  }
  .tr { display: flex; align-items: center; gap: 0.4rem; }
  .tr b { margin-left: auto; font-weight: 650; }
</style>
