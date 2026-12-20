<script>
  import { isOn, num, watts } from '$lib/ha.svelte.js';
  import { conf, ent } from '$lib/config.svelte.js';
  import { t } from '$lib/i18n.svelte.js';
  import { carOverview, monthMid, monthRange, STATES } from '$lib/car.js';
  import { fmt, fmtAgo, fmtClock, fmtDate, fmtDay, fmtHours, fmtMonthLong, fmtW } from '$lib/format.js';
  import * as i from '$lib/icons.js';
  import Action from '$lib/ui/Action.svelte';
  import Chart from '$lib/ui/Chart.svelte';
  import Chip from '$lib/ui/Chip.svelte';
  import Chips from '$lib/ui/Chips.svelte';
  import Climate from '$lib/ui/Climate.svelte';
  import Lock from '$lib/ui/Lock.svelte';
  import NumberCtl from '$lib/ui/NumberCtl.svelte';
  import Section from '$lib/ui/Section.svelte';
  import Select from '$lib/ui/Select.svelte';
  import Values from '$lib/ui/Values.svelte';
  import VisitedMap from '$lib/ui/VisitedMap.svelte';

  const C = (role) => ent('car', role);
  const soc = $derived(num(C('soc')));
  const limit = $derived(num(C('limit')) ?? num(C('limit_soc')));
  const charging = $derived(isOn(C('charging')));
  const connected = $derived(isOn(C('connected')));
  const loadpoint = $derived(C('charging') || C('connected') || C('mode') || C('charge_power'));
  const vehicle = $derived(C('climate') || C('lock') || C('wake') || C('flash'));
  const MODES = { off: t('Aus'), pv: t('Nur PV'), minpv: t('Min + PV'), now: t('Schnell'), smart: 'Smart' };

  // ---- TeslaMate ----------------------------------------------------------------------------

  let tm = $state(null);
  let error = $state('');

  async function refresh() {
    try {
      tm = await carOverview();
      error = '';
    } catch (e) {
      error = e.message;
    }
  }

  $effect(() => {
    if (!conf.services.teslamate) return;
    refresh();
    const timer = setInterval(refresh, 300000);
    return () => clearInterval(timer);
  });

  const months = $derived(tm?.months ?? []);
  const range = $derived(monthRange(months));
  const col = (list, f) => list.map((m) => ({ t: monthMid(m.month), v: f(m) }));
  const pct = (a, b) => (b > 0 ? (a / b) * 100 : null);
  const state = $derived(tm?.now ? (STATES[tm.now.state] ?? { text: tm.now.state, tone: 'off' }) : null);

  const tot = $derived(tm?.totals);
  const thisMonth = $derived(months.at(-1));

  // Verbrauch nach Außentemperatur: nur Stufen mit genug Strecke
  const temps = $derived((tm?.temps ?? []).filter((r) => r.km >= 100 && r.wh_km != null));
  const tempMax = $derived(Math.max(1, ...temps.map((r) => r.wh_km)));
  const best = $derived(temps.reduce((b, r) => (!b || r.wh_km < b.wh_km ? r : b), null));
  const cold = $derived(temps.filter((r) => r.temp < 0));
  const coldWhKm = $derived(cold.length ? cold.reduce((s, r) => s + r.wh_km * r.km, 0) / cold.reduce((s, r) => s + r.km, 0) : null);

  // Akku: hochgerechnete Reichweite bei 100 % je Monat
  const battery = $derived((tm?.battery ?? []).filter((r) => r.n >= 5));
  const batteryRange = $derived(monthRange(battery));
  const fade = $derived(battery.length > 1 ? (battery.at(-1).range_full / battery[0].range_full - 1) * 100 : null);

  const tempLabel = (v) => t('{a} bis {b} °C', { a: fmt(v, 0), b: fmt(v + 5, 0) });
  const when = (ms) => `${fmtDay(ms)} ${fmtClock(ms)}`;
</script>

<div class="stack">
  <div class="columns">
    {#if loadpoint}
      <Section icon={i.mdiEvStation} title={t('Laden')}>
        <div class="soc">
          <div class="value">{fmt(soc, 0)} %</div>
          <div class="muted">{C('range') ? `${fmt(num(C('range')), 0)} km ${t('Reichweite')} · ` : ''}{t('Ziel')} {fmt(limit, 0)} %</div>
          <div class="bar socbar" role="meter" aria-valuenow={soc} aria-valuemin="0" aria-valuemax="100" aria-label={t('Ladestand')}>
            <span style="width: {soc ?? 0}%"></span>
            {#if limit}<i style="left: {limit}%"></i>{/if}
          </div>
        </div>
        <Chips>
          <Chip icon={i.mdiCarElectric} tone={charging ? 'green' : connected ? 'blue' : 'off'} text={charging ? t('Lädt') : connected ? t('Verbunden') : t('Nicht angesteckt')} />
          {#if charging && C('charge_power')}<Chip icon={i.mdiFlashTriangle} tone="green" text={fmtW(watts(C('charge_power')))} />{/if}
          {#if isOn(C('plan_active'))}<Chip icon={i.mdiTimerOutline} tone="purple" text={t('Ladeplan aktiv')} />{/if}
        </Chips>
        {#if C('mode')}<Select entity={C('mode')} label={t('Lademodus')} icon={i.mdiSpeedometer} labels={Object.fromEntries(Object.entries(MODES).map(([k, v]) => [k, t(v)]))} />{/if}
        {#if C('limit_soc')}<NumberCtl entity={C('limit_soc')} label={t('Ladelimit')} icon={i.mdiTarget} slider />{/if}
        <Values items={[
          { entity: C('remaining'), label: t('Restzeit'), format: (v) => (v ? fmtHours(v) : '–') },
          { entity: C('session_energy'), label: t('Diese Ladung'), digits: 1 },
          { entity: C('session_price'), label: t('Kosten Ladung'), digits: 2 },
          { entity: C('charge_current'), label: t('Strom'), digits: 1 },
          { entity: C('phases'), label: t('Phasen'), digits: 0 },
          { entity: C('pv_action'), label: t('PV-Status'), format: (_, s) => s }
        ].filter((v) => v.entity)} />
      </Section>
    {/if}

    {#if vehicle}
      <Section icon={i.mdiCarElectric} title={t('Fahrzeug')}>
        {#if C('climate')}<Climate entity={C('climate')} label={t('Klima Fahrzeug')} icon={i.mdiAirConditioner} modes />{/if}
        {#if C('lock')}<Lock entity={C('lock')} label={t('Türen')} />{/if}
        <Chips>
          {#if C('wake')}<Action entity={C('wake')} label={t('Aufwecken')} icon={i.mdiPowerSleep} />{/if}
          {#if C('flash')}<Action entity={C('flash')} label={t('Lichthupe')} icon={i.mdiCarLightHigh} tone="amber" />{/if}
        </Chips>
      </Section>
    {/if}

    {#if tm}
      <Section icon={i.mdiCarInfo} title={t('Überblick')}>
        <div class="head">
          <div>
            <div class="label">{t('Kilometerstand')}</div>
            <div class="value">{fmt(tm.car.odometer, 0)} km</div>
          </div>
          {#if state}
            <Chips><Chip icon={i.mdiCarElectric} tone={state.tone} text="{state.text} · {fmtAgo(tm.now.since)}" /></Chips>
          {/if}
        </div>
        <div class="values">
          <div><div class="label">{t('Dieses Jahr')}</div><div class="v">{fmt(tot.km_year, 0)} km</div></div>
          <div><div class="label">{t('Diesen Monat')}</div><div class="v">{fmt(tot.km_month, 0)} km</div></div>
          <div><div class="label">{t('Ø Verbrauch 12 Mon.')}</div><div class="v">{fmt(tot.wh_km_year, 0)} Wh/km</div></div>
          <div><div class="label">{t('Fahrten')}</div><div class="v">{fmt(tot.drives, 0)}</div></div>
          <div><div class="label">{t('Geladen')}</div><div class="v">{fmt(tot.kwh, 0)} kWh</div></div>
          <div><div class="label">{t('Davon Schnellladen')}</div><div class="v">{fmt(pct(tot.kwh_dc, tot.kwh), 0)} %</div></div>
          <div><div class="label">{t('Ladeverluste')}</div><div class="v">{fmt(pct(tot.kwh_used - tot.kwh, tot.kwh_used), 1)} %</div></div>
          <div><div class="label">{t('Software')}</div><div class="v">{tm.car.firmware ?? '–'}</div></div>
        </div>
        <p class="small muted foot">{t('{model} · in TeslaMate seit {a}', { model: tm.car.model, a: fmtDate(tm.car.since) })}</p>
      </Section>
    {/if}
  </div>

  {#if error}
    <Section icon={i.mdiCarInfo} title={t('TeslaMate')}>
      <p class="problem small">{t('Fahrdaten nicht geladen: {error}', { error })}</p>
    </Section>
  {/if}

  {#if tm}
    <Section icon={i.mdiMapMarkerPath} title={t('Unterwegs gewesen')}>
      <VisitedMap position={tm.position} />
    </Section>

    <div class="columns">
      <Section icon={i.mdiRoadVariant} title={t('Fahrten je Monat')}>
        <div class="values">
          <div><div class="label">{fmtMonthLong(thisMonth && monthMid(thisMonth.month))}</div><div class="v">{fmt(thisMonth?.km, 0)} km</div></div>
          <div><div class="label">{t('Fahrten')}</div><div class="v">{fmt(thisMonth?.drives, 0)}</div></div>
          <div><div class="label">{t('Am Steuer')}</div><div class="v">{fmtHours(thisMonth?.hours)}</div></div>
        </div>
        <Chart kind="columns" monthly unit="km" digits={0} height={160} {...range}
          label={t('Gefahrene Kilometer je Monat')}
          series={[{ name: t('Strecke'), color: 'var(--s1)', points: col(months, (m) => m.km) }]} />
        <h3 class="label sub">{t('Verbrauch je Monat')}</h3>
        <Chart kind="line" monthly unit="Wh/km" digits={0} height={130} {...range}
          refs={tot.wh_km_year ? [{ v: tot.wh_km_year, label: `Ø ${fmt(tot.wh_km_year, 0)}` }] : []}
          label={t('Durchschnittsverbrauch je Monat in Wattstunden pro Kilometer')}
          series={[{ name: t('Verbrauch'), color: 'var(--s1)', points: col(months.filter((m) => m.wh_km != null && m.km >= 50), (m) => m.wh_km) }]} />
      </Section>

      <Section icon={i.mdiBatteryCharging} title={t('Laden je Monat')}>
        <div class="values">
          <div><div class="label">{fmtMonthLong(thisMonth && monthMid(thisMonth.month))}</div><div class="v">{fmt((thisMonth?.ac ?? 0) + (thisMonth?.dc ?? 0), 0)} kWh</div></div>
          <div><div class="label">{t('Ladungen')}</div><div class="v">{fmt(thisMonth?.charges, 0)}</div></div>
          <div><div class="label">{t('Ladungen gesamt')}</div><div class="v">{fmt(tot.charges, 0)}</div></div>
        </div>
        <Chart kind="columns" stacked monthly unit="kWh" digits={0} height={180} {...range}
          label={t('Geladene Energie je Monat, Wechselstrom und Schnellladen')}
          series={[
            { name: t('AC (Wallbox, Steckdose)'), color: 'var(--s1)', points: col(months, (m) => m.ac) },
            { name: t('DC (Schnellladen)'), color: 'var(--s2)', points: col(months, (m) => m.dc) }
          ]} />
      </Section>

      <Section icon={i.mdiThermometerLines} title={t('Verbrauch und Temperatur')}>
        {#if best && coldWhKm}
          <p class="small muted lead">
            {t('Unter 0 °C braucht das Auto')} <b>{t('{a} % mehr', { a: fmt(pct(coldWhKm - best.wh_km, best.wh_km), 0) })}</b> {t('als bei {a}.', { a: tempLabel(best.temp) })}
          </p>
        {/if}
        <ul class="bars">
          {#each temps as r (r.temp)}
            <li>
              <span class="t">{tempLabel(r.temp)}</span>
              <span class="track"><span style="width: {(r.wh_km / tempMax) * 100}%" class:best={r === best}></span></span>
              <b>{fmt(r.wh_km, 0)}</b>
              <span class="km muted">{fmt(r.km, 0)} km</span>
            </li>
          {/each}
        </ul>
        <p class="small muted foot">{t('Wh/km je Außentemperatur, Fahrten ab 5 km')}</p>
      </Section>

      <Section icon={i.mdiBatteryHeartVariant} title={t('Akku')}>
        <div class="head">
          <div>
            <div class="label">{t('Reichweite bei 100 %')}</div>
            <div class="value">{fmt(battery.at(-1)?.range_full, 0)} km</div>
          </div>
          {#if fade != null}
            <p class="small muted">{t('{a} % seit {b}', { a: fmt(fade, 1), b: fmtMonthLong(monthMid(battery[0].month)) })}</p>
          {/if}
        </div>
        <Chart kind="line" monthly unit="km" digits={0} height={150} {...batteryRange}
          label={t('Hochgerechnete Reichweite bei vollem Akku je Monat')}
          series={[{ name: t('Reichweite 100 %'), color: 'var(--s1)', points: battery.map((b) => ({ t: monthMid(b.month), v: b.range_full })) }]} />
        <p class="small muted foot">{t('Hochgerechnet aus dem Ladestand am Ende jeder Ladung (ab 40 %)')}</p>
      </Section>
    </div>

    <div class="tables">
      <Section icon={i.mdiHistory} title={t('Letzte Fahrten')}>
        <div class="table-wrap">
          <table>
            <thead>
              <tr><th>{t('Start')}</th><th>{t('Strecke')}</th><th class="num">km</th><th class="num">{t('Dauer')}</th><th class="num">Wh/km</th><th class="num">°C</th></tr>
            </thead>
            <tbody>
              {#each tm.drives as d (d.start)}
                <tr>
                  <td class="muted">{when(d.start)}</td>
                  <td class="route">{d.from ?? '–'} → {d.to ?? '–'}</td>
                  <td class="num">{fmt(d.km, 1)}</td>
                  <td class="num">{fmtHours(d.minutes / 60)}</td>
                  <td class="num">{d.km >= 3 ? fmt(d.wh_km, 0) : '–'}</td>
                  <td class="num">{fmt(d.temp, 0)}</td>
                </tr>
              {/each}
            </tbody>
          </table>
        </div>
      </Section>

      <Section icon={i.mdiEvStation} title={t('Letzte Ladungen')}>
        <div class="table-wrap">
          <table>
            <thead>
              <tr><th>{t('Start')}</th><th>{t('Ort')}</th><th class="num">kWh</th><th class="num">{t('Ladestand')}</th><th class="num">{t('Dauer')}</th><th class="num">{t('max.')}</th></tr>
            </thead>
            <tbody>
              {#each tm.charges as c (c.start)}
                <tr>
                  <td class="muted">{when(c.start)}</td>
                  <td class="route">{#if c.dc}<span class="pill neutral">DC</span> {/if}{c.place ?? '–'}</td>
                  <td class="num">{fmt(c.kwh, 1)}</td>
                  <td class="num">{fmt(c.soc_start, 0)} → {fmt(c.soc_end, 0)} %</td>
                  <td class="num">{fmtHours(c.minutes / 60)}</td>
                  <td class="num">{c.power_max ? `${fmt(c.power_max, 0)} kW` : '–'}</td>
                </tr>
              {/each}
            </tbody>
          </table>
        </div>
      </Section>
    </div>
  {:else if !error && conf.services.teslamate}
    <p class="empty">{t('Fahrdaten werden geladen …')}</p>
  {/if}
</div>

<style>
  .soc { margin-bottom: 0.5rem; }
  .socbar { position: relative; height: 12px; overflow: visible; }
  .socbar span { border-radius: 1px; background: var(--green); }
  .socbar i { position: absolute; top: -3px; bottom: -3px; width: 2px; background: var(--text); }

  .head { display: flex; align-items: flex-end; justify-content: space-between; gap: 1rem; flex-wrap: wrap; padding-bottom: 0.6rem; margin-bottom: 0.3rem; border-bottom: 1px solid var(--rule); }
  .head p { margin: 0; }
  h3.sub { margin: 0.9rem 0 0.2rem; font-weight: 600; }
  .foot { margin: 0.6rem 0 0; }
  .lead { margin: 0 0 0.6rem; }
  .lead b { color: var(--text); font-weight: 650; }

  .bars { list-style: none; margin: 0; padding: 0; display: grid; gap: 0.35rem; }
  .bars li { display: grid; grid-template-columns: 6.5rem 1fr 2.4rem 4.2rem; align-items: center; gap: 0.6rem; font-size: 0.85rem; font-variant-numeric: tabular-nums; }
  .bars .t { color: var(--muted); white-space: nowrap; }
  .bars .track { height: 10px; background: var(--sunk); border-radius: 1px; overflow: hidden; }
  .bars .track span { display: block; height: 100%; background: var(--s1); opacity: 0.55; border-radius: 1px; }
  .bars .track span.best { opacity: 1; }
  .bars b { text-align: right; font-weight: 650; }
  .bars .km { text-align: right; font-size: 0.78rem; }

  .tables { display: grid; gap: 0.75rem; grid-template-columns: repeat(auto-fit, minmax(min(100%, 520px), 1fr)); align-items: start; }
  td.route { max-width: 22rem; overflow: hidden; text-overflow: ellipsis; }
</style>
