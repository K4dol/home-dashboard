<script>
  // Heating (module "heating"): heat pump, circuits, storage, brine and air conditioners. Values of
  // the heat pump's settings are shown only, never changed.
  import { attr, isOn, num } from '$lib/ha.svelte.js';
  import { ent, has, items } from '$lib/config.svelte.js';
  import { fmt } from '$lib/format.js';
  import { t } from '$lib/i18n.svelte.js';
  import { ICONS, iconPath } from '$lib/iconNames.js';
  import * as i from '$lib/icons.js';
  import Arrange from '$lib/ui/Arrange.svelte';
  import BrineMinimum from '$lib/ui/BrineMinimum.svelte';
  import Chip from '$lib/ui/Chip.svelte';
  import Chips from '$lib/ui/Chips.svelte';
  import Climate from '$lib/ui/Climate.svelte';
  import CompressorCycles from '$lib/ui/CompressorCycles.svelte';
  import HeatCircuit from '$lib/ui/HeatCircuit.svelte';
  import HeatEnergy from '$lib/ui/HeatEnergy.svelte';
  import HeatPower from '$lib/ui/HeatPower.svelte';
  import HistoryChart from '$lib/ui/HistoryChart.svelte';
  import Section from '$lib/ui/Section.svelte';
  import Slot from '$lib/ui/Slot.svelte';
  import Toggle from '$lib/ui/Toggle.svelte';
  import Values from '$lib/ui/Values.svelte';

  const H = (role) => ent('heating', role);
  const nm = (it) => it.name || attr(it.entity, 'friendly_name') || it.entity;
  const vals = (rows) => rows.filter(([role]) => H(role)).map(([role, label, digits]) => ({ entity: H(role), label: t(label), digits }));

  const buffers = $derived(items('heating', 'buffers').filter((b) => b.entity));
  const WP = $derived(
    vals([
      ['supply', t('Vorlauf')],
      ['return', t('Rücklauf')],
      ['hot_water', t('Warmwasser')],
      ['cop', t('Arbeitszahl'), 2],
      ['cop_total', t('Arbeitszahl ges.'), 2],
      ['runtime', t('Laufzeit'), 0],
      ['starts', t('Starts'), 0],
      ['aux_runtime', t('Heizstab gesamt')],
      ['aux_runtime_hot_water', t('Heizstab Warmwasser')],
      ['outdoor_average', t('Außen 24 h')],
      ['compressor_frequency', t('Verdichter'), 0],
      ['degree_minutes', t('Gradminuten'), 0],
      ['energy_produced', t('Erzeugt'), 0],
      ['energy_used', t('Verbraucht'), 0]
    ])
  );

  // Auxiliary heater: its own power reading, otherwise a binary sensor
  const addKw = $derived(num(H('aux_power')));
  const addOn = $derived(addKw != null ? addKw > 0 : isOn(H('aux_running')));

  const BRINE_IN = $derived(H('brine_in'));
  const BRINE_OUT = $derived(H('brine_out'));
  // While the brine pump stands, the sensors warm up to room temperature: spread only while running
  const brineDt = $derived(
    isOn(H('compressor')) && num(BRINE_IN) != null && num(BRINE_OUT) != null ? num(BRINE_IN) - num(BRINE_OUT) : null
  );
  const SOLE = $derived([
    ...vals([['brine_in', t('Sole ein')], ['brine_out', t('Sole aus')]]),
    ...(BRINE_IN && BRINE_OUT ? [{ entity: BRINE_IN, label: t('Spreizung'), format: () => (brineDt == null ? '–' : `${fmt(brineDt, 1)} K`) }] : []),
    ...(H('brine_delta_target') ? [{ entity: H('brine_delta_target'), label: t('Spreizung Soll'), format: (v) => `${fmt(v, 1)} K` }] : []),
    ...vals([['brine_pump', t('Solepumpe'), 0]])
  ]);
  const hourly = $derived(
    [
      ['hourly_produced', t('Erzeugt'), 'var(--s8)'],
      ['hourly_used', t('Verbraucht'), 'var(--s4)'],
      ['hourly_aux', t('Heizstab Heizung'), 'var(--s3)'],
      ['hourly_aux_hot_water', t('Heizstab Warmwasser'), 'var(--s5)']
    ]
      .filter(([role]) => H(role))
      .map(([role, name, color]) => ({ entity: H(role), name: t(name), color }))
  );
  const hasPump = $derived(H('compressor') || H('supply') || H('power'));
</script>

<Arrange page="heating">
  {#each items('heating', 'climates').filter((c) => c.entity) as c, k (c.entity)}
    <Section id={k === 0 ? 'klima' : undefined} icon={i.mdiAirConditioner} title={nm(c)}>
      <Climate entity={c.entity} label={nm(c)} icon={iconPath(c.icon, ICONS['air-conditioner'])} modes />
    </Section>
  {/each}

  {#if hasPump || items('heating', 'switches').length || H('system')}
    <Section icon={i.mdiHeatPump} title={t('Status')}>
      <Slot name="heating-status" />
      <Chips>
        {#if H('compressor')}<Chip icon={i.mdiHeatPump} tone={isOn(H('compressor')) ? 'red' : 'off'} text={isOn(H('compressor')) ? t('Verdichter läuft') : t('Verdichter aus')} />{/if}
        {#if H('aux_power') || H('aux_running')}<Chip icon={i.mdiHeatingCoil} tone={addOn ? 'red' : 'off'} text={addOn ? (addKw ? t('Heizstab {kw} kW', { kw: fmt(addKw, 1) }) : t('Heizstab läuft')) : t('Heizstab aus')} />{/if}
        {#if H('solar_thermal')}<Chip icon={i.mdiSunWireless} tone={isOn(H('solar_thermal')) ? 'amber' : 'off'} text={isOn(H('solar_thermal')) ? t('Solarthermie an') : t('Solarthermie aus')} />{/if}
      </Chips>
      {#if addOn}
        <p class="small muted">{t('Die Wärmepumpe heizt elektrisch mit dem Heizstab statt mit dem Verdichter.')}</p>
      {/if}
      {#each items('heating', 'switches').filter((x) => x.entity) as sw (sw.entity)}
        <Toggle entity={sw.entity} label={nm(sw)} icon={iconPath(sw.icon, ICONS.radiator)} tone="red" />
      {/each}
      {#if H('system')}<Climate entity={H('system')} label={attr(H('system'), 'friendly_name') ?? t('Heizsystem')} icon={i.mdiHeatPump} readonly />{/if}
    </Section>
  {/if}

  {#each items('heating', 'circuits') as c (c.name)}
    <Section icon={i.mdiHeatingCoil} title={c.name}>
      <HeatCircuit name={c.name} offset={c.offset} curve={c.curve} supply={c.supply} target={c.target} ret={c.return} />
    </Section>
  {/each}

  {#if H('flow') && H('supply') && H('return')}
    <Section icon={i.mdiGauge} title={t('Leistung jetzt')}>
      <HeatPower />
    </Section>
  {/if}

  {#if H('energy_heating') || H('energy_hot_water')}
    <HeatEnergy />
  {/if}

  {#if H('compressor')}
    <Section icon={i.mdiTimerOutline} title={t('Verdichter-Takt')}>
      <CompressorCycles />
    </Section>
  {/if}

  {#if buffers.length}
    <Section icon={i.mdiWaterThermometer} title={t('Speicher')}>
      <Values items={buffers.map((b) => ({ entity: b.entity, label: nm(b) }))} />
      <HistoryChart hours={48} unit="°C" height={170} label={t('Speichertemperaturen 48 Stunden')}
        items={buffers.map((b, k) => ({ entity: b.entity, name: nm(b), color: `var(--s${(k % 8) + 1})` }))} />
    </Section>
  {/if}

  {#if hasPump}
    <Section icon={i.mdiHeatPump} title={t('Wärmepumpe')}>
      <Values items={WP} />
      {#if hourly.length}
        <h3 class="label">{t('Energie je Stunde (48 h)')}</h3>
        <HistoryChart hours={48} source="statistics" period="hour" kind="line" unit="kWh" digits={2} height={150} label={t('Erzeugte und verbrauchte Heizenergie je Stunde')} items={hourly} />
      {/if}
      {#if H('compressor_frequency')}
        <h3 class="label">{t('Verdichter-Frequenz (48 h)')}</h3>
        <HistoryChart hours={48} unit="Hz" digits={0} height={120} label={t('Verdichter-Frequenz 48 Stunden')}
          step items={[{ entity: H('compressor_frequency'), name: t('Frequenz'), color: 'var(--s1)' }]} />
      {/if}
      {#if H('degree_minutes')}
        <h3 class="label">{t('Gradminuten (48 h)')}</h3>
        <HistoryChart hours={48} unit="GM" digits={0} height={130} label={t('Gradminuten 48 Stunden')}
          refs={H('degree_minutes_start') ? [{ v: num(H('degree_minutes_start')), label: t('Start bei {v} GM', { v: fmt(num(H('degree_minutes_start')), 0) }) }] : []}
          items={[{ entity: H('degree_minutes'), name: t('Gradminuten'), color: 'var(--s1)' }]} />
      {/if}
    </Section>
  {/if}

  {#if BRINE_IN && BRINE_OUT}
    <Section icon={i.mdiArrowDown} title={t('Erdsonde')}>
      <Values items={SOLE} />
      <h3 class="label">{t('Sole 48 h')}</h3>
      <HistoryChart hours={48} unit="°C" height={130} label={t('Sole ein und aus 48 Stunden')}
        items={[
          { entity: BRINE_IN, name: t('Sole ein'), color: 'var(--s1)' },
          { entity: BRINE_OUT, name: t('Sole aus'), color: 'var(--s2)' }
        ]} />
      <p class="small muted">{t('Steht die Solepumpe, zeigen die Fühler die Raumtemperatur.')}</p>
      {#if H('compressor_frequency')}
        <h3 class="label">{t('Sole Tagesminimum an Lauftagen (60 Tage)')}</h3>
        <BrineMinimum brineIn={BRINE_IN} brineOut={BRINE_OUT} />
      {/if}
    </Section>
  {/if}
  <Slot name="heating" />
</Arrange>

<style>
  h3.label { margin: 0.9rem 0 0.2rem; font-weight: 600; }
</style>
