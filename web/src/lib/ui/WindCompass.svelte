<script>
  import { t } from '$lib/i18n.svelte.js';
  // Windrose: Marke am Ring zeigt, woher der Wind kommt, der Pfeil durch die Mitte, wohin er
  // weht; der offene Kreis ist das 10-Minuten-Mittel. In der Mitte die Geschwindigkeit.
  import { untrack } from 'svelte';
  import { fmt } from '$lib/format.js';
  import { compass } from '$lib/weather.js';

  let { dir = null, avg = null, speed = null, gust = null } = $props();

  // Über die kürzere Seite drehen (350° → 10° nicht einmal rundherum)
  let rot = $state(0);
  $effect(() => {
    if (dir == null) return;
    const to = dir;
    untrack(() => {
      const cur = ((rot % 360) + 360) % 360;
      rot += ((to - cur + 540) % 360) - 180;
    });
  });

  const C = 100;
  const R = 82;
  const pt = (deg, r) => {
    const a = ((deg - 90) * Math.PI) / 180;
    return [C + r * Math.cos(a), C + r * Math.sin(a)];
  };
  const ticks = Array.from({ length: 72 }, (_, k) => k * 5);
  const LABELS = [
    { deg: 0, t: 'N' }, { deg: 90, t: 'O' }, { deg: 180, t: 'S' }, { deg: 270, t: 'W' }
  ];
  const avgPt = $derived(avg == null ? null : pt(avg, R));
  const calm = $derived(speed != null && speed < 1);
</script>

<svg viewBox="0 0 200 200" role="img"
  aria-label={t('Wind aus {a}, {b} km/h, Böen {c} km/h', { a: compass(dir), b: fmt(speed, 0), c: fmt(gust, 0) })}>
  <circle class="face" cx={C} cy={C} r={R + 10} />
  {#each ticks as t}
    {@const major = t % 90 === 0}
    {@const mid = t % 30 === 0}
    {@const [x1, y1] = pt(t, R + 6)}
    {@const [x2, y2] = pt(t, R - (major ? 8 : mid ? 5 : 2))}
    <line class="tick" class:mid class:major {x1} {y1} {x2} {y2} />
  {/each}
  {#each LABELS as l}
    {@const [x, y] = pt(l.deg, R - 19)}
    <text class="dir" class:north={l.deg === 0} {x} y={y + 4.5} text-anchor="middle">{l.t}</text>
  {/each}

  {#if dir != null && !calm}
    <g class="needle" style:transform="rotate({rot}deg)">
      <!-- Pfeil von der Herkunft durch die Mitte in Zugrichtung -->
      <line class="shaft" x1={C} y1={C - R + 14} x2={C} y2={C + R - 22} />
      <path class="head" d="M{C - 7} {C + R - 26} L{C} {C + R - 12} L{C + 7} {C + R - 26} Z" />
      <path class="from" d="M{C - 8} {C - R - 9} L{C + 8} {C - R - 9} L{C} {C - R + 5} Z" />
    </g>
  {/if}
  {#if avgPt && !calm}
    <circle class="avg" cx={avgPt[0]} cy={avgPt[1]} r="4.5" />
  {/if}

  <circle class="hub" cx={C} cy={C} r="31" />
  <text class="speed" x={C} y={C + 4} text-anchor="middle">{fmt(speed, speed != null && speed < 10 ? 1 : 0)}</text>
  <text class="unit" x={C} y={C + 18} text-anchor="middle">km/h</text>
</svg>

<style>
  svg { display: block; width: 100%; max-width: 13rem; height: auto; margin: 0 auto; font-variant-numeric: tabular-nums; }
  .face { fill: var(--sunk); stroke: var(--rule); stroke-width: 1; }
  .tick { stroke: var(--rule-strong); stroke-width: 1; }
  .tick.mid { stroke: var(--muted); }
  .tick.major { stroke: var(--text); stroke-width: 2; }
  .dir { fill: var(--muted); font-size: 13px; font-weight: 680; font-stretch: 88%; }
  .dir.north { fill: var(--text); }
  .needle { transform-origin: 100px 100px; transition: transform 0.9s var(--ease-out); }
  .shaft { stroke: var(--accent); stroke-width: 2.5; stroke-linecap: round; }
  .head, .from { fill: var(--accent); }
  .avg { fill: var(--surface); stroke: var(--accent); stroke-width: 2; }
  .hub { fill: var(--surface); stroke: var(--rule); stroke-width: 1; }
  .speed { fill: var(--text); font-size: 22px; font-weight: 720; font-stretch: 78%; }
  .unit { fill: var(--muted); font-size: 10px; font-weight: 600; }
  @media (prefers-reduced-motion: reduce) { .needle { transition: none; } }
</style>
