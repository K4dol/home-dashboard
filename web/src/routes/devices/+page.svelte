<script>
  // Devices: robot vacuums, 3D printer, laser, pool and every configured appliance. Each section shows
  // up only when its module is switched on.
  import { appliances } from '$lib/appliances.js';
  import { inOrder } from '$lib/arrange.svelte.js';
  import { conf, ent, ents, on } from '$lib/config.svelte.js';
  import { attr, entity, isOn, num, st } from '$lib/ha.svelte.js';
  import { t } from '$lib/i18n.svelte.js';
  import { fmt, fmtClock, fmtHours, fmtRemaining, label } from '$lib/format.js';
  import * as i from '$lib/icons.js';
  import { poolWinter, setPoolWinter, winterEntity } from '$lib/pool.js';
  import Action from '$lib/ui/Action.svelte';
  import ApplianceCard from '$lib/ui/ApplianceCard.svelte';
  import Arrange from '$lib/ui/Arrange.svelte';
  import Camera from '$lib/ui/Camera.svelte';
  import Chip from '$lib/ui/Chip.svelte';
  import Chips from '$lib/ui/Chips.svelte';
  import Control from '$lib/ui/Control.svelte';
  import Fan from '$lib/ui/Fan.svelte';
  import LaserCard from '$lib/ui/LaserCard.svelte';
  import Light from '$lib/ui/Light.svelte';
  import NumberCtl from '$lib/ui/NumberCtl.svelte';
  import Section from '$lib/ui/Section.svelte';
  import Toggle from '$lib/ui/Toggle.svelte';
  import Vacuums from '$lib/ui/Vacuums.svelte';
  import Values from '$lib/ui/Values.svelte';

  // 3D printer (Bambu Lab): the other entities share the prefix of the status sensor
  const printer = $derived(ent('printer', 'printer'));
  const P = $derived(printer ? printer.replace(/^sensor\./, '').replace(/_print_status$/, '') : '');
  const ps = (key) => `sensor.${P}_${key}`;
  const printerCam = $derived(ent('printer', 'camera') ?? (entity(`camera.${P}_camera`) ? `camera.${P}_camera` : undefined));
  const BUTTON = { pause: [i.mdiPause, 'accent'], resume: [i.mdiPlay, 'green'], stop: [i.mdiStop, 'red'] };
  const buttonKind = (id) => Object.keys(BUTTON).find((k) => id.includes(k));

  // Timer: running → left from finishes_at, paused → remaining
  function timerText(id) {
    const s = st(id);
    if (s === 'active') {
      const end = attr(id, 'finishes_at');
      return end ? t('läuft bis {time}', { time: fmtClock(end) }) : t('läuft');
    }
    if (s === 'paused') return t('pausiert · noch {left}', { left: fmtRemaining(attr(id, 'remaining')) });
    return label(s);
  }

  const pump = $derived(ent('pool', 'pump'));
  const list = $derived(appliances());
  const jump = $derived([
    conf.vacuum.length && ['vacuum', t('Staubsauger'), i.mdiRobotVacuum],
    printer && on('printer') && ['printer', t('3D-Drucker'), i.mdiPrinter3d],
    on('laser') && ['laser', t('Laser'), i.mdiLaserPointer],
    on('pool') && ['pool', t('Pool'), i.mdiPool],
    ...list.map((a) => [a.id, a.name, a.path])
  ].filter(Boolean));
</script>

{#if jump.length > 1}
  <nav class="jump" aria-label={t('Zu Gerät springen')}>
    {#each inOrder('devices', jump, ([id]) => id) as [id, text, icon] (id)}
      <Chip {icon} tone="accent" {text} href="#{id}" />
    {/each}
  </nav>
{/if}

{#if !jump.length}
  <p class="muted">{t('Noch keine Geräte eingerichtet – unter Einstellungen → Einrichtung lassen sich Staubsauger, 3D-Drucker, Laser, Pool und Geräte hinzufügen.')}</p>
{/if}

<Arrange page="devices">
  {#if conf.vacuum.length}
    <Section id="vacuum" icon={i.mdiRobotVacuum} title={t('Staubsauger')}>
      <Vacuums />
    </Section>
  {/if}

  {#if printer && on('printer')}
    <Section id="printer" icon={i.mdiPrinter3d} title={t('3D-Drucker')}>
      {#if printerCam}<Camera entity={printerCam} interval={3000} alt={t('Kamera 3D-Drucker')} />{/if}
      <Chips>
        <Chip icon={i.mdiPrinter3dNozzle} tone={st(printer) === 'running' ? 'purple' : 'off'} text={label(st(printer))} />
        {#if entity(ps('print_progress'))}<Chip text="{fmt(num(ps('print_progress')), 0)} %" />{/if}
        {#if entity(ps('current_layer'))}<Chip text="{t('Schicht')} {st(ps('current_layer')) ?? '–'}" />{/if}
        {#if entity(ps('nozzle_temperature'))}<Chip icon={i.mdiThermometer} tone="red" text="{t('Düse')} {fmt(num(ps('nozzle_temperature')), 0)} °C" />{/if}
        {#if entity(ps('bed_temperature'))}<Chip icon={i.mdiThermometer} tone="yellow" text="{t('Bett')} {fmt(num(ps('bed_temperature')), 0)} °C" />{/if}
      </Chips>
      <Values items={[
        { entity: ps('current_stage'), label: t('Phase') },
        { entity: ps('end_time'), label: t('Fertig um'), format: (_, s) => (s && !isNaN(Date.parse(s)) ? fmtClock(s) : s) }
      ].filter((v) => entity(v.entity))} />
      {#each ents('printer', 'lights') as id (id)}<Light entity={id} label={attr(id, 'friendly_name')} />{/each}
      {#each ents('printer', 'fans') as id (id)}<Fan entity={id} label={attr(id, 'friendly_name')} />{/each}
      <Chips>
        {#each ents('printer', 'buttons') as id (id)}
          {@const k = buttonKind(id)}
          <Action entity={id} label={attr(id, 'friendly_name')} icon={BUTTON[k]?.[0] ?? i.mdiPlay} tone={BUTTON[k]?.[1] ?? 'accent'}
            confirm={k === 'stop' ? t('Wirklich abbrechen?') : undefined} />
        {/each}
      </Chips>
    </Section>
  {/if}

  {#if on('laser')}
    <Section id="laser" icon={i.mdiLaserPointer} title={t('Laser')}>
      <LaserCard />
    </Section>
  {/if}

  {#if on('pool')}
    <Section id="pool" icon={i.mdiPool} title={t('Pool')}>
      {#if !poolWinter()}
        {#if pump}
          <Toggle entity={pump} label={t('Poolpumpe')} icon={i.mdiPool} tone="cyan"
            sub="{isOn(pump) ? t('läuft') : t('aus')}{ent('pool', 'runtime') ? ` · ${t('heute')} ${fmtHours(num(ent('pool', 'runtime')))}` : ''}" />
        {/if}
        {#if ent('pool', 'light')}<Control entity={ent('pool', 'light')} label={t('Poollicht')} />{/if}
        {#if ent('pool', 'target')}<NumberCtl entity={ent('pool', 'target')} label={t('Mindestlaufzeit pro Tag')} />{/if}
        <Values items={[
          ...ents('pool', 'timers').map((id) => ({ entity: id, label: attr(id, 'friendly_name') ?? id, format: () => timerText(id) })),
          ...ents('pool', 'values').map((id) => ({ entity: id, label: attr(id, 'friendly_name') ?? id }))
        ]} />
        {#each ents('pool', 'automations') as id (id)}<Control entity={id} />{/each}
      {/if}
      {#if winterEntity()}
        <Toggle entity={winterEntity()} label={t('Wintermodus')} icon={i.mdiSnowflake} tone="blue" confirm onflip={setPoolWinter}
          sub={poolWinter() ? t('Pumpe und Automatik sind aus') : t('Schaltet Pumpe und Automatik ab')} />
      {/if}
    </Section>
  {/if}

  {#each list as a (a.id)}
    <Section id={a.id} icon={a.path} title={a.name}>
      <ApplianceCard {a} />
    </Section>
  {/each}
</Arrange>

<style>
  .jump { display: flex; gap: 0.4rem; overflow-x: auto; padding-bottom: 0.4rem; margin: -0.25rem 0 0.9rem; scrollbar-width: none; }
</style>
