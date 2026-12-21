<script>
  import { attr, call, countOn, entity, isOn, num, st, toggle, watts } from '$lib/ha.svelte.js';
  import { conf, ent, ents, has, items, list, on, opt } from '$lib/config.svelte.js';
  import { endPrice, fmt, fmtAgo, fmtDay, fmtHours, fmtLongDay, fmtW, label } from '$lib/format.js';
  import { t } from '$lib/i18n.svelte.js';
  import { ICONS, iconPath } from '$lib/iconNames.js';
  import * as i from '$lib/icons.js';
  import { roomHref, roomLights, rooms } from '$lib/rooms.js';
  import { weatherIcon } from '$lib/weather.js';
  import { lightAuto } from '$lib/automatik.js';
  import { appliances, status } from '$lib/appliances.js';
  import { laser, laserStatus, watchLaser } from '$lib/laser.svelte.js';
  import { babyActive, babyCrying } from '$lib/babycam.js';
  import { session } from '$lib/session.svelte.js';
  import { ACTIVITY, active, activity, robots, roomName } from '$lib/vacuum.js';
  import Chapter from '$lib/Chapter.svelte';
  import Arrange from '$lib/ui/Arrange.svelte';
  import ArrangeButton from '$lib/ui/ArrangeButton.svelte';
  import Automatik from '$lib/ui/Automatik.svelte';
  import BabyCard from '$lib/ui/BabyCard.svelte';
  import Camera from '$lib/ui/Camera.svelte';
  import Chip from '$lib/ui/Chip.svelte';
  import Chips from '$lib/ui/Chips.svelte';
  import Forecast from '$lib/ui/Forecast.svelte';
  import Icon from '$lib/ui/Icon.svelte';
  import Slot from '$lib/ui/Slot.svelte';
  import Tile from '$lib/ui/Tile.svelte';
  import Widget from '$lib/ui/Widget.svelte';

  const E = (role) => ent('energy', role);
  const W = (role) => ent('weather', role);
  const H = (role) => ent('heating', role);
  const CAR = (role) => ent('car', role);

  // ---- Notices: only what needs attention right now -------------------------------------
  const isoDay = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;

  const waste = $derived.by(() => {
    const bins = ents('waste', 'schedules');
    const today = isoDay(new Date());
    const dates = bins.flatMap((e) => Object.keys(entity(e)?.attributes ?? {}).filter((k) => /^20\d\d-\d\d-\d\d$/.test(k)));
    const next = dates.filter((d) => d >= today).sort()[0];
    if (!next) return { types: t('Abholung'), date: null };
    const types = bins.map((e) => attr(e, next)).filter(Boolean).map((x) => x.replace(/ \d+-wöchentlich/, ''));
    return { types: types.join(' + ') || t('Abholung'), date: next };
  });

  // Baby monitor on: card on top (only with the camera right), crying turns the state red
  const baby = $derived(on('babycam') && babyActive() && !!session.perms?.camera);

  // Grid status: binary sensor off = no grid; a sensor with the outage/backup values of the options
  const grid = $derived.by(() => {
    const id = E('grid_status');
    if (!id) return null;
    const v = st(id);
    if (id.startsWith('binary_sensor.')) return v === 'off' ? 'outage' : null;
    if ((opt('energy', 'outage_states') ?? []).includes(v)) return 'outage';
    if ((opt('energy', 'backup_states') ?? []).includes(v)) return 'backup';
    return null;
  });

  /** Condition of a notice: "on", "off", "below 20", "above 30", "= value" */
  function holds(id, when = 'on') {
    const w = String(when).trim();
    const m = w.match(/^(below|above|<|>)\s*(-?[\d.]+)$/);
    if (m) {
      const v = num(id);
      return v != null && (m[1] === 'below' || m[1] === '<' ? v < +m[2] : v > +m[2]);
    }
    if (w.startsWith('=')) return st(id) === w.slice(1).trim();
    return st(id) === w;
  }

  const news = $derived.by(() => {
    const out = [];
    if (baby && babyCrying()) {
      out.push({ icon: i.mdiEmoticonCryOutline, tone: 'red', title: t('Baby weint'), sub: t('Geschrei erkannt · gerade'), href: '/babycam/' });
    }
    const days = num(ent('waste', 'days'));
    if (on('waste') && days != null && days < 3) {
      out.push({
        icon: i.mdiTrashCan,
        tone: days === 0 ? 'red' : 'yellow',
        title: days === 0 ? t('Müll kommt heute') : days === 1 ? t('Müll kommt morgen') : t('Müllabfuhr in {n} Tagen', { n: days }),
        sub: `${waste.types}${waste.date ? ` · ${fmtDay(waste.date)}` : ''}`
      });
    }
    if (grid) {
      const src = st(E('grid_status'));
      out.push({
        icon: grid === 'outage' ? i.mdiTransmissionTowerOff : i.mdiEngine,
        tone: 'red',
        title: grid === 'outage' ? t('Stromausfall') : t('Notstrom aktiv'),
        sub: t('{a} · {b} {c} % · {d} {e}', { a: grid === 'outage' ? t('Kein Netz') : t('Quelle: {src}', { src: label(src) }), b: t('Akku'), c: fmt(num(E('battery_soc')), 0), d: t('Haus'), e: fmtW(watts(E('home_power'))) }),
        href: '/energy/'
      });
    }
    const lastJob = on('laser') ? laser.data?.last : null;
    if (lastJob?.done && Date.now() - lastJob.end < LASER_DONE_MS) {
      out.push({
        icon: i.mdiLaserPointer, tone: 'green', href: '/devices/#laser', title: t('Laser ist fertig'),
        sub: `${lastJob.file ? `${lastJob.file} · ` : ''}${fmtAgo(lastJob.end)}`
      });
    }
    for (const a of appliances()) {
      const s = status(a);
      if (s.done) {
        out.push({
          icon: a.path, tone: 'green', href: `/devices/#${a.id}`,
          title: t('{name} ist fertig', { name: a.name }),
          sub: `${s.sub}${a.energy ? ` · ${fmt(num(a.energy), 2)} kWh` : ''} · ${fmtAgo(entity(a.state)?.last_changed)}`
        });
      }
      if (s.alert) {
        out.push({
          icon: i.mdiAlertCircle, tone: 'red', href: `/devices/#${a.id}`,
          title: a.alert_text || t('{name} braucht Aufmerksamkeit', { name: a.name }),
          sub: t('gemeldet {ago}', { ago: fmtAgo(entity(a.alert)?.last_changed) })
        });
      }
    }
    for (const p of items('pets', 'pets')) {
      for (const id of list(p.battery)) {
        const b = num(id);
        if (b != null && b < 20) {
          out.push({ icon: p.kind === 'cat' ? i.mdiCat : i.mdiPaw, tone: b < 10 ? 'red' : 'yellow', title: t('{name}: Batterie schwach', { name: p.name }), sub: `${fmt(b, 0)} % · ${attr(id, 'friendly_name') ?? ''}`, href: '/pets/' });
        }
      }
    }
    for (const n of items('notices', 'notices')) {
      if (n.entity && holds(n.entity, n.when)) {
        out.push({ icon: iconPath(n.icon, i.mdiAlertCircle), tone: n.tone ?? 'yellow', title: n.name || attr(n.entity, 'friendly_name') || n.entity, sub: n.text ?? '' });
      }
    }
    return out;
  });

  // ---- Home ---------------------------------------------------------------------------------
  const quant = $derived(num(E('price_level')) ?? 0.5);
  // Weather station first; without it the backup sensor, then the weather service
  const outdoor = $derived(num(W('temperature')) ?? num(W('temperature_backup')) ?? attr(W('forecast'), 'temperature'));
  const humidity = $derived(num(W('humidity')) ?? attr(W('forecast'), 'humidity'));
  const wind = $derived(num(W('wind_speed')) ?? attr(W('forecast'), 'wind_speed'));
  const price = $derived(num(E('price')) ?? endPrice(num(E('price_market'))));

  // ---- Quick actions ------------------------------------------------------------------------
  const modes = $derived(items('modes', 'modes').filter((m) => m.entity));
  const allOffId = $derived(ent('modes', 'all_off'));
  // „All lights off“ may fade for a while and only then switch off the modes. While the script
  // runs, the modes count as off already, otherwise one taps them twice.
  const fading = () => !!allOffId && allOffId.startsWith('script.') && isOn(allOffId);
  const modeOn = (id) => isOn(id) && !fading();
  const modeSub = (id) =>
    !isOn(id) ? t('Aus')
      : fading() ? t('Geht aus …')
      : on('automation') && lightAuto() ? t('Auto · {pct} %', { pct: fmt(num(ent('automation', 'light_brightness')), 0) })
      : t('An');
  let allOffBusy = $state(false);
  async function allOff() {
    allOffBusy = true;
    if (allOffId) await call(allOffId.split('.')[0], 'turn_on', allOffId);
    else {
      const lit = rooms().flatMap(roomLights).filter((id) => isOn(id));
      if (lit.length) await call('light', 'turn_off', lit);
    }
    allOffBusy = false;
  }

  // ---- Running now --------------------------------------------------------------------------
  const running = $derived.by(() => {
    const out = [];
    if (on('vacuum')) {
      for (const r of robots()) {
        // Like the dot on the switcher; frozen (connection lost) doesn't count
        if (active(r)) {
          const a = activity(r);
          out.push({
            icon: i.mdiRobotVacuum, tone: a === 'error' ? 'red' : 'green', title: r.name, href: '/devices/#vacuum',
            sub: `${ACTIVITY[a] ? t(ACTIVITY[a]) : label(st(r.vac))} · ${roomName(st(r.prefix + 'current_room'), r.names) || '–'} · ${fmt(num(r.prefix + 'battery_level'), 0)} %`
          });
        }
      }
    }
    const pr = ent('printer', 'printer');
    if (pr && st(pr) === 'running') {
      const pre = pr.replace(/_print_status$/, '_');
      out.push({
        icon: i.mdiPrinter3dNozzle, tone: 'purple', title: t('3D-Drucker'), href: '/devices/#printer',
        sub: `${fmt(num(`${pre}print_progress`), 0)} % · Layer ${st(`${pre}current_layer`) ?? '–'} · ${label(st(`${pre}current_stage`))}`
      });
    }
    const lz = laserStatus(laser.data);
    if (on('laser') && lz.running) {
      out.push({ icon: i.mdiLaserPointer, tone: lz.tone, title: t('Laser'), href: '/devices/#laser', sub: lz.sub || lz.word });
    }
    for (const a of appliances()) {
      const s = status(a);
      if (s.running) {
        out.push({ icon: a.path, tone: s.paused ? 'yellow' : 'blue', title: a.name, href: `/devices/#${a.id}`, sub: s.sub || t('läuft') });
      }
    }
    const pump = ent('pool', 'pump');
    if (pump && isOn(pump)) {
      out.push({
        icon: i.mdiPool, tone: 'cyan', title: t('Poolpumpe'), href: '/devices/#pool',
        sub: ent('pool', 'runtime') ? t('läuft · heute {h}', { h: fmtHours(num(ent('pool', 'runtime'))) }) : t('läuft')
      });
    }
    for (const c of items('heating', 'climates')) {
      const ac = c.entity;
      if (['cool', 'heat'].includes(st(ac))) {
        const target = attr(ac, 'temperature');
        out.push({
          icon: st(ac) === 'cool' ? i.mdiSnowflake : i.mdiFire, tone: st(ac) === 'cool' ? 'blue' : 'red', href: '/heating/',
          title: `${c.name || attr(ac, 'friendly_name')} · ${st(ac) === 'cool' ? t('kühlt') : t('heizt')}`,
          sub: `${fmt(attr(ac, 'current_temperature'), 1)} °C${target ? ` → ${fmt(target, 1)} °C` : ''} · ${label(attr(ac, 'hvac_action'))}`
        });
      }
    }
    return out;
  });

  // ---- Camera -------------------------------------------------------------------------------
  const camId = $derived(ent('camera', 'camera'));
  const camDevice = $derived(opt('camera', 'device') || '');
  const detect = $derived(
    items('camera', 'detections').length
      ? items('camera', 'detections').map((d) => ({ id: d.entity, text: d.name ?? '', icon: iconPath(d.icon, ICONS['motion-sensor']) }))
      : camDevice
        ? [['person', t('Person'), i.mdiAccount], ['vehicle', t('Fahrzeug'), i.mdiCar], ['pet', t('Tier'), i.mdiPaw], ['motion', t('Bewegung'), i.mdiMotionSensor]]
            .map(([k, text, icon]) => ({ id: `binary_sensor.${camDevice}_${k}`, text: t(text), icon }))
            .filter((d) => entity(d.id))
        : []
  );
  const dayNight = $derived(ent('camera', 'day_night') ?? (camDevice ? `sensor.${camDevice}_day_night_state` : undefined));
  const lightsText = (n) => (n === 0 ? t('Alles aus') : n === 1 ? t('1 Licht an') : t('{n} Lichter an', { n }));

  // ---- Chapter: the situation at a glance --------------------------------------------------
  let now = $state(new Date());
  // Laser: status from the backend, only while the overview is open
  const LASER_DONE_MS = 3600000;
  $effect(() => watchLaser());
  $effect(() => {
    const timer = setInterval(() => (now = new Date()), 60000);
    return () => clearInterval(timer);
  });
  const priceWord = $derived(quant < 0.34 ? t('günstig') : quant < 0.67 ? t('mittel') : t('teuer'));
  const lage = $derived.by(() => {
    if (news.some((n) => n.tone === 'red')) return { tone: 'red', word: t('Achtung') };
    if (news.length) return { tone: 'yellow', word: news.length === 1 ? t('1 Hinweis') : t('{n} Hinweise', { n: news.length }) };
    return { tone: 'green', word: t('Alles ruhig') };
  });
  const lageText = $derived.by(() => {
    if (news.length) return news.length > 1 ? t('{first} und {n} weitere', { first: news[0].title, n: news.length - 1 }) : news[0].title;
    if (running.length) {
      const names = running.map((r) => r.title);
      return names.length === 1 ? t('{name} läuft', { name: names[0] }) : t('{names} und {last} laufen', { names: names.slice(0, -1).join(', '), last: names.at(-1) });
    }
    return t('Kein Gerät aktiv');
  });
  const kpis = $derived(on('energy') && (E('pv_power') || E('home_power') || E('battery_soc') || price != null));
  const showHome = $derived(on('people') || on('pets') || has('weather', 'forecast'));
  const houseTiles = $derived(on('heating') || on('car') || on('energy'));
</script>

<Chapter title="{on('weather') || kpis ? '' : `${t('Zuhause')} · `}{fmtLongDay(now)}" small>
  {#snippet aside()}<ArrangeButton />{/snippet}
  {#if on('weather') || kpis}
    <div class="hero">
      {#if on('weather')}
        <a class="figure" href="/weather/">
          <span class="amount">{fmt(outdoor, 1)}<small> °C</small></span>
          <span class="caption">
            {#if W('forecast')}<Icon path={weatherIcon(st(W('forecast')))} /> {label(st(W('forecast')))} · {/if}{fmt(humidity, 0)} % · {t('Wind')} {fmt(wind, 0)} km/h
          </span>
        </a>
      {/if}
      {#if kpis}
        <a class="kpis" href="/energy/" aria-label={t('Strom und PV')}>
          <span><small>PV</small>{fmtW(watts(E('pv_power')))}</span>
          <span><small>{t('Haus')}</small>{fmtW(watts(E('home_power')))}</span>
          <span><small>{t('Akku')}</small>{fmt(num(E('battery_soc')), 0)} %</span>
          <span><small>{t('Strompreis')}</small>{fmt(price, 3)} {opt('energy', 'currency')}{#if E('price_level')}<em>{priceWord}</em>{/if}</span>
        </a>
      {/if}
    </div>
  {/if}
  <p class="situation"><span class="stamp {lage.tone}">{lage.word}</span> {lageText}</p>
</Chapter>

{#if session.perms?.admin && conf.loaded && !Object.keys(conf.modules).length}
  <div class="card welcome">
    <h2 class="section-title"><Icon path={i.mdiFileCogOutline} /> {t('Noch nichts eingerichtet')}</h2>
    <p class="muted">{t('Schalte unter Einstellungen → Einrichtung die Module ein, die zu deinem Haus passen, und wähle deine Entitäten aus Home Assistant. Was fehlt, bleibt einfach ausgeblendet.')}</p>
    <a class="go" href="/settings/setup/">{t('Zur Einrichtung')} →</a>
  </div>
{/if}

<Arrange page="overview" class="dash">
  {#if baby}
    <section class="group full">
      <div class="spread">
        <h2 class="section-title"><Icon path={i.mdiBabyFaceOutline} /> {t('Babyphone')}</h2>
        <a class="small" href="/babycam/">{t('Live & Verlauf')}</a>
      </div>
      <div class="card"><BabyCard wide /></div>
    </section>
  {/if}
  {#if news.length}
    <section class="group full">
      <h2 class="section-title"><Icon path={i.mdiBellRing} /> {t('Neuigkeiten')}</h2>
      <div class="tiles2">
        {#each news as n (n.title)}
          <Tile {...n} />
        {/each}
      </div>
    </section>
  {/if}

  {#if showHome}
    <Widget key="zuhause" title={t('Zuhause')} icon={i.mdiHomeHeart}>
      <section class="group">
        <h2 class="section-title"><Icon path={i.mdiHomeHeart} /> {t('Zuhause')}</h2>
        <div class="card home">
          {#if on('people') || on('pets')}
            <Chips>
              {#each ents('people', 'persons') as p (p)}
                {#if entity(p)}
                  <Chip icon={i.mdiAccount} tone={st(p) === 'home' ? 'green' : 'off'} text={`${attr(p, 'friendly_name')} · ${label(st(p))}`} />
                {/if}
              {/each}
              {#each items('pets', 'pets') as pet (pet.name)}
                {#if pet.presence}
                  <Chip icon={pet.kind === 'dog' ? i.mdiDog : i.mdiCat} tone={isOn(pet.presence) ? 'green' : 'yellow'} text={`${pet.name} · ${isOn(pet.presence) ? t('drinnen') : t('draußen')}`} href="/pets/" />
                {:else if pet.tracker}
                  <Chip icon={pet.kind === 'cat' ? i.mdiCat : i.mdiDog} tone={st(pet.tracker) === 'home' ? 'green' : 'yellow'} text={`${pet.name} · ${label(st(pet.tracker))}`} href="/pets/" />
                {/if}
              {/each}
            </Chips>
          {/if}
          {#if W('forecast')}<Forecast entity={W('forecast')} days={5} />{/if}
        </div>
      </section>
    </Widget>
  {/if}

  {#if rooms().length}
    <Widget key="raeume" title={t('Räume')} icon={i.mdiFloorPlan}>
      <section class="group">
        <h2 class="section-title"><Icon path={i.mdiFloorPlan} /> {t('Räume')}</h2>
        <div class="grid2">
          {#each rooms() as r (r.id)}
            {@const n = countOn(roomLights(r))}
            <Tile icon={r.path} tone={n ? 'amber' : 'off'} title={r.name} sub={lightsText(n)} href={roomHref(r.id)} />
          {/each}
        </div>
      </section>
    </Widget>
  {/if}

  {#if on('modes') || on('automation')}
    <Widget key="schnell" title={t('Schnellaktionen')} icon={i.mdiGestureTapButton}>
      <section class="group">
        <h2 class="section-title"><Icon path={i.mdiGestureTapButton} /> {t('Schnellaktionen')}</h2>
        {#if on('automation')}<Automatik />{/if}
        {#if on('modes')}
          <div class="grid2 quick">
            {#each modes as m (m.entity)}
              <Tile icon={iconPath(m.icon, i.mdiPalette)} tone={modeOn(m.entity) ? 'accent' : 'off'} title={m.name || attr(m.entity, 'friendly_name')}
                sub={m.entity.startsWith('scene.') || m.entity.startsWith('script.') ? '' : modeSub(m.entity)}
                pressed={m.entity.startsWith('scene.') ? undefined : modeOn(m.entity)}
                busy={fading() && isOn(m.entity)} onclick={() => toggle(m.entity)} />
            {/each}
            <div class="span2">
              <Tile icon={i.mdiLightbulbOff} tone="amber" title={t('Alle Lichter aus')} sub={fading() ? t('Blendet aus …') : ''}
                onclick={allOff} busy={allOffBusy || fading()} />
            </div>
          </div>
        {/if}
      </section>
    </Widget>
  {/if}

  {#if houseTiles}
    <Widget key="haus" title={t('Haus')} icon={i.mdiTuneVariant}>
      <section class="group">
        <h2 class="section-title"><Icon path={i.mdiTuneVariant} /> {t('Haus')}</h2>
        <div class="stack-sm">
          {#if on('heating')}
            {@const parts = [
              H('outdoor_temperature') && `${t('Außen')} ${fmt(num(H('outdoor_temperature')), 1)} °C`,
              H('hot_water') && `${t('WW')} ${fmt(num(H('hot_water')), 0)} °C`,
              H('solar_thermal') && `${t('Solar')} ${isOn(H('solar_thermal')) ? t('an') : t('aus')}`
            ].filter(Boolean)}
            <Tile icon={i.mdiHeatPump} tone={isOn(H('compressor')) ? 'red' : 'blue'} title={t('Heizung')} href="/heating/" sub={parts.join(' · ')} />
          {/if}
          {#if on('car')}
            <Tile icon={i.mdiCarElectric} href="/car/" title={t('Auto')}
              tone={isOn(CAR('charging')) ? 'green' : isOn(CAR('connected')) ? 'blue' : 'off'}
              sub={`${fmt(num(CAR('soc')), 0)} %${CAR('range') ? ` · ${fmt(num(CAR('range')), 0)} km` : ''}${isOn(CAR('charging')) ? ` · ${t('lädt')}` : isOn(CAR('connected')) ? ` · ${t('verbunden')}` : ''}`} />
          {/if}
          {#if on('energy')}
            <Tile icon={i.mdiTransmissionTower} href="/energy/" title={t('Strom & PV')} tone={(watts(E('pv_power')) ?? 0) > 100 ? 'amber' : 'blue'}
              sub={`PV ${fmtW(watts(E('pv_power')))} · ${t('Haus')} ${fmtW(watts(E('home_power')))}${E('battery_soc') ? ` · ${t('Akku')} ${fmt(num(E('battery_soc')), 0)} %` : ''}`} />
          {/if}
        </div>
      </section>
    </Widget>
  {/if}

  <Widget key="laeuft" title={t('Läuft gerade')} icon={i.mdiPlayCircle}>
    <section class="group">
      <h2 class="section-title"><Icon path={i.mdiPlayCircle} /> {t('Läuft gerade')}</h2>
      <div class="stack-sm">
        {#each running as r (r.title)}
          <Tile {...r} />
        {:else}
          <Tile icon={i.mdiSleep} title={t('Alles ruhig')} sub={t('Kein Gerät aktiv')} />
        {/each}
      </div>
    </section>
  </Widget>

  {#if camId && session.perms?.camera}
    <Widget key="eingang" title={t('Kamera')} icon={i.mdiCctv}>
      <section class="group">
        <div class="spread">
          <h2 class="section-title"><Icon path={i.mdiCctv} /> {attr(camId, 'friendly_name') ?? t('Kamera')}</h2>
          {#if dayNight}<span class="muted small">{label(st(dayNight))}</span>{/if}
        </div>
        <div class="card">
          <Camera entity={camId} href="/camera/" allowLive={false} interval={4000} alt={t('Kamera')} />
          {#if detect.length}
            <Chips>
              {#each detect as d (d.id)}
                <Chip icon={d.icon} tone={isOn(d.id) ? 'red' : 'off'} text={d.text} />
              {/each}
            </Chips>
            <p class="muted small last">
              {#if isOn(detect[0].id)}
                <strong class="alert">{t('{what} im Bild', { what: detect[0].text })}</strong>
              {:else}
                {t('Zuletzt {what} {ago}', { what: detect[0].text, ago: fmtAgo(entity(detect[0].id)?.last_changed) })}
              {/if}
            </p>
          {/if}
        </div>
      </section>
    </Widget>
  {/if}
  <Slot name="overview" />
</Arrange>

<style>
  :global(.dash) {
    display: grid;
    gap: 1.25rem 1rem;
    grid-template-columns: repeat(auto-fill, minmax(min(100%, 360px), 1fr));
    align-items: start;
  }
  .full { grid-column: 1 / -1; }
  .grid2 { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 0.6rem; }
  .span2 { grid-column: 1 / -1; }
  .quick { margin-top: 0.6rem; }
  .stack-sm { display: grid; gap: 0.6rem; }
  .home { display: grid; gap: 0.25rem; }

  /* Kapitelfeld: Außentemperatur groß, Strom daneben als Haarlinien-Tafel */
  .hero { display: flex; flex-wrap: wrap; align-items: flex-end; justify-content: space-between; gap: 1rem 2rem; margin-top: 0.6rem; }
  .hero a { color: inherit; text-decoration: none; }
  .figure { display: grid; min-width: 0; border-radius: 2px; }
  .amount {
    font-size: clamp(2.6rem, 13vw, 4rem);
    font-weight: 760;
    font-stretch: 68%;
    letter-spacing: -0.02em;
    line-height: 0.95;
    font-variant-numeric: tabular-nums;
  }
  .amount small { font-size: 0.45em; font-weight: 640; font-stretch: 80%; letter-spacing: 0; margin-left: 0.1em; vertical-align: 0.95em; }
  .caption { display: flex; align-items: center; gap: 0.35rem; margin-top: 0.45rem; color: var(--on-chapter-soft); font-size: 0.85rem; }
  .caption :global(svg) { width: 1.15rem; height: 1.15rem; flex: none; color: var(--on-chapter); }
  .kpis {
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr));
    gap: 1px;
    background: color-mix(in srgb, var(--on-chapter) 26%, transparent);
    border: 1px solid color-mix(in srgb, var(--on-chapter) 26%, transparent);
    border-radius: 3px;
    overflow: hidden;
    flex: 1 1 22rem;
    max-width: 34rem;
    transition: border-color 0.2s;
  }
  .kpis span {
    display: grid;
    gap: 0.1rem;
    padding: 0.5rem 0.65rem 0.55rem;
    background: var(--chapter);
    font-size: 1.2rem;
    font-weight: 720;
    font-stretch: 78%;
    line-height: 1.1;
    white-space: nowrap;
    min-width: 0;
  }
  .kpis small { font-size: 0.66rem; font-weight: 640; font-stretch: 85%; letter-spacing: 0.06em; text-transform: uppercase; color: var(--on-chapter-soft); overflow: hidden; text-overflow: ellipsis; }
  .kpis em { font-style: normal; font-size: 0.7rem; font-weight: 560; font-stretch: 90%; color: var(--on-chapter-soft); }
  @media (hover: hover) { .kpis:hover { border-color: var(--on-chapter); } }
  .hero a:focus-visible { outline: 2px solid var(--on-chapter); outline-offset: 3px; }

  .situation { display: flex; flex-wrap: wrap; align-items: center; gap: 0.5rem; margin: 0.95rem 0 0; font-size: 0.92rem; }
  .stamp {
    display: inline-flex;
    align-items: center;
    gap: 0.4em;
    padding: 0.14rem 0.5rem;
    border-radius: 2px;
    background: var(--on-chapter);
    color: var(--chapter);
    font-size: 0.7rem;
    font-weight: 760;
    font-stretch: 80%;
    letter-spacing: 0.1em;
    text-transform: uppercase;
  }
  .stamp::before { content: ''; width: 0.5em; height: 0.5em; border-radius: 50%; background: var(--gain); }
  .stamp.yellow::before { background: var(--warn); border-radius: 1px; transform: rotate(45deg); }
  /* Rot auf Ziegel ginge unter: weißer Stempel, rote Schrift und Marke */
  .stamp.red { color: #b3171b; }
  .stamp.red::before { background: #b3171b; border-radius: 1px; }

  @media (max-width: 559px) {
    .kpis { flex-basis: 100%; max-width: none; }
    .kpis span { padding: 0.45rem 0.5rem 0.5rem; font-size: 1.08rem; }
  }
  .last { margin: 0.2rem 0 0; }
  .alert { color: var(--red); }
  .welcome { margin-bottom: 1rem; display: grid; gap: 0.5rem; }
  .welcome .go { font-weight: 600; }
</style>
