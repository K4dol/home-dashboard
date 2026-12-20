<script>
  // Electricity and PV (module "energy"): flow now, days, typical day, consumers, price, PV,
  // battery and phases. Every part shows only when its sensors are set up.
  import { isOn, num, st, unit, watts } from '$lib/ha.svelte.js';
  import { ent, has, items, list } from '$lib/config.svelte.js';
  import { currency, endPrice, fmt, fmtW, label } from '$lib/format.js';
  import { t } from '$lib/i18n.svelte.js';
  import { pvStrings } from '$lib/energy.js';
  import * as i from '$lib/icons.js';
  import Arrange from '$lib/ui/Arrange.svelte';
  import BatteryStats from '$lib/ui/BatteryStats.svelte';
  import Chip from '$lib/ui/Chip.svelte';
  import Chips from '$lib/ui/Chips.svelte';
  import EnergyDays from '$lib/ui/EnergyDays.svelte';
  import EnergyFlow from '$lib/ui/EnergyFlow.svelte';
  import EnergySankey from '$lib/ui/EnergySankey.svelte';
  import GridCost from '$lib/ui/GridCost.svelte';
  import HistoryChart from '$lib/ui/HistoryChart.svelte';
  import LoadProfile from '$lib/ui/LoadProfile.svelte';
  import Phases from '$lib/ui/Phases.svelte';
  import PriceChart from '$lib/ui/PriceChart.svelte';
  import Section from '$lib/ui/Section.svelte';
  import Slot from '$lib/ui/Slot.svelte';
  import Tile from '$lib/ui/Tile.svelte';

  const E = (role) => ent('energy', role);
  const sumW = (ids) => {
    const v = list(ids).map(num).filter((x) => x != null);
    return v.length ? v.reduce((s, x) => s + x, 0) : null;
  };
  const strings = $derived(pvStrings().filter((p) => p.power.length));
  const PV_CHART = $derived(
    strings.filter((p) => p.power.length === 1).map((p, k) => ({ entity: p.power[0], name: p.name, color: `var(--s${(k % 8) + 1})` }))
  );

  const grid = $derived(watts(E('grid_power')));
  const bat = $derived(watts(E('battery_power')));
  const batState = $derived(st(E('battery_state')));
  const batW = $derived(Math.round(Math.abs(bat ?? 0)));
  const hasBalance = $derived(has('energy', 'grid_import_energy') && has('energy', 'grid_export_energy'));
  const priceOf = (role) => (role === 'price_low' || role === 'price_avg' || role === 'price_high' ? endPrice(num(E(role))) : num(E(role)));
</script>

<Arrange page="energy">
  <Section icon={i.mdiHomeLightningBolt} title={t('Jetzt')}>
    <EnergyFlow />
    <Chips center>
      {#if E('pv_power')}<Chip icon={i.mdiSolarPowerVariant} tone="amber" text="PV {fmtW(watts(E('pv_power')))}" />{/if}
      {#if E('home_power')}<Chip icon={i.mdiHomeLightningBolt} tone="blue" text="{t('Haus')} {fmtW(watts(E('home_power')))}" />{/if}
      {#if E('grid_power')}<Chip icon={i.mdiTransmissionTower} tone={grid > 0 ? 'red' : 'green'} text="{grid < 0 ? t('Einspeisung') : t('Bezug')} {fmtW(Math.abs(grid ?? 0))}" />{/if}
      {#if E('battery_power')}<Chip icon={i.mdiBatteryCharging} tone="green" text="{t('Akku')} {bat < 0 ? t('lädt') : t('gibt')} {fmtW(Math.abs(bat ?? 0))}" />{/if}
    </Chips>
  </Section>

  {#if hasBalance}
    <Section icon={i.mdiPodium} title={t('Energie je Tag')}>
      <EnergyDays view="balance" />
    </Section>
  {/if}

  {#if E('home_power')}
    <Section icon={i.mdiWeatherSunny} title={t('Typischer Tag')}>
      <LoadProfile />
    </Section>
  {/if}

  {#if hasBalance || items('energy', 'consumers').length}
    <Section icon={i.mdiHomeLightningBolt} title={t('Verbrauch nach Verbraucher')}>
      <EnergySankey />
      {#if items('energy', 'consumers').length}<EnergyDays view="consumers" />{/if}
    </Section>
  {/if}

  {#if E('price') || E('price_market')}
    <Section icon={i.mdiCash} title={t('Strompreis')}>
      <Chips>
        {#if E('price_low')}<Chip icon={i.mdiArrowDownBold} tone="green" text="{fmt(priceOf('price_low'), 3)} {currency()}" title={t('Tiefster Preis heute')} />{/if}
        {#if E('price_avg')}<Chip icon={i.mdiApproximatelyEqual} tone="yellow" text="{fmt(priceOf('price_avg'), 3)} {currency()}" title={t('Durchschnitt heute')} />{/if}
        {#if E('price_high')}<Chip icon={i.mdiArrowUpBold} tone="red" text="{fmt(priceOf('price_high'), 3)} {currency()}" title={t('Höchster Preis heute')} />{/if}
        {#if E('price_rank')}<Chip icon={i.mdiPodium} tone="purple" text="{t('Rang')} {st(E('price_rank')) ?? '–'}" title={t('Rang der aktuellen Viertelstunde')} />{/if}
      </Chips>
      {#if E('price_market')}
        <h3 class="label">{t('Heute (Endpreis inkl. Aufschlag und USt.)')}</h3>
        <PriceChart entity={E('price_market')} day={0} />
        {#if isOn(E('prices_tomorrow'))}
          <h3 class="label">{t('Morgen')}</h3>
          <PriceChart entity={E('price_market')} day={1} />
        {/if}
      {:else}
        <HistoryChart items={[{ entity: E('price'), name: t('Strompreis'), color: 'var(--s1)' }]} hours={48} kind="line" unit="{currency()}/kWh" digits={3} height={140} label={t('Strompreis 48 Stunden')} />
      {/if}
    </Section>
  {/if}

  {#if E('grid_import_energy') && E('price')}
    <Section icon={i.mdiCashCheck} title={t('Stromkosten')}>
      <GridCost />
    </Section>
  {/if}

  {#if strings.length}
    <Section icon={i.mdiSolarPowerVariant} title={t('PV-Anlagen')}>
      <Chips>
        {#each strings as p (p.key)}
          {@const w = sumW(p.power)}
          <Chip icon={i.mdiSolarPowerVariant} tone={(w ?? 0) > 10 ? 'amber' : 'off'} text="{p.name} {fmtW(w)}" />
        {/each}
      </Chips>
      {#if PV_CHART.length}
        <h3 class="label">{t('Letzte 24 h (10-Minuten-Mittel, gestapelt)')}</h3>
        <HistoryChart items={PV_CHART} source="statistics" period="5minute" kind="area" stacked unit="W" digits={0} label={t('PV-Leistung letzte 24 Stunden')} />
      {/if}
    </Section>
  {/if}

  {#if pvStrings().some((p) => p.ids.length)}
    <Section icon={i.mdiSolarPanelLarge} title={t('PV-Ertrag je Tag')}>
      <EnergyDays view="pv" />
    </Section>
  {/if}

  {#if E('battery_soc')}
    <Section icon={i.mdiHomeBattery} title={t('Hausbatterie')}>
      <Tile
        icon={batState === 'charging' ? i.mdiBatteryArrowUp : batState === 'discharging' ? i.mdiBatteryArrowDown : batState === 'idle' ? i.mdiSleep : bat < -10 ? i.mdiBatteryArrowUp : bat > 10 ? i.mdiBatteryArrowDown : i.mdiHomeBattery}
        tone={batState === 'charging' || bat < -10 ? 'green' : batState === 'discharging' || bat > 10 ? 'red' : 'blue'}
        title="{fmt(num(E('battery_soc')), 0)} %"
        sub={bat < -10 ? t('wird mit {w} geladen', { w: fmtW(batW) }) : bat > 10 ? t('wird mit {w} entladen', { w: fmtW(batW) }) : batState ? label(batState) : t('Standby')}
      />
      <Chips>
        {#if E('battery_capacity')}<Chip icon={i.mdiBattery} tone="green" text="{fmt(num(E('battery_capacity')), 1)} {unit(E('battery_capacity'))}" title={t('Kapazität')} />{/if}
        {#if E('battery_voltage')}<Chip icon={i.mdiFlashTriangle} tone="purple" text="{fmt(num(E('battery_voltage')), 1)} V" title={t('Spannung')} />{/if}
        {#if E('grid_status')}<Chip icon={i.mdiTransmissionTowerImport} tone="accent" text={label(st(E('grid_status')))} title={t('Netzstatus')} />{/if}
      </Chips>
      <h3 class="label">{t('Ladestand 48 h')}</h3>
      <HistoryChart items={[{ entity: E('battery_soc'), name: t('Akku'), color: 'var(--s1)' }]} hours={48} kind="area" unit="%" digits={0} height={140} label={t('Akkustand 48 Stunden')} />
      <BatteryStats />
    </Section>
  {/if}

  {#if items('energy', 'phases').length}
    <Section icon={i.mdiFlashTriangle} title={t('Phasen')}>
      <Phases />
    </Section>
  {/if}
  <Slot name="energy" />
</Arrange>

<style>
  h3.label { margin: 0.9rem 0 0.2rem; font-weight: 600; }
</style>
