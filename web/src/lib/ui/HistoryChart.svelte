<script>
  import { t } from '$lib/i18n.svelte.js';
  // Lädt Verlauf (Rohwerte) oder Langzeit-Statistik aus HA und zeichnet ihn.
  // items: [{ entity, name, color, dash?, axis?, unit?, digits? }]. Statistik fehlt (Sensor ohne state_class) → Rohwerte, im
  // Browser auf denselben Takt gebracht.
  import { load } from '$lib/session.svelte.js';
  import Chart from './Chart.svelte';

  let {
    items,
    hours = 24,
    source = 'history', // history | statistics
    period = '5minute',
    stat = 'mean',
    kind = 'line',
    stacked = false,
    unit = '',
    digits = 1,
    height = 180,
    label = t('Verlauf'),
    refs = [],
    step = false,
    refreshMs = 300000,
    compact = true
  } = $props();

  let series = $state([]);
  let error = $state('');
  let range = $state({ start: null, end: null });

  const STEP = { '5minute': 3e5, hour: 36e5, day: 864e5 };

  function bucket(points, step, how) {
    const groups = new Map();
    for (const p of points) {
      const d = new Date(p.t);
      let key;
      if (step === 864e5) key = new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
      else key = Math.floor(p.t / step) * step;
      (groups.get(key) ?? groups.set(key, []).get(key)).push(p.v);
    }
    return [...groups].map(([t, vs]) => ({
      t,
      v: how === 'max' ? Math.max(...vs) : how === 'min' ? Math.min(...vs) : vs.reduce((a, b) => a + b, 0) / vs.length
    }));
  }

  async function fromHistory(ids) {
    const data = await load(`/history?entity_id=${ids.join(',')}&hours=${hours}`);
    const out = {};
    for (const id of ids) {
      const pts = (data[id] ?? [])
        .map((p) => ({ t: Date.parse(p.t), v: parseFloat(p.s) }))
        .filter((p) => Number.isFinite(p.v));
      // Der letzte Zustand gilt bis jetzt
      if (pts.length) pts.push({ t: Date.now(), v: pts.at(-1).v });
      out[id] = pts;
    }
    return out;
  }

  async function refresh() {
    const ids = items.map((i) => i.entity);
    try {
      let byId = {};
      if (source === 'statistics') {
        // Zähler mit state_class total haben in HA keinen Mittelwert, nur den Stand: dann den nehmen.
        const types = stat === 'mean' ? 'mean,state' : stat;
        const data = await load(`/statistics?entity_id=${ids.join(',')}&hours=${hours}&period=${period}&types=${types}`);
        const missing = [];
        for (const id of ids) {
          const rows = data[id] ?? [];
          if (!rows.length) missing.push(id);
          byId[id] = rows
            .map((r) => ({ t: typeof r.start === 'number' ? r.start : Date.parse(r.start), v: r[stat] ?? (stat === 'mean' ? r.state : undefined) }))
            .filter((p) => Number.isFinite(p.v));
        }
        if (missing.length) {
          const raw = await fromHistory(missing);
          for (const id of missing) byId[id] = bucket(raw[id], STEP[period] ?? 36e5, stat);
        }
      } else {
        byId = await fromHistory(ids);
      }
      series = items.map(({ entity, ...i }) => ({ ...i, points: byId[entity] ?? [] }));
      range = { start: Date.now() - hours * 36e5, end: Date.now() };
      error = '';
    } catch (e) {
      error = e.message;
    }
  }

  $effect(() => {
    refresh();
    const timer = setInterval(refresh, refreshMs);
    return () => clearInterval(timer);
  });
</script>

{#if error}
  <p class="problem small">{t('Verlauf nicht geladen: {error}', { error })}</p>
{:else}
  <Chart {series} {kind} {stacked} {unit} {digits} {height} {label} {refs} {step} {compact} daily={source === 'statistics' && period === 'day'}
    start={range.start} end={range.end} />
{/if}
