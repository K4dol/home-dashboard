<script>
  import { t } from '$lib/i18n.svelte.js';
  // Pflanzen mit Bodenfeuchte-Fühler (config/dashboard.yaml → plants). Ohne Gieß-Schwelle keine
  // Meldung: erst Daten sammeln, die Werte kurz vor dem Gießen zeigen, wo sie hingehört.
  import { entity, num, toast } from '$lib/ha.svelte.js';
  import { fmt, fmtAgo, fmtDateTime } from '$lib/format.js';
  import * as i from '$lib/icons.js';
  import { suggestion, waterings } from '$lib/plants.js';
  import { load, session } from '$lib/session.svelte.js';
  import Arrange from '$lib/ui/Arrange.svelte';
  import Chip from '$lib/ui/Chip.svelte';
  import Chips from '$lib/ui/Chips.svelte';
  import HistoryChart from '$lib/ui/HistoryChart.svelte';
  import Icon from '$lib/ui/Icon.svelte';
  import Section from '$lib/ui/Section.svelte';
  import Tile from '$lib/ui/Tile.svelte';

  // Bodenfeuchte-Fühler (z. B. Ecowitt WH51)
  const SLOTS = 4;

  let plants = $state([]);
  let error = $state('');
  // id → [{ t, before, after }] aus den letzten 30 Tagen
  let found = $state({});
  // id → Schwelle, die gerade eingestellt (noch nicht gespeichert) wird
  let draft = $state({});
  let busy = $state(false);

  async function refresh() {
    try {
      plants = (await load('/plants')).plants;
      error = '';
    } catch (e) {
      error = e.message;
      return;
    }
    for (const p of plants) {
      try {
        const data = await load(`/statistics?entity_id=${p.moisture}&hours=720&period=hour&types=mean`);
        const pts = (data[p.moisture] ?? [])
          .map((r) => ({ t: typeof r.start === 'number' ? r.start : Date.parse(r.start), v: r.mean }))
          .filter((r) => Number.isFinite(r.v));
        found[p.id] = waterings(pts).reverse();
      } catch {
        found[p.id] = [];
      }
    }
  }

  $effect(() => {
    refresh();
    const timer = setInterval(refresh, 600000);
    return () => clearInterval(timer);
  });

  const canSet = $derived(!!session.perms?.control);

  function tone(m, below) {
    if (m == null) return 'off';
    if (below == null) return 'cyan';
    if (m < below) return 'red';
    return m < below + 5 ? 'yellow' : 'green';
  }

  function status(m, p) {
    if (m == null) return t('kein Wert');
    if (p.water_below == null) return t('Daten sammeln, keine Meldung');
    if (m < p.water_below || p.dry) return t('gießen');
    return m < p.water_below + 5 ? t('bald gießen') : t('feucht genug');
  }

  const battery = (v) =>
    v == null
      ? { icon: i.mdiBattery, tone: 'off', text: t('Batterie –') }
      : v < 1.1
        ? { icon: i.mdiBatteryAlert, tone: 'red', text: t('Batterie {a} V · tauschen', { a: fmt(v, 2) }) }
        : { icon: i.mdiBattery, tone: 'green', text: t('Batterie {a} V', { a: fmt(v, 2) }) };

  const shown = (p) => draft[p.id] ?? p.water_below;

  function bump(p, d) {
    const start = shown(p) ?? suggestion(found[p.id] ?? []) ?? Math.round(num(p.moisture) ?? 20);
    draft[p.id] = Math.min(90, Math.max(1, start + d));
  }

  async function save(p, value) {
    busy = true;
    try {
      const r = await load(`/plants/${p.id}`, { method: 'PUT', body: JSON.stringify({ water_below: value }) });
      Object.assign(p, r);
      delete draft[p.id];
      toast(value == null ? t('{name}: Meldung aus', { name: p.name }) : t('{name}: Meldung unter {value} %', { name: p.name, value }));
    } catch (e) {
      toast(e.message);
    } finally {
      busy = false;
    }
  }
</script>

{#if error}
  <p class="problem">{t('Pflanzen nicht geladen: {error}', { error })}</p>
{/if}

<Arrange page="plants">
  {#each plants as p (p.id)}
    {@const m = num(p.moisture)}
    {@const list = found[p.id] ?? []}
    {@const hint = suggestion(list)}
    {@const b = battery(p.battery ? num(p.battery) : null)}
    <Section id={p.id} icon={i.mdiSprout} title={p.name}>
      <div class="stack">
        <Tile icon={i.mdiWaterPercent} tone={tone(m, p.water_below)} title={t('Bodenfeuchte {a} %', { a: fmt(m, 0) })}
          sub="{status(m, p)} · {fmtAgo(entity(p.moisture)?.last_changed)}" />
        <Chips>
          {#if p.battery}<Chip icon={b.icon} tone={b.tone} text={b.text} />{/if}
          <Chip icon={i.mdiBellRing} tone={p.water_below == null ? 'off' : 'accent'}
            text={p.water_below == null ? t('Meldung aus') : t('Meldung unter {water_below} %', { water_below: p.water_below })} />
        </Chips>

        <h3 class="label">{t('Verlauf 7 Tage')}</h3>
        <HistoryChart hours={168} source="statistics" period="hour" unit="%" digits={0} height={170}
          label={t('Bodenfeuchte {name} 7 Tage', { name: p.name })}
          refs={p.water_below != null ? [{ v: p.water_below, label: t('Gießen unter {water_below} %', { water_below: p.water_below }) }] : []}
          items={[{ entity: p.moisture, name: t('Bodenfeuchte'), color: 'var(--s1)' }]} />

        <h3 class="label">{t('Gießen erkannt (30 Tage)')}</h3>
        {#if list.length}
          <ul class="rows">
            {#each list as w (w.t)}
              <li>
                <span>{fmtDateTime(w.t)}</span>
                <span class="num">{fmt(w.before, 0)} % → {fmt(w.after, 0)} %</span>
              </li>
            {/each}
          </ul>
        {:else}
          <p class="muted small">{t('Noch nichts erkannt. Ein Anstieg um mindestens 8 Punkte zählt als Gießen (draußen auch kräftiger Regen).')}</p>
        {/if}

        <div class="ctl">
          <span class="ico tone-accent"><Icon path={i.mdiWateringCan} /></span>
          <div>
            <div class="name">{t('Meldung zum Gießen')}</div>
            <div class="sub">
              {shown(p) == null ? 'aus' : t('unter {a} %', { a: shown(p) })}{hint != null ? t(' · Vorschlag {hint} %', { hint }) : ''}
            </div>
          </div>
          {#if canSet}
            <div class="row">
              <button class="icon-btn" onclick={() => bump(p, -1)} disabled={busy || shown(p) === 1} aria-label={t('Weniger')}><Icon path={i.mdiMinus} /></button>
              <button class="icon-btn" onclick={() => bump(p, 1)} disabled={busy || shown(p) === 90} aria-label={t('Mehr')}><Icon path={i.mdiPlus} /></button>
            </div>
          {/if}
        </div>
        {#if canSet && (draft[p.id] != null || p.water_below != null)}
          <div class="row end">
            {#if p.water_below != null}
              <button onclick={() => save(p, null)} disabled={busy}>{t('Meldung aus')}</button>
            {/if}
            {#if draft[p.id] != null && draft[p.id] !== p.water_below}
              <button onclick={() => delete draft[p.id]} disabled={busy}>{t('Verwerfen')}</button>
              <button class="primary" onclick={() => save(p, draft[p.id])} disabled={busy}>{t('Speichern')}</button>
            {/if}
          </div>
        {/if}
        {#if p.water_below == null}
          <p class="muted small">
            {t('Noch keine Meldung: erst ein paar Mal gießen und den Verlauf aufzeichnen. Der Wert kurz vor dem Gießen zeigt, wo die Schwelle hingehört{a}. Gemeldet wird nach einer halben Stunde unter der Schwelle, dann täglich zwischen 8 und 20 Uhr, bis gegossen ist.', { a: hint != null ? t(' – der Vorschlag ist der mittlere davon') : '' })}
          </p>
        {/if}
      </div>
    </Section>
  {/each}
</Arrange>

{#if plants.length && plants.length < SLOTS}
  <p class="muted small foot">{t('{length} von {SLOTS} Fühlern in Betrieb.', { length: plants.length, SLOTS })}</p>
{/if}

<style>
  .stack { display: grid; gap: 0.6rem; }
  .stack h3 { margin: 0.4rem 0 0; }
  .rows { list-style: none; margin: 0; padding: 0; }
  .rows li { display: flex; justify-content: space-between; gap: 1rem; padding: 0.4rem 0; border-top: 1px solid var(--rule); }
  .rows li:first-child { border-top: none; }
  .num { font-variant-numeric: tabular-nums; white-space: nowrap; }
  .row { display: flex; gap: 0.4rem; }
  .end { justify-content: flex-end; flex-wrap: wrap; }
  .foot { margin-top: 1rem; }
</style>
