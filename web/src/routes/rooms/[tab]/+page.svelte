<script>
  // One tab of the area Rooms: lights, scenes, blinds, switches and thermostats of each room
  // (rooms: in dashboard.yaml or Settings → Setup → Rooms).
  import { attr, call, countOn, isOn } from '$lib/ha.svelte.js';
  import { on } from '$lib/config.svelte.js';
  import { t } from '$lib/i18n.svelte.js';
  import { ICONS, iconPath } from '$lib/iconNames.js';
  import * as i from '$lib/icons.js';
  import { roomLights, roomTabs } from '$lib/rooms.js';
  import Action from '$lib/ui/Action.svelte';
  import Chips from '$lib/ui/Chips.svelte';
  import Climate from '$lib/ui/Climate.svelte';
  import Control from '$lib/ui/Control.svelte';
  import Cover from '$lib/ui/Cover.svelte';
  import Icon from '$lib/ui/Icon.svelte';
  import Light from '$lib/ui/Light.svelte';
  import Section from '$lib/ui/Section.svelte';
  import Select from '$lib/ui/Select.svelte';
  import Toggle from '$lib/ui/Toggle.svelte';
  import WakeSettings from '$lib/ui/WakeSettings.svelte';

  let { data } = $props();
  const tab = $derived(roomTabs().find((x) => x.id === data.tabId));
  // When rooms share a tab, each room's name stands above its cards
  const many = $derived((tab?.rooms.length ?? 0) > 1);
  const nm = (e) => e.name || attr(e.entity, 'friendly_name') || e.entity;

  function allOff(r) {
    const lit = roomLights(r).filter((id) => isOn(id));
    if (lit.length) call('light', 'turn_off', lit);
  }
</script>

{#if !tab}
  <p class="muted">{t('Diesen Raum gibt es nicht (mehr).')} <a href="/rooms/">{t('Zu den Räumen')}</a></p>
{/if}

{#each tab?.rooms ?? [] as r (r.id)}
  {@const n = countOn(roomLights(r))}
  <section class="room" id={r.id}>
    {#if many}
      <h2 class="room-title"><Icon path={r.path} /> {r.name}</h2>
    {/if}
    <div class="columns">
      {#if r.lights?.length || r.scenes?.length || r.selects?.length}
        <Section icon={i.mdiLightbulbGroup} title={t('Licht')}>
          {#snippet actions()}
            {#if (r.lights?.length ?? 0) > 1}
              <button class="small" onclick={() => allOff(r)} disabled={!n}>
                <Icon path={i.mdiLightbulbOff} /> {t('Alle aus')}
              </button>
            {/if}
          {/snippet}
          {#if r.lights?.length}
            <div class="muted small">{n === 0 ? t('Alles aus') : n === 1 ? t('1 Licht an') : t('{n} Lichter an', { n })}</div>
          {/if}
          {#if r.scenes?.length}
            <Chips>
              {#each r.scenes as s (s.entity)}
                <Action entity={s.entity} label={s.name} icon={iconPath(s.icon, ICONS.palette)} tone="amber" />
              {/each}
            </Chips>
          {/if}
          {#each r.lights ?? [] as l (l.entity)}
            <Light entity={l.entity} label={nm(l)} />
          {/each}
          {#each r.selects ?? [] as sel (sel.entity)}
            <Select entity={sel.entity} label={nm(sel)} />
          {/each}
        </Section>
      {/if}

      {#if r.wake && on('automation')}
        <Section icon={i.mdiWeatherSunsetUp} title={t('Wecklicht')}>
          <WakeSettings />
        </Section>
      {/if}

      {#if r.covers?.length}
        <Section icon={i.mdiBlindsHorizontal} title={t('Rollos')}>
          {#each r.covers as c (c.entity)}
            <Cover entity={c.entity} label={nm(c)} />
          {/each}
        </Section>
      {/if}

      {#if r.switches?.length || r.sirens?.length}
        <Section icon={i.mdiToggleSwitch} title={t('Schalter')}>
          {#each r.switches ?? [] as sw (sw.entity)}
            {#if sw.entity.startsWith('switch.') || sw.entity.startsWith('input_boolean.') || sw.entity.startsWith('light.') || sw.entity.startsWith('fan.')}
              <Toggle entity={sw.entity} label={nm(sw)} icon={iconPath(sw.icon, ICONS['power-plug'])} tone={sw.tone ?? 'accent'} />
            {:else}
              <Control entity={sw.entity} label={nm(sw)} icon={sw.icon} tone={sw.tone ?? 'accent'} />
            {/if}
          {/each}
          {#each r.sirens ?? [] as s (s.entity)}
            <Toggle entity={s.entity} label={nm(s)} icon={i.mdiAlarmLight} tone="red" confirm />
          {/each}
        </Section>
      {/if}

      {#if r.climates?.length}
        <Section icon={i.mdiThermometer} title={t('Klima')}>
          {#each r.climates as c (c.entity)}
            <Climate entity={c.entity} label={nm(c)} icon={iconPath(c.icon, ICONS.thermometer)} />
          {/each}
        </Section>
      {/if}

      {#if r.sensors?.length}
        <Section icon={i.mdiGauge} title={t('Werte')}>
          {#each r.sensors as sn (sn.entity)}
            <Control entity={sn.entity} label={nm(sn)} />
          {/each}
        </Section>
      {/if}
    </div>
  </section>
{/each}

<style>
  .room { scroll-margin-top: 4.5rem; }
  .room + .room { margin-top: 1.4rem; }
  .room-title { display: flex; align-items: center; gap: 0.5rem; margin: 0 0 0.6rem; font-size: 1.15rem; }
  .room-title :global(svg) { width: 1.25rem; height: 1.25rem; color: var(--accent); }
  button.small { display: inline-flex; align-items: center; gap: 0.35rem; font-size: 0.85rem; }
</style>
