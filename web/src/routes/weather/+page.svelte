<script>
  // Weather: readings of an own station (any integration), plus forecast and rain radar.
  // Every section shows up only when its entities are configured (module "weather").
  import { attr, isNone, isOn, num, st, unit, name } from '$lib/ha.svelte.js';
  import { ent, ents, opt } from '$lib/config.svelte.js';
  import { t } from '$lib/i18n.svelte.js';
  import { fmt, label } from '$lib/format.js';
  import * as i from '$lib/icons.js';
  import { load } from '$lib/session.svelte.js';
  import { beaufort, compass, pressureTrend, rainWord, weatherIcon } from '$lib/weather.js';
  import Arrange from '$lib/ui/Arrange.svelte';
  import Forecast from '$lib/ui/Forecast.svelte';
  import HistoryChart from '$lib/ui/HistoryChart.svelte';
  import Icon from '$lib/ui/Icon.svelte';
  import Lightning from '$lib/ui/Lightning.svelte';
  import Radar from '$lib/ui/Radar.svelte';
  import Section from '$lib/ui/Section.svelte';
  import UvScale from '$lib/ui/UvScale.svelte';
  import Values from '$lib/ui/Values.svelte';
  import WindCompass from '$lib/ui/WindCompass.svelte';
  import WindDay from '$lib/ui/WindDay.svelte';

  const W = (role) => ent('weather', role);
  const F = $derived(W('forecast'));
  const a = (k) => attr(F, k);
  const u = (id, fallback) => unit(id) || fallback;

  const TEMP = $derived(W('temperature'));
  const PRESSURE = $derived(W('pressure'));
  const RAIN_DAY = $derived(W('rain_day'));
  const SOLAR = $derived(W('solar_radiation'));

  // Station gone (radio, battery): backup sensor, then the forecast
  const stationTemp = $derived(num(TEMP));
  const temp = $derived(stationTemp ?? num(W('temperature_backup')) ?? a('temperature'));
  const feels = $derived(num(W('feels_like')));
  const wind = $derived(num(W('wind_speed')));
  const gust = $derived(num(W('wind_gust')));
  const dir = $derived(num(W('wind_direction')));
  const avgDir = $derived(num(W('wind_direction_avg')));
  const bft = $derived(beaufort(wind));
  const rate = $derived(num(W('rain_rate')));
  const raining = $derived(isOn(W('raining')) || rate > 0);
  const hasWind = $derived(!!(W('wind_speed') || W('wind_gust') || W('wind_direction')));
  const hasRain = $derived(!!(W('rain_rate') || W('raining') || W('rain_day')));
  const hasLightning = $derived(!!(W('lightning_last') && W('lightning_distance')));

  // Lowest and highest value since midnight, pressure three hours ago
  let hist = $state({ temps: [], pressure3h: null });
  async function refresh() {
    const ids = [TEMP, PRESSURE].filter(Boolean);
    if (!ids.length) return;
    try {
      const data = await load(`/history?entity_id=${ids.join(',')}&hours=24`);
      const midnight = new Date().setHours(0, 0, 0, 0);
      const rows = (id) => (data[id] ?? []).map((p) => ({ t: Date.parse(p.t), v: parseFloat(p.s) })).filter((p) => Number.isFinite(p.v));
      const back = Date.now() - 3 * 36e5;
      const pressure = PRESSURE ? rows(PRESSURE) : [];
      // A trend only after three hours of history
      const p3h = pressure.length && pressure[0].t <= back ? pressure.filter((p) => p.t <= back).at(-1).v : null;
      hist = { temps: TEMP ? rows(TEMP).filter((p) => p.t >= midnight).map((p) => p.v) : [], pressure3h: p3h };
    } catch {
      // without history only min/max and the trend are missing
    }
  }
  $effect(() => {
    refresh();
    const timer = setInterval(refresh, 300000);
    return () => clearInterval(timer);
  });

  const tMin = $derived(stationTemp == null && !hist.temps.length ? null : Math.min(...hist.temps, ...(stationTemp == null ? [] : [stationTemp])));
  const tMax = $derived(stationTemp == null && !hist.temps.length ? null : Math.max(...hist.temps, ...(stationTemp == null ? [] : [stationTemp])));
  const pressure = $derived(num(PRESSURE));
  const delta = $derived(pressure != null && hist.pressure3h != null ? pressure - hist.pressure3h : null);
  const trend = $derived(pressureTrend(delta));

  function lux(v) {
    if (v == null) return '–';
    return v >= 1000 ? `${fmt(v / 1000, v >= 10000 ? 0 : 1)} klx` : `${fmt(v, 0)} lx`;
  }
  const mm = (id, d = 1) => `${fmt(num(id), d)} ${u(id, 'mm')}`;
  const rainRows = $derived(
    [
      ['rain_hour', t('Diese Stunde'), 1],
      ['rain_event', t('Schauer'), 1],
      ['rain_day', t('Heute'), 1],
      ['rain_24h', t('24 Stunden'), 1],
      ['rain_week', t('Woche'), 1],
      ['rain_month', t('Monat'), 0],
      ['rain_year', t('Jahr'), 0]
    ].filter(([r]) => W(r))
  );
  const stationRows = $derived([
    { entity: W('indoor_temperature'), label: t('Innen'), digits: 1 },
    { entity: W('indoor_humidity'), label: t('Feuchte innen'), digits: 0 },
    ...ents('weather', 'batteries').map((id) => ({ entity: id, label: name(id), digits: unit(id) === 'V' ? 2 : 0 }))
  ].filter((r) => r.entity));
</script>

<Arrange page="weather">
  <Section icon={i.mdiThermometer} title={t('Jetzt')}>
    <div class="now">
      {#if F}<Icon path={weatherIcon(st(F))} label={label(st(F))} />{/if}
      <div>
        <div class="value big">{fmt(temp, 1)} {u(TEMP, '°C')}</div>
        <div class="muted">
          {#if feels != null && Math.abs(feels - (temp ?? feels)) >= 0.5}{t('Gefühlt')} {fmt(feels, 1)} {u(TEMP, '°C')}{F ? ' · ' : ''}{/if}{F ? label(st(F)) : ''}
        </div>
      </div>
    </div>
    <div class="values">
      {#if TEMP}
        <div><div class="label">{t('Tiefst heute')}</div><div class="v">{fmt(tMin, 1)} {u(TEMP, '°C')}</div></div>
        <div><div class="label">{t('Höchst heute')}</div><div class="v">{fmt(tMax, 1)} {u(TEMP, '°C')}</div></div>
      {/if}
      {#if W('humidity')}<div><div class="label">{t('Luftfeuchte')}</div><div class="v">{fmt(num(W('humidity')), 0)} %</div></div>{/if}
      {#if W('dewpoint')}<div><div class="label">{t('Taupunkt')}</div><div class="v">{fmt(num(W('dewpoint')), 1)} {u(W('dewpoint'), '°C')}</div></div>{/if}
      {#if PRESSURE}
        <div>
          <div class="label">{t('Luftdruck')}</div>
          <div class="v">{pressure == null ? '–' : Math.round(pressure)} {u(PRESSURE, 'hPa')}</div>
        </div>
        <div>
          <div class="label">{t('Tendenz 3 h')}</div>
          <div class="v trend">
            {#if trend}
              <Icon path={trend.dir > 0 ? i.mdiArrowUp : trend.dir < 0 ? i.mdiArrowDown : i.mdiArrowRight} />
              {fmt(delta, 1)} {u(PRESSURE, 'hPa')}
            {:else}–{/if}
          </div>
          {#if trend}<div class="small muted">{trend.text}</div>{/if}
        </div>
      {/if}
    </div>
    {#if TEMP && isNone(TEMP) && temp != null}
      <p class="problem small">{t('Die Station meldet gerade keine Werte – angezeigt wird der Ersatzfühler oder die Vorhersage.')}</p>
    {/if}
  </Section>

  {#if hasLightning}
    <Section icon={i.mdiWeatherLightning} title={t('Blitze')}>
      <Lightning last={W('lightning_last')} distance={W('lightning_distance')} count={W('lightning_count')} />
    </Section>
  {/if}

  {#if hasWind}
    <Section icon={i.mdiWeatherWindy} title={t('Wind')}>
      <div class="wind">
        <WindCompass {dir} avg={avgDir} speed={wind} {gust} />
        <div class="values one">
          <div>
            <div class="label">{t('Richtung')}</div>
            <div class="v">{wind != null && wind < 1 ? t('Windstill') : t('aus {dir}', { dir: compass(dir) })}</div>
            <div class="small muted">{fmt(dir, 0)}°{W('wind_direction_avg') ? ` · ${t('Mittel 10 min')} ${compass(avgDir)}` : ''}</div>
          </div>
          {#if W('wind_gust')}
            <div>
              <div class="label">{t('Böen')}</div>
              <div class="v">{fmt(gust, 1)} {u(W('wind_gust'), 'km/h')}</div>
              {#if W('wind_gust_max')}<div class="small muted">{t('Max. heute')} {fmt(num(W('wind_gust_max')), 1)} {u(W('wind_gust_max'), 'km/h')}</div>{/if}
            </div>
          {/if}
          <div>
            <div class="label">{t('Beaufort')}</div>
            <div class="v">{bft.bft ?? '–'} Bft</div>
            <div class="small muted">{t(bft.name ?? '')}</div>
          </div>
        </div>
      </div>
    </Section>
  {/if}

  {#if hasRain}
    <Section icon={i.mdiWeatherRainy} title={t('Regen')}>
      <div class="rain">
        <div>
          {#if W('rain_rate')}<div class="value">{fmt(rate, 1)} <span class="muted">{u(W('rain_rate'), 'mm/h')}</span></div>{/if}
          <div class="muted">{raining && !rate ? t('Es regnet') : t(rainWord(rate))}</div>
        </div>
        <span class="pill {raining ? 'yellow' : 'neutral'}">{raining ? t('Regen') : t('Trocken')}</span>
      </div>
      <div class="values">
        {#each rainRows as [role, text, d] (role)}
          <div><div class="label">{t(text)}</div><div class="v">{mm(W(role), d)}</div></div>
        {/each}
      </div>
      {#if RAIN_DAY}
        <h3 class="label">{t('Regen je Tag, 30 Tage')}</h3>
        <HistoryChart hours={720} source="statistics" period="day" stat="change" kind="columns" unit={u(RAIN_DAY, 'mm')} height={140}
          label={t('Regen je Tag in den letzten 30 Tagen')} items={[{ entity: RAIN_DAY, name: t('Regen'), color: 'var(--s1)' }]} />
      {/if}
    </Section>
  {/if}

  {#if W('uv_index') || SOLAR || W('illuminance')}
    <Section icon={i.mdiWeatherSunny} title={t('Sonne & UV')}>
      {#if W('uv_index')}<UvScale uv={num(W('uv_index'))} />{/if}
      <div class="values">
        {#if SOLAR}<div><div class="label">{t('Strahlung')}</div><div class="v">{fmt(num(SOLAR), 0)} W/m²</div></div>{/if}
        {#if W('illuminance')}<div><div class="label">{t('Helligkeit')}</div><div class="v">{lux(num(W('illuminance')))}</div></div>{/if}
      </div>
      {#if SOLAR}
        <HistoryChart hours={24} kind="area" unit="W/m²" digits={0} height={130} label={t('Sonnenstrahlung 24 Stunden')}
          items={[{ entity: SOLAR, name: t('Strahlung'), color: 'var(--s1)' }]} />
      {/if}
    </Section>
  {/if}

  {#if F}
    <Section icon={i.mdiWeatherPartlyCloudy} title={t('Vorhersage')}>
      <Forecast entity={F} kind="hourly" />
    </Section>
  {/if}

  {#if +opt('weather', 'radar_lat') && +opt('weather', 'radar_lng')}
    <Section icon={i.mdiWeatherRainy} title={t('Regenradar')}>
      <Radar lat={+opt('weather', 'radar_lat')} lng={+opt('weather', 'radar_lng')} zoom={+(opt('weather', 'radar_zoom') ?? 7)} />
    </Section>
  {/if}

  {#if F}
    <Section icon={i.mdiWeatherSunny} title={t('7 Tage')}>
      <Forecast entity={F} kind="daily" />
    </Section>
  {/if}

  {#if TEMP}
    <Section icon={i.mdiThermometer} title={t('Temperatur 48 h')}>
      <HistoryChart hours={48} unit={u(TEMP, '°C')} height={170} label={t('Temperatur 48 Stunden')}
        items={[
          { entity: TEMP, name: t('Station'), color: 'var(--s1)' },
          W('dewpoint') && { entity: W('dewpoint'), name: t('Taupunkt'), color: 'var(--s2)' },
          W('temperature_backup') && { entity: W('temperature_backup'), name: name(W('temperature_backup')), color: 'var(--s3)' }
        ].filter(Boolean)} />
    </Section>
  {/if}

  {#if PRESSURE}
    <Section icon={i.mdiGauge} title={t('Luftdruck 48 h')}>
      <HistoryChart hours={48} unit={u(PRESSURE, 'hPa')} digits={1} height={150} compact={false} label={t('Luftdruck 48 Stunden')}
        items={[{ entity: PRESSURE, name: t('Luftdruck'), color: 'var(--s1)' }]} />
    </Section>
  {/if}

  {#if W('wind_speed') && W('wind_gust') && W('wind_direction')}
    <Section icon={i.mdiWeatherWindyVariant} title={t('Wind 24 h')}>
      <WindDay speed={W('wind_speed')} gust={W('wind_gust')} dir={W('wind_direction')} />
    </Section>
  {/if}

  {#if stationRows.length}
    <Section icon={i.mdiAccessPoint} title={t('Station')}>
      <Values items={stationRows} />
    </Section>
  {/if}
</Arrange>

<style>
  .now { display: flex; align-items: center; gap: 0.9rem; margin-bottom: 0.4rem; }
  .now > :global(svg) { width: 3.4rem; height: 3.4rem; color: var(--accent); flex: none; }
  .now .big { font-size: 2.3rem; }
  .trend { display: flex; align-items: center; gap: 0.2rem; }
  .trend :global(svg) { width: 1rem; height: 1rem; color: var(--accent); }
  .wind { display: grid; grid-template-columns: minmax(0, 13rem) minmax(0, 1fr); gap: 1rem; align-items: center; }
  .values.one { grid-template-columns: 1fr; }
  @media (max-width: 719px) { .wind { grid-template-columns: minmax(0, 9.5rem) minmax(0, 1fr); gap: 0.75rem; } }
  @media (max-width: 340px) { .wind { grid-template-columns: 1fr; } }
  .rain { display: flex; align-items: flex-start; justify-content: space-between; gap: 0.75rem; margin-bottom: 0.4rem; }
  h3.label { margin: 0.9rem 0 0.2rem; font-weight: 600; }
</style>
