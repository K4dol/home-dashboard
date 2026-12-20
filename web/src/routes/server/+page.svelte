<script>
  import { t } from '$lib/i18n.svelte.js';
  import { fmt, fmtAgo, fmtDateTime, fmtHours } from '$lib/format.js';
  import * as i from '$lib/icons.js';
  import { fmtBytes, fmtUptime, loadTone, pct, serverLinks, serverOverview, shortUrl, sourceProblem } from '$lib/lan.js';
  import Arrange from '$lib/ui/Arrange.svelte';
  import Chart from '$lib/ui/Chart.svelte';
  import Section from '$lib/ui/Section.svelte';

  let data = $state(null);
  let error = $state('');
  let links = $state([]);

  async function refresh() {
    try {
      data = await serverOverview();
      error = '';
    } catch (e) {
      error = e.message;
    }
  }

  // Linkliste ändert sich nur mit der Konfiguration: einmal laden, Fehler lassen sie nur weg
  $effect(() => {
    serverLinks().then((l) => (links = l), () => {});
  });

  $effect(() => {
    refresh();
    const timer = setInterval(refresh, 60000);
    return () => clearInterval(timer);
  });

  const pve = $derived(data?.proxmox);
  const pveProblem = $derived(sourceProblem(pve));
  const docker = $derived(Array.isArray(data?.docker) ? data.docker : []);
  const dockerProblem = $derived(Array.isArray(data?.docker) ? null : sourceProblem(data?.docker));

  const guests = $derived(pve?.guests ?? []);
  const stale = $derived(guests.filter((g) => g.backup_stale));
  const lastRun = $derived(pve?.backups?.runs?.find((r) => !r.running));

  const TYPES = { qemu: 'VM', lxc: 'LXC' };
  const shortImage = (img) => (img?.startsWith('sha256:') ? img.slice(7, 19) : img);
  // Wie im Tradebot: je Bauteil der maßgebliche Fühler, bei mehreren das wärmste
  const celsius = (v) => (v == null ? '–' : `${fmt(v, 0)} °C`);
  const hostTemps = (sn) =>
    [
      { key: 'cpu', label: 'CPU', value: sn.cpu_c, limit: sn.cpu_c_max, note: t('Grenze {a}', { a: celsius(sn.cpu_c_max) }) },
      { key: 'nvme', label: t('NVMe (wärmste)'), value: sn.nvme_c, note: t('Gesamtwert des Laufwerks') },
      { key: 'ram', label: 'RAM', value: sn.ram_c, note: t('Sensor auf den Speicherriegeln') },
      { key: 'gpu', label: t('Grafik (onboard)'), value: sn.gpu_c, note: t('Grafikeinheit des Servers') }
    ].filter((t) => t.value != null);
  const duration = (r) => (r.end && r.start ? fmtHours((r.end - r.start) / 3600000) : '–');
</script>

{#snippet meter(label, used, total, text)}
  {@const p = pct(used, total)}
  <div class="meter">
    <div class="spread small"><span class="label">{label}</span><span class="num">{text ?? `${fmt(p, 0)} %`}</span></div>
    <div class="track tone-{loadTone(p)}" role="meter" aria-label={label} aria-valuenow={p ?? 0} aria-valuemin="0" aria-valuemax="100">
      <span style="width: {Math.min(100, p ?? 0)}%"></span>
    </div>
  </div>
{/snippet}

{#snippet problem(text)}
  <p class="problem small">{text}</p>
{/snippet}

{#if error}
  <p class="problem">{t('Serverdaten nicht geladen: {error}', { error })}</p>
{/if}

{#if data || links.length}
  <Arrange page="server">
    {#if links.length}
      <Section icon={i.mdiWeb} title={t('Dienste')}>
        <ul class="list links">
          {#each links as l (l.name)}
            <li>
              <span class="name">
                <a href={l.url ?? l.ip} target="_blank" rel="noopener noreferrer">{l.name}</a>
                <span class="meta muted small">{l.note ? `${l.note} · ` : ''}{l.url ? shortUrl(l.url) : t('nur im Heimnetz')}</span>
              </span>
              {#if l.ip}
                <a class="ip num" href={l.ip} target="_blank" rel="noopener noreferrer" title={t('Im Heimnetz öffnen')}>{shortUrl(l.ip)}</a>
              {/if}
            </li>
          {/each}
        </ul>
      </Section>
    {/if}

    {#if !data}
      <!-- Serverdaten fehlen noch: nur die Linkliste -->
    {:else if pveProblem}
      <Section icon={i.mdiServer} title={t('Proxmox')}>{@render problem(pveProblem)}</Section>
    {:else}
      {#each pve.nodes as n (n.name)}
        <Section icon={i.mdiServer} title={t('Proxmox · {name}', { name: n.name })}>
          {#snippet actions()}
            <span class="pill {n.online ? 'green' : 'red'}">{n.online ? t('Online') : 'Offline'}</span>
          {/snippet}
          {@render meter('CPU', n.cpu, 100, t('{a} % von {b} Kernen', { a: fmt(n.cpu, 0), b: n.cpus ?? '–' }))}
          {@render meter(t('Arbeitsspeicher'), n.mem, n.mem_total, `${fmtBytes(n.mem)} / ${fmtBytes(n.mem_total)}`)}
          {#if n.root_total}
            {@render meter(t('System-Disk'), n.root, n.root_total, `${fmtBytes(n.root)} / ${fmtBytes(n.root_total)}`)}
          {/if}
          <div class="values">
            <div><div class="label">{t('Läuft seit')}</div><div class="v">{fmtUptime(n.uptime)}</div></div>
            <div><div class="label">{t('Last 1/5/15 min')}</div><div class="v">{n.load.length ? n.load.map((x) => fmt(x, 2)).join(' · ') : '–'}</div></div>
            <div><div class="label">{t('Updates')}</div><div class="v">{n.updates == null ? '–' : n.updates ? t('{updates} offen', { updates: n.updates }) : 'aktuell'}</div></div>
            <div><div class="label">{t('Version')}</div><div class="v">{n.version?.replace('pve-manager/', '').split('/')[0] ?? '–'}</div></div>
          </div>
          {#if n.sensors?.sensors.length}
            {@const sn = n.sensors}
            <h3 class="label sub">{t('Temperaturen')}</h3>
            <div class="values">
              {#each hostTemps(sn) as t (t.key)}
                <div>
                  <div class="label">{t.label}</div>
                  <div class="v">{celsius(t.value)}{#if t.limit != null && t.value > t.limit}{' '}<span class="pill red">{t('heiß')}</span>{/if}</div>
                  <div class="muted small">{t.note}</div>
                </div>
              {/each}
              {#if sn.freq}
                <div>
                  <div class="label">{t('Takt')}</div>
                  <div class="v">{t('{a} GHz', { a: fmt(sn.freq / 1000, 1) })}</div>
                  <div class="muted small">{t('Mittel aller Kerne, höchster {a} GHz', { a: fmt(sn.freq_max / 1000, 1) })}</div>
                </div>
              {/if}
            </div>
            <details class="all">
              <summary class="small">{t('Alle {length} Sensoren', { length: sn.sensors.length })}</summary>
              <div class="table-wrap">
                <table>
                  <tbody>
                    {#each sn.sensors as s, k (k)}
                      <tr><td>{s.chip}</td><td>{s.label || '–'}</td><td class="num">{celsius(s.temp_c)}</td></tr>
                    {/each}
                  </tbody>
                </table>
              </div>
            </details>
          {/if}
          {#if n.history.length}
            <h3 class="label sub">{t('Letzte 24 Stunden')}</h3>
            <Chart kind="line" unit="%" digits={0} height={130} yMin={0}
              label={t('CPU und Arbeitsspeicher des Knotens in Prozent, dazu die CPU-Temperatur in Grad Celsius auf eigener Skala rechts, letzte 24 Stunden')}
              series={[
                { name: 'CPU', color: 'var(--s1)', points: n.history.map((p) => ({ t: p.t, v: p.cpu })) },
                { name: t('Arbeitsspeicher'), color: 'var(--s2)', points: n.history.filter((p) => p.mem != null).map((p) => ({ t: p.t, v: p.mem })) },
                // Verlauf der Temperatur liegt nur im Speicher des Backends: beginnt mit dem letzten Neustart
                ...(n.sensors?.history?.some((p) => p.cpu != null)
                  ? [{ name: t('CPU-Temperatur'), color: 'var(--s3)', axis: 'right', unit: '°C', digits: 0,
                       points: n.sensors.history.filter((p) => p.cpu != null).map((p) => ({ t: p.t, v: p.cpu })) }]
                  : [])
              ]} />
          {/if}
          {#if n.sensors?.history?.length > 1}
            {@const temps = hostTemps(n.sensors)}
            <h3 class="label sub">{t('Temperaturen, letzte 24 Stunden')}</h3>
            <Chart kind="line" unit="°C" digits={0} height={130}
              label={t('Temperaturen des Proxmox-Hosts in Grad Celsius, letzte 24 Stunden')}
              series={temps.map((t, k) => ({
                name: t.label,
                color: `var(--s${k + 1})`,
                points: n.sensors.history.filter((p) => p[t.key] != null).map((p) => ({ t: p.t, v: p[t.key] }))
              }))} />
          {/if}
          {#if n.disks.length}
            <h3 class="label sub">{t('Datenträger')}</h3>
            <ul class="list">
              {#each n.disks as d (d.dev)}
                {@const wear = d.wearout != null && d.type !== 'hdd' ? t('{a} % Lebensdauer', { a: fmt(d.wearout, 0) }) : null}
                <li>
                  <span class="name">{d.model ?? d.dev}<span class="meta muted small">{d.dev} · {fmtBytes(d.size)}{#if wear}<span class="sm-only"> · {wear}</span>{/if}</span></span>
                  {#if wear}<span class="muted small num lg-only">{wear}</span>{/if}
                  <span class="pill {d.health === 'PASSED' || d.health === 'OK' ? 'green' : d.health ? 'red' : 'neutral'}">{d.health ?? '?'}</span>
                </li>
              {/each}
            </ul>
          {/if}
          {#if n.cpu_model}<p class="small muted foot">{n.cpu_model}</p>{/if}
        </Section>
      {/each}

      <Section icon={i.mdiBackupRestore} title={t('Sicherungen')}>
        <div class="values">
          <div><div class="label">{t('Letzter Lauf')}</div><div class="v">{lastRun ? fmtAgo(lastRun.start) : '–'}</div></div>
          <div><div class="label">{t('Ergebnis')}</div><div class="v">{lastRun ? (lastRun.ok ? 'OK' : t('Fehler')) : '–'}</div></div>
          <div><div class="label">{t('Ohne aktuelle Sicherung')}</div><div class="v">{t('{length} von {a}', { length: stale.length, a: guests.length })}</div></div>
        </div>
        {#if stale.length}
          <p class="small warn">{t('Älter als 8 Tage oder nie gesichert: {a}', { a: stale.map((g) => g.name).join(', ') })}</p>
        {/if}
        {#if pve.backups.jobs.length}
          <h3 class="label sub">{t('Aufträge')}</h3>
          <ul class="list">
            {#each pve.backups.jobs as j (j.id)}
              <li>
                <span class="name">{j.schedule ?? '–'}<span class="meta muted small">{t('{a} · Gäste {b}', { a: j.storage ?? '–', b: j.guests?.replaceAll(',', ', ') ?? '–' })}{#if j.next}<span class="sm-only"> {t('· nächster {a}', { a: fmtDateTime(j.next) })}</span>{/if}</span></span>
                {#if j.next}<span class="muted small lg-only">{t('nächster {a}', { a: fmtDateTime(j.next) })}</span>{/if}
                <span class="pill {j.enabled ? 'green' : 'neutral'}">{j.enabled ? t('Aktiv') : t('Aus')}</span>
              </li>
            {/each}
          </ul>
        {/if}
        {#if pve.backups.runs.length}
          <h3 class="label sub">{t('Letzte Läufe')}</h3>
          <ul class="list">
            {#each pve.backups.runs.slice(0, 8) as r (r.start + (r.vmid ?? ''))}
              <li>
                <span class="name">{fmtDateTime(r.start)}<span class="meta muted small">{r.vmid ? t('Gast {vmid}', { vmid: r.vmid }) : r.node}</span></span>
                <span class="muted small num">{r.running ? t('läuft') : duration(r)}</span>
                <span class="pill {r.running ? 'neutral' : r.ok ? 'green' : 'red'}" title={r.status}>{r.running ? t('Läuft') : r.ok ? 'OK' : t('Fehler')}</span>
              </li>
            {/each}
          </ul>
        {/if}
      </Section>

      <Section icon={i.mdiHarddisk} title={t('Speicher')}>
        {#each pve.storage as s (s.name + (s.node ?? ''))}
          {@render meter(`${s.name}${s.type ? ` · ${s.type}` : ''}`, s.used, s.total, `${fmtBytes(s.used)} / ${fmtBytes(s.total)}`)}
        {:else}
          <p class="empty">{t('Kein Speicher gemeldet.')}</p>
        {/each}
      </Section>
    {/if}

  </Arrange>
{/if}

{#if data}
  <div class="stack below">
    {#if !pveProblem}
      <Section icon={i.mdiServer} title={t('Gäste')}>
        {#snippet actions()}
          <span class="muted small">{t('{a} von {length} laufen', { a: guests.filter((g) => g.running).length, length: guests.length })}</span>
        {/snippet}
        <div class="table-wrap cards-sm" style="--cols: 3">
          <table>
            <thead>
              <tr><th class="num">ID</th><th>{t('Name')}</th><th>{t('Status')}</th><th class="num">{t('Läuft seit')}</th><th class="num">CPU</th><th class="num">RAM</th><th class="num">{t('Disk')}</th><th>{t('Sicherung')}</th></tr>
            </thead>
            <tbody>
              {#each guests as g (g.vmid)}
                <tr class:off={!g.running}>
                  <td class="num muted vmid">{g.vmid}</td>
                  <td class="name head span2"><span class="id-sm muted">{g.vmid}</span>{g.name} <span class="muted small">{TYPES[g.type] ?? g.type}</span></td>
                  <td class="end"><span class="pill {g.running ? 'green' : 'neutral'}">{g.running ? t('Läuft') : t('Aus')}</span></td>
                  <td class="num" class:idle={!g.running} data-label={t('Läuft seit')}>{g.running ? fmtUptime(g.uptime) : '–'}</td>
                  <td class="num" class:idle={!g.running} data-label="CPU">{g.running ? `${fmt(g.cpu, 1)} %` : '–'}</td>
                  <td class="num" data-label="RAM">{g.running ? `${fmtBytes(g.mem)} / ${fmtBytes(g.mem_total)}` : fmtBytes(g.mem_total)}</td>
                  <td class="num" data-label={t('Disk')}>{g.disk ? t('{a} % von {b}', { a: fmt(pct(g.disk, g.disk_total), 0), b: fmtBytes(g.disk_total) }) : fmtBytes(g.disk_total)}</td>
                  <td data-label={t('Sicherung')}>
                    {#if g.backup}
                      <span class="pill {g.backup_stale ? 'yellow' : 'green'}" title={fmtDateTime(g.backup)}>{fmtAgo(g.backup)}</span>
                    {:else}
                      <span class="pill red">{t('keine')}</span>
                    {/if}
                  </td>
                </tr>
              {/each}
            </tbody>
          </table>
        </div>
      </Section>
    {/if}

    {#if dockerProblem}
      <Section icon={i.mdiDocker} title={t('Docker')}>{@render problem(dockerProblem)}</Section>
    {/if}
    {#each docker as h (h.name)}
      <Section icon={i.mdiDocker} title={t('Docker · {name}', { name: h.name })}>
        {#if h.error}
          {@render problem(h.error)}
        {:else}
          <div class="values">
            <div><div class="label">{t('Container')}</div><div class="v">{t('{running} von {total} laufen', { running: h.running, total: h.total })}</div></div>
            <div><div class="label">{t('Engine')}</div><div class="v">{h.version ?? '–'}</div></div>
            <div><div class="label">{t('Kerne · RAM')}</div><div class="v">{h.cpus ?? '–'} · {fmtBytes(h.mem_total)}</div></div>
            <div><div class="label">{t('System')}</div><div class="v">{h.os ?? '–'}</div></div>
          </div>
          <div class="table-wrap cards-sm" style="--cols: 3">
            <table>
              <thead>
                <tr><th>{t('Container')}</th><th>{t('Status')}</th><th class="num">{t('Läuft seit')}</th><th class="num">CPU</th><th class="num">RAM</th><th>{t('Image')}</th></tr>
              </thead>
              <tbody>
                {#each h.containers as c (c.name)}
                  {@const up = c.state === 'running'}
                  <tr class:off={!up}>
                    <td class="name head span2">{c.name}{#if c.project && !c.name.startsWith(c.project)}{' '}<span class="muted small">{c.project}</span>{/if}</td>
                    <td class="end">
                      {#if up}
                        <span class="pill {c.health === 'unhealthy' ? 'red' : c.health === 'starting' ? 'yellow' : 'green'}">{c.health === 'unhealthy' ? t('Gestört') : c.health === 'starting' ? t('Startet') : t('Läuft')}</span>
                      {:else}
                        <span class="pill {c.exit_code ? 'red' : 'neutral'}" title={c.finished ? t('beendet {a}', { a: fmtDateTime(c.finished) }) : undefined}>{c.state === 'exited' ? (c.exit_code ? `Exit ${c.exit_code}` : t('Gestoppt')) : c.state}</span>
                      {/if}
                      {#if c.restarts}{' '}<span class="muted small restarts">{t('{restarts}× neu', { restarts: c.restarts })}</span>{/if}
                    </td>
                    <td class="num" class:idle={!up} data-label={t('Läuft seit')}>{up && c.started ? fmtUptime((Date.now() - c.started) / 1000) : '–'}</td>
                    <td class="num" class:idle={!up} data-label="CPU">{up ? `${fmt(c.cpu, 1)} %` : '–'}</td>
                    <td class="num" class:idle={!up} data-label="RAM">{up ? fmtBytes(c.mem) : '–'}</td>
                    <td class="muted small image full">{shortImage(c.image)}</td>
                  </tr>
                {/each}
              </tbody>
            </table>
          </div>
        {/if}
      </Section>
    {/each}
  </div>
{:else if !error}
  <p class="empty">{t('Serverdaten werden geladen …')}</p>
{/if}

<style>
  .meter { padding: 0.3rem 0; }
  .meter .num { font-weight: 600; }
  .track { height: 8px; margin-top: 0.3rem; background: var(--sunk); border-radius: 1px; overflow: hidden; }
  .track span { display: block; height: 100%; background: var(--tone); border-radius: 1px; }
  .track.tone-off span { background: var(--chapter); }

  h3.sub { margin: 0.9rem 0 0.3rem; font-weight: 600; }
  .all { margin-top: 0.3rem; }
  .all summary { cursor: pointer; color: var(--muted); }
  .foot { margin: 0.6rem 0 0; }
  .warn { color: var(--warn); margin: 0.3rem 0 0; }

  .list { list-style: none; margin: 0; padding: 0; }
  .list li { display: flex; align-items: center; gap: 0.6rem; padding: 0.4rem 0; border-top: 1px solid var(--rule); }
  .list li:first-child { border-top: 0; }
  .list .name { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .meta::before { content: ' · '; }

  .links .name a { font-weight: 600; color: var(--text); text-decoration: none; }
  @media (hover: hover) { .links .name a:hover { text-decoration: underline; } }
  a.ip {
    flex: none;
    padding: 0.25rem 0.6rem;
    border: 1px solid var(--rule-strong);
    border-radius: var(--radius);
    color: var(--text);
    font-size: 0.8rem;
    font-weight: 600;
    text-decoration: none;
    transition: border-color 0.15s;
  }
  @media (hover: hover) { a.ip:hover { border-color: var(--text); } }
  a:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }

  .below { margin-top: 0.85rem; }
  tr.off td { color: var(--muted); }
  td.name { font-weight: 600; white-space: nowrap; }
  td.image { max-width: 16rem; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .id-sm, .sm-only { display: none; }
  .restarts { white-space: nowrap; }
  .values + .table-wrap { margin-top: 0.6rem; }

  /* Handy: Listen zweizeilig statt abgeschnitten, Tabellen als Blöcke (app.css .cards-sm) */
  @media (max-width: 719px) {
    .list li { align-items: flex-start; }
    .list li > :not(.name) { margin-top: 0.1rem; }
    .list .name { white-space: normal; overflow-wrap: anywhere; }
    .meta { display: block; }
    .meta::before { content: none; }
    .sm-only { display: inline; white-space: nowrap; }
    .lg-only { display: none; }

    td.vmid, td.idle { display: none; }
    .id-sm { display: inline; font-weight: 500; margin-right: 0.4rem; font-variant-numeric: tabular-nums; }
    td.name { white-space: normal; }
    td.image { max-width: none; font-size: 0.8rem; }
  }
</style>
