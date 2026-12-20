<script>
  // Statistik eines Tiers aus den Ausflügen, die das Dashboard mitschreibt (/api/pets/stats):
  // Katzenklappe = Zeit draußen, Tracker = Spaziergänge (Fahrten im Auto getrennt gezählt).
  // Kennzahlen, Stunden je Tag, Tagesverlauf der letzten Woche und die letzten Ausflüge.
  import { t } from '$lib/i18n.svelte.js';
  import { fmt, fmtClock, fmtDate, fmtHours, fmtWeekday } from '$lib/format.js';
  import { dayStart, midday } from '$lib/stats.js';
  import Chart from './Chart.svelte';

  let { pet, days, now = Date.now() } = $props();

  const DAY = 864e5;
  const HOUR = 36e5;
  const tracker = $derived(pet.source === 'tracker');
  // Laufender Ausflug zählt bis jetzt mit
  const all = $derived([...pet.outings, ...(pet.open ? [{ s: pet.open, e: now, open: true }] : [])]);
  const walks = $derived(all.filter((o) => !o.car));
  const trips = $derived(all.filter((o) => o.car));

  // Beginn des nächsten Tages, auch über die Zeitumstellung (23 oder 25 Stunden)
  const next = (d) => dayStart(d + DAY + HOUR);
  const today = $derived(dayStart(now));
  // Ab dann gibt es Daten: Beginn des Zeitraums oder der Aufzeichnung
  const from = $derived(Math.max(today - (days - 1) * DAY, pet.first ? dayStart(pet.first) : today));
  // Durchschnitte ab Beginn der Aufzeichnung, nicht ab Mitternacht davor
  const spanDays = $derived(Math.max(1, (now - Math.max(from, pet.first ?? from)) / DAY));

  /** Millisekunden draußen je Tag (Ausflüge über Mitternacht aufgeteilt) */
  function perDay(list) {
    const m = new Map();
    for (const o of list) {
      let s = Math.max(o.s, from);
      while (s < o.e) {
        const d = dayStart(s);
        const e = Math.min(o.e, next(d));
        m.set(d, (m.get(d) ?? 0) + e - s);
        s = e;
      }
    }
    return m;
  }

  const dayList = $derived.by(() => {
    const out = [];
    for (let d = from; d <= today; d = next(d)) out.push(d);
    return out;
  });
  const column = (m) => dayList.map((d) => ({ t: midday(d), v: (m.get(d) ?? 0) / HOUR }));
  const series = $derived(
    tracker && trips.length
      ? [
          { name: t('Spaziergänge'), color: 'var(--s1)', points: column(perDay(walks)) },
          { name: t('Fahrten'), color: 'var(--s2)', points: column(perDay(trips)) }
        ]
      : [{ name: tracker ? t('Spaziergänge') : t('Draußen'), color: 'var(--s1)', points: column(perDay(walks)) }]
  );

  const inRange = (list) => list.filter((o) => o.e > from);
  const sum = (list, f) => list.reduce((a, o) => a + f(o), 0);
  const ms = (o) => o.e - Math.max(o.s, from);
  const k = $derived.by(() => {
    const w = inRange(walks);
    const done = w.filter((o) => !o.open);
    const longest = done.reduce((a, o) => (!a || o.e - o.s > a.e - a.s ? o : a), null);
    const todays = w.filter((o) => o.e > today);
    return {
      todayCount: todays.filter((o) => o.s >= today).length,
      todayMs: sum(todays, (o) => o.e - Math.max(o.s, today)),
      todayKm: sum(todays.filter((o) => o.s >= today), (o) => o.km ?? 0),
      perDay: w.filter((o) => o.s >= from).length / spanDays,
      msPerDay: sum(w, ms) / spanDays,
      kmPerDay: sum(w, (o) => o.km ?? 0) / spanDays,
      mean: done.length ? sum(done, (o) => o.e - o.s) / done.length : null,
      meanKm: done.length ? sum(done, (o) => o.km ?? 0) / done.length : null,
      longest,
      trips: inRange(trips).length,
      tripMs: sum(inRange(trips), ms)
    };
  });

  // Tagesverlauf der letzten 7 Tage: je Tag ein Balken 0–24 Uhr
  const week = $derived.by(() => {
    const out = [];
    for (let n = 6; n >= 0; n--) {
      const d = dayStart(today - n * DAY + HOUR);
      const end = next(d);
      if (pet.first && end <= pet.first) continue;
      const bars = all
        .filter((o) => o.e > d && o.s < end)
        .map((o) => ({ l: (Math.max(o.s, d) - d) / (end - d), w: (Math.min(o.e, end) - Math.max(o.s, d)) / (end - d), car: o.car }));
      out.push({ d, bars, future: d === today ? (now - d) / (end - d) : 1 });
    }
    return out;
  });

  const recent = $derived([...all].sort((a, b) => b.s - a.s).slice(0, 8));
  const h = (v) => fmtHours(v / HOUR);
  const dayName = (d) => (d === today ? t('Heute') : next(d) === today ? t('Gestern') : `${fmtWeekday(d)} ${fmtDate(d)}`);
</script>

<div class="values">
  <div>
    <div class="label">{t('Heute')}</div>
    <div class="v">{k.todayCount} × · {h(k.todayMs)}{tracker && k.todayKm ? ` · ${fmt(k.todayKm, 1)} km` : ''}</div>
  </div>
  <div>
    <div class="label">{t('Ø je Tag')}</div>
    <div class="v">{fmt(k.perDay, 1)} × · {h(k.msPerDay)}</div>
  </div>
  {#if tracker}
    <div><div class="label">{t('Ø Strecke je Tag')}</div><div class="v">{fmt(k.kmPerDay, 1)} km</div></div>
  {/if}
  <div>
    <div class="label">{tracker ? t('Ø Runde') : t('Ø Ausflug')}</div>
    <div class="v">{k.mean == null ? '–' : h(k.mean)}{tracker && k.meanKm ? ` · ${fmt(k.meanKm, 1)} km` : ''}</div>
  </div>
  <div>
    <div class="label">{tracker ? t('Längste Runde') : t('Längster Ausflug')}</div>
    <div class="v">{k.longest ? `${h(k.longest.e - k.longest.s)} · ${fmtDate(k.longest.s)}` : '–'}</div>
  </div>
  {#if tracker && k.trips}
    <div><div class="label">{t('Fahrten')}</div><div class="v">{k.trips} × · {h(k.tripMs)}</div></div>
  {/if}
</div>

<h3 class="label sub">{tracker ? t('Unterwegs je Tag') : t('Draußen je Tag')}</h3>
<Chart {series} kind="columns" stacked={series.length > 1} unit="h" digits={1} height={130} daily
  start={from} end={next(today)} label={t('Stunden draußen je Tag, {days} Tage', { days })} />

<h3 class="label sub">{t('Tagesverlauf')}</h3>
<div class="week" role="img" aria-label={t('Ausflüge der letzten sieben Tage nach Uhrzeit')}>
  {#each week as row (row.d)}
    <span class="day small">{dayName(row.d)}</span>
    <span class="bar">
      {#each row.bars as b, n (n)}
        <span class="out" class:car={b.car} style="left:{b.l * 100}%;width:max(2px,{b.w * 100}%)"></span>
      {/each}
      {#if row.future < 1}<span class="later" style="left:{row.future * 100}%"></span>{/if}
    </span>
  {/each}
  <span></span>
  <span class="hours small muted"><span>0</span><span>6</span><span>12</span><span>18</span><span>24</span></span>
</div>

{#if recent.length}
  <h3 class="label sub">{tracker ? t('Letzte Runden') : t('Letzte Ausflüge')}</h3>
  <ol class="list small">
    {#each recent as o (o.s)}
      <li>
        <span class="when">{dayName(dayStart(o.s))}, {t('{time} Uhr', { time: fmtClock(o.s) })}</span>
        <span class="muted">
          {#if o.car}<span class="pill neutral">{t('Fahrt')}</span>{/if}
          {#if o.km != null}{fmt(o.km, 1)} km{/if}
        </span>
        <span class="num">{#if o.open}<b>{t('läuft · {time}', { time: h(o.e - o.s) })}</b>{:else}{h(o.e - o.s)}{/if}</span>
      </li>
    {/each}
  </ol>
{:else}
  <p class="empty">{t('Noch keine Ausflüge aufgezeichnet.')}</p>
{/if}

<p class="small muted foot">
  {#if pet.first}{t('Aufgezeichnet seit {date}.', { date: fmtDate(pet.first) })}{/if}
  {#if tracker}{t('Strecke ungefähr: der Tracker meldet seine Position nur alle paar Minuten. Schneller als 20 km/h zählt als Fahrt.')}{/if}
</p>

<style>
  h3.sub { margin: 0.9rem 0 0.3rem; font-weight: 600; }
  .week { display: grid; grid-template-columns: auto 1fr; gap: 0.3rem 0.6rem; align-items: center; }
  .day { color: var(--muted); white-space: nowrap; font-variant-numeric: tabular-nums; }
  .bar { position: relative; height: 0.9rem; background: var(--sunk); border-radius: 2px; overflow: hidden; }
  .out { position: absolute; top: 0; bottom: 0; background: var(--s1); }
  .out.car { background: var(--s2); }
  .later { position: absolute; top: 0; bottom: 0; right: 0; background: repeating-linear-gradient(135deg, transparent 0 3px, var(--rule) 3px 4px); }
  .hours { display: flex; justify-content: space-between; font-size: 0.7rem; }
  .list { list-style: none; margin: 0; padding: 0; }
  .list li { display: grid; grid-template-columns: 1fr auto auto; gap: 0.8rem; align-items: center; padding: 0.35rem 0; }
  .list li + li { border-top: 1px solid var(--rule); }
  .when { font-variant-numeric: tabular-nums; }
  .foot { margin: 0.7rem 0 0; }
</style>
