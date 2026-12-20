<script>
  import { t } from '$lib/i18n.svelte.js';
  // Wind der letzten 24 Stunden: je Stunde Mittel (Säule) und stärkste Böe (Marke darüber), die
  // Gitterlinien sind die Beaufort-Stufen, darunter ein Pfeil je Stunde, wohin der Wind wehte
  // (blass bei einem Mittel unter 1 km/h, Punkt bei Windstille).
  // Die Skala reicht mindestens bis 3 Bft, damit ein ruhiger Tag auch ruhig aussieht.
  import { fmt, fmtClock } from '$lib/format.js';
  import { load } from '$lib/session.svelte.js';
  import { BFT_STEPS, beaufort, compass, windDay } from '$lib/weather.js';

  let { speed, gust, dir, height = 170 } = $props();

  let day = $state(null);
  let error = $state('');

  async function refresh() {
    try {
      // eine Stunde mehr, damit der Wert zu Beginn der ersten Stunde bekannt ist
      const data = await load(`/history?entity_id=${speed},${gust},${dir}&hours=25`);
      const rows = (id) => (data[id] ?? []).map((p) => {
        const v = parseFloat(p.s);
        return { t: Date.parse(p.t), v: Number.isFinite(v) ? v : null };
      });
      day = windDay(rows(speed), rows(gust), rows(dir));
      error = '';
    } catch (e) {
      error = e.message;
    }
  }
  $effect(() => {
    refresh();
    const timer = setInterval(refresh, 300000);
    return () => clearInterval(timer);
  });

  const H = 36e5;
  let width = $state(0);
  const P = { l: 26, r: 38, t: 8 };
  const STRIP = 24;
  const ih = $derived(height - P.t - STRIP - 18);
  const iw = $derived(Math.max(10, width - P.l - P.r));
  const hours = $derived(day?.hours ?? []);
  const has = $derived(hours.some((h) => h.mean != null));
  const slot = $derived(iw / 24);
  const barW = $derived(Math.max(2, Math.min(14, slot * 0.62)));

  // Oben die nächste Beaufort-Stufe über der stärksten Böe, mindestens 3 Bft
  const top = $derived.by(() => {
    const hi = Math.max(12, ...hours.map((h) => Math.max(h.gust ?? 0, h.mean ?? 0)));
    return BFT_STEPS.find((s) => s.v >= hi)?.v ?? Math.ceil(hi / 10) * 10;
  });
  const steps = $derived.by(() => {
    const all = BFT_STEPS.filter((s) => s.v <= top);
    // bei viel Wind jede zweite Stufe, die oberste bleibt
    return all.length > 6 ? all.filter((_, k) => (all.length - 1 - k) % 2 === 0) : all;
  });
  const y = (v) => P.t + (1 - v / top) * ih;
  const cx = (k) => P.l + (k + 0.5) * slot;
  const base = $derived(P.t + ih);
  const stripY = $derived(base + STRIP / 2 + 2);

  const bar = (v, x) => {
    const tip = y(v);
    const l = x - barW / 2;
    const r = Math.min(2, barW / 2, base - tip);
    return `M${l},${base}V${tip + r}Q${l},${tip} ${l + r},${tip}H${l + barW - r}Q${l + barW},${tip} ${l + barW},${tip + r}V${base}Z`;
  };

  let hover = $state(null);
  function move(e) {
    const r = e.currentTarget.getBoundingClientRect();
    const k = Math.floor((e.clientX - r.left - P.l) / slot);
    hover = k >= 0 && k < 24 && hours[k]?.mean != null ? k : null;
  }
  const tip = $derived(hover == null ? null : hours[hover]);
  const tipLeft = $derived(hover == null ? 0 : Math.min(Math.max(cx(hover) - 80, 0), Math.max(0, width - 165)));

  const mean = $derived(day?.mean ?? null);
  const aria = $derived(
    day ? t('Wind 24 Stunden: Mittel {a} km/h, stärkste Böe {b} km/h, meist aus {c}', { a: fmt(mean, 1), b: fmt(day.peak?.v, 1), c: day.main ?? '–' }) : t('Wind 24 Stunden')
  );
</script>

{#if error}
  <p class="problem small">{t('Verlauf nicht geladen: {error}', { error })}</p>
{:else if day}
  <div class="values">
    <div>
      <div class="label">{t('Mittel')}</div>
      <div class="v">{fmt(mean, 1)} km/h</div>
      <div class="small muted">{beaufort(mean).name}</div>
    </div>
    <div>
      <div class="label">{t('Stärkste Böe')}</div>
      <div class="v">{fmt(day.peak?.v, 1)} km/h</div>
      <div class="small muted">{day.peak ? t('um {a} · {b} Bft', { a: fmtClock(day.peak.t), b: beaufort(day.peak.v).bft }) : '–'}</div>
    </div>
    <div>
      <div class="label">{t('Meist aus')}</div>
      <div class="v">{day.main ?? '–'}</div>
      <div class="small muted">{day.share == null ? t('kein Wind') : t('{a} % der Zeit mit Wind', { a: fmt(day.share * 100, 0) })}</div>
    </div>
    <div>
      <div class="label">{t('Windstill')}</div>
      <div class="v">{day.calm == null ? '–' : `${fmt(day.calm * 100, 0)} %`}</div>
      <div class="small muted">{t('der Zeit unter 1 km/h')}</div>
    </div>
  </div>

  <div class="legend">
    <span><i style="background: var(--s1)"></i>{t('Mittel je Stunde')}</span>
    <span><i class="cap" style="background: var(--s2)"></i>{t('Stärkste Böe')}</span>
    <span><svg class="key" viewBox="-6 -6 12 12" aria-hidden="true"><path d="M0 5V-4M-3 -1L0 -4L3 -1" /></svg>{t('Wind weht nach')}</span>
  </div>

  <div class="chart" bind:clientWidth={width} style="height: {height}px">
    {#if width && has}
      <svg {width} {height} role="img" aria-label={aria} onpointermove={move} onpointerleave={() => (hover = null)}>
        <line class="grid" x1={P.l} x2={width - P.r} y1={base} y2={base} />
        <text class="ax" x={P.l - 6} y={base + 4} text-anchor="end">0</text>
        {#each steps as s}
          <line class="grid" x1={P.l} x2={width - P.r} y1={y(s.v)} y2={y(s.v)} />
          <text class="ax" x={P.l - 6} y={y(s.v) + 4} text-anchor="end">{s.v}</text>
          <text class="ax bft" x={width - P.r + 6} y={y(s.v) + 4}>{s.bft} Bft</text>
        {/each}

        {#each hours as h, k}
          {@const dim = hover != null && hover !== k}
          {#if h.mean != null}
            <g opacity={dim ? 0.45 : 1}>
              {#if y(h.mean) < base - 0.5}<path d={bar(h.mean, cx(k))} fill="var(--s1)" />{/if}
              {#if h.gust != null && h.gust > 0}
                <line class="stem" x1={cx(k)} x2={cx(k)} y1={y(h.mean)} y2={y(h.gust)} />
                <line class="cap" x1={cx(k) - barW / 2} x2={cx(k) + barW / 2} y1={y(h.gust)} y2={y(h.gust)} />
              {/if}
              {#if h.dir != null}
                <path class="arrow" class:light={h.light} d="M0 5V-4M-3 -1L0 -4L3 -1"
                  transform="translate({cx(k)} {stripY}) rotate({h.dir + 180})" />
              {:else}
                <circle class="calm" cx={cx(k)} cy={stripY} r="1.5" />
              {/if}
            </g>
          {/if}
          {#if new Date(h.t).getHours() % 6 === 0}
            <text class="ax" x={P.l + k * slot} y={height - 4} text-anchor="middle">{fmtClock(h.t)}</text>
          {/if}
        {/each}

        {#if hover != null}
          <rect class="hl" x={P.l + hover * slot} y={P.t} width={slot} height={ih + STRIP} />
        {/if}
        <rect x={P.l} y={P.t} width={iw} height={ih + STRIP} fill="transparent" />
      </svg>
      {#if tip}
        <div class="tip" style="left: {tipLeft}px">
          <div class="muted">{fmtClock(tip.t)}–{fmtClock(tip.t + H)}</div>
          <div class="tr"><i style="background: var(--s1)"></i><span>{t('Mittel')}</span><b>{fmt(tip.mean, 1)} km/h</b></div>
          <div class="tr"><i style="background: var(--s2)"></i><span>{t('Böe')}</span><b>{fmt(tip.gust, 1)} km/h</b></div>
          <div class="tr"><span>{t('Richtung')}</span><b>{tip.calm ? 'windstill' : tip.dir == null ? '–' : t('aus {a}', { a: compass(tip.dir) })}</b></div>
        </div>
      {/if}
    {:else if width}
      <p class="empty">{t('Keine Daten.')}</p>
    {/if}
  </div>
{/if}

<style>
  .values { margin-bottom: 0.3rem; }
  .chart { position: relative; width: 100%; touch-action: pan-y; }
  svg { display: block; overflow: visible; }
  .grid { stroke: var(--grid); stroke-width: 1; }
  .ax { fill: var(--muted); font-size: 11px; font-variant-numeric: tabular-nums; }
  .bft { font-size: 10px; font-weight: 600; }
  .stem { stroke: var(--s2); stroke-width: 1.5; }
  .cap { stroke: var(--s2); stroke-width: 2.5; stroke-linecap: round; }
  .arrow { fill: none; stroke: var(--text); stroke-width: 1.6; stroke-linecap: round; stroke-linejoin: round; }
  .arrow.light { stroke: var(--muted); }
  .calm { fill: var(--muted); }
  .hl { fill: var(--text); opacity: 0.05; pointer-events: none; }
  .legend { display: flex; flex-wrap: wrap; gap: 0.3rem 0.9rem; font-size: 0.8rem; color: var(--muted); margin: 0.25rem 0 0.4rem; }
  .legend span { display: inline-flex; align-items: center; gap: 0.35rem; }
  .legend i, .tr i { width: 0.7rem; height: 0.7rem; border-radius: 1px; display: inline-block; }
  .legend i.cap { height: 3px; border-radius: 2px; }
  .key { width: 0.8rem; height: 0.8rem; }
  .key path { fill: none; stroke: var(--text); stroke-width: 1.6; stroke-linecap: round; stroke-linejoin: round; }
  .tip {
    position: absolute; top: 0; pointer-events: none; min-width: 10rem;
    background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius);
    box-shadow: 0 4px 14px var(--shade); padding: 0.4rem 0.55rem; font-size: 0.8rem;
    font-variant-numeric: tabular-nums;
  }
  .tr { display: flex; align-items: center; gap: 0.4rem; }
  .tr b { margin-left: auto; font-weight: 650; }
</style>
