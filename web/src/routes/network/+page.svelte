<script>
  import { t } from '$lib/i18n.svelte.js';
  import { fmt, fmtAgo, fmtDateTime } from '$lib/format.js';
  import * as i from '$lib/icons.js';
  import { fmtBits, fmtBytes, fmtUptime, networkOverview, pct, sourceProblem } from '$lib/lan.js';
  import Arrange from '$lib/ui/Arrange.svelte';
  import Chart from '$lib/ui/Chart.svelte';
  import Icon from '$lib/ui/Icon.svelte';
  import Section from '$lib/ui/Section.svelte';
  import ShellyStatus from '$lib/ui/ShellyStatus.svelte';
  import Speedtest from '$lib/ui/Speedtest.svelte';

  let data = $state(null);
  let error = $state('');

  async function refresh() {
    try {
      data = await networkOverview();
      error = '';
    } catch (e) {
      error = e.message;
    }
  }

  $effect(() => {
    refresh();
    const timer = setInterval(refresh, 60000);
    return () => clearInterval(timer);
  });

  const opn = $derived(data?.opnsense);
  const uni = $derived(data?.unifi);
  const ph = $derived(data?.pihole);
  const opnProblem = $derived(sourceProblem(opn));
  const uniProblem = $derived(sourceProblem(uni));
  const phProblem = $derived(sourceProblem(ph));

  // ---- Pi-hole ------------------------------------------------------------------------------

  const history = $derived(ph?.history ?? []);
  const hist24 = $derived(history.reduce((s, h) => s + (h.total ?? 0), 0));

  // ---- Geräte -------------------------------------------------------------------------------

  const devices = $derived(data?.devices ?? []);
  // Weitere Netze wie in OPNsense benannt; das Hauptnetz hat schon seinen eigenen Knopf
  const nets = $derived(
    [...new Set(devices.map((d) => d.net).filter(Boolean))]
      .filter((n) => !devices.every((d) => d.net !== n || d.lan))
      .sort()
  );
  let filter = $state('lan');
  let query = $state('');
  const clientsOf = (name) => devices.filter((d) => d.via === name).length;

  const shown = $derived.by(() => {
    const q = query.trim().toLowerCase();
    return devices.filter((d) => {
      if (filter === 'lan' && !d.lan) return false;
      if (filter !== 'lan' && filter !== 'all' && d.net !== filter) return false;
      if (!q) return true;
      return [d.name, d.ip, d.mac, d.vendor, d.via].some((x) => x?.toLowerCase().includes(q));
    });
  });

  const CONN = { wired: t('Kabel'), wireless: 'WLAN', vpn: 'VPN' };
  const wan = $derived((opn?.interfaces ?? []).filter((x) => /wan/i.test(x.id) || /wan/i.test(x.name)));
</script>

{#snippet problem(text)}
  <p class="problem small">{text}</p>
{/snippet}

{#if error}
  <p class="problem">{t('Netzwerkdaten nicht geladen: {error}', { error })}</p>
{/if}

{#if data}
  <Arrange page="network">
    <Section icon={i.mdiRouterNetwork} title={t('Internet & Firewall')}>
      {#if opnProblem}
        {@render problem(opnProblem)}
      {:else}
        {#each opn.gateways as g (g.name)}
          <div class="gw">
            <span class="ico tone-{g.ok ? 'green' : 'red'}"><Icon path={i.mdiWeb} /></span>
            <div class="grow">
              <div class="name">{g.name}</div>
              <div class="muted small">{g.address ?? ''}</div>
            </div>
            <div class="num small">
              <div>{fmt(g.rtt, 1)} ms</div>
              <div class="muted">{t('{a} % Verlust', { a: fmt(g.loss, 1) })}</div>
            </div>
            <span class="pill {g.ok ? 'green' : 'red'}">{g.status ?? '?'}</span>
          </div>
        {/each}
        {#each wan as w (w.id)}
          <div class="values">
            <div><div class="label">{w.name} ↓</div><div class="v">{fmtBits(w.rx)}</div></div>
            <div><div class="label">{w.name} ↑</div><div class="v">{fmtBits(w.tx)}</div></div>
          </div>
        {/each}
        <div class="values">
          <div><div class="label">{t('Läuft seit')}</div><div class="v">{fmtUptime(opn.uptime)}</div></div>
          <div><div class="label">{t('Last 1/5/15 min')}</div><div class="v">{opn.load.length ? opn.load.map((x) => fmt(x, 2)).join(' · ') : '–'}</div></div>
          <div><div class="label">{t('Arbeitsspeicher')}</div><div class="v">{t('{a} % von {b}', { a: fmt(pct(opn.mem, opn.mem_total), 0), b: fmtBytes(opn.mem_total) })}</div></div>
          <div><div class="label">{t('Updates')}</div><div class="v">{opn.updates == null ? '–' : opn.updates ? t('{updates} offen', { updates: opn.updates }) : 'aktuell'}</div></div>
        </div>
        {#if opn.interfaces.length}
          <h3 class="label sub">{t('Schnittstellen')}</h3>
          <ul class="list">
            {#each opn.interfaces as x (x.id)}
              <li>
                <span class="dot" class:up={x.up} aria-label={x.up ? 'verbunden' : 'getrennt'}></span>
                <span class="name">{x.name}<span class="meta muted small">{x.ip ?? x.device}</span></span>
                {#if x.rx != null}
                  <span class="muted small num rates"><span>↓ {fmtBits(x.rx)}</span><span>↑ {fmtBits(x.tx)}</span></span>
                {/if}
              </li>
            {/each}
          </ul>
        {/if}
        <p class="small muted foot">{opn.version ? `OPNsense ${opn.version}` : (opn.versions[0] ?? '')}{opn.name ? ` · ${opn.name}` : ''}</p>
      {/if}
    </Section>

    <Speedtest />

    <Section icon={i.mdiDns} title={t('DNS · Pi-hole')}>
      {#snippet actions()}
        {#if ph && !phProblem}
          <span class="pill {ph.blocking === 'enabled' ? 'green' : 'red'}">{ph.blocking === 'enabled' ? t('Filter an') : ph.blocking === 'disabled' ? t('Filter aus') : (ph.blocking ?? '?')}</span>
        {/if}
      {/snippet}
      {#if phProblem}
        {@render problem(phProblem)}
      {:else}
        <div class="lead">
          <div>
            <div class="label">{t('Geblockt (24 h)')}</div>
            <div class="value">{fmt(ph.blocked_pct, 1)} %</div>
          </div>
          <p class="small muted">{t('{a} von {b} Anfragen', { a: fmt(ph.blocked, 0), b: fmt(ph.queries, 0) })}</p>
        </div>
        {#if history.length && hist24}
          <Chart kind="area" stacked unit="Anfragen" digits={0} height={130}
            label={t('DNS-Anfragen je zehn Minuten, erlaubt und geblockt')}
            series={[
              { name: t('Erlaubt'), color: 'var(--s1)', points: history.map((h) => ({ t: h.t, v: Math.max(0, (h.total ?? 0) - (h.blocked ?? 0)) })) },
              { name: t('Geblockt'), color: 'var(--s2)', points: history.map((h) => ({ t: h.t, v: h.blocked ?? 0 })) }
            ]} />
        {/if}
        <div class="values">
          <div><div class="label">{t('Aktive Clients')}</div><div class="v">{fmt(ph.clients, 0)}</div></div>
          <div><div class="label">{t('Aus dem Cache')}</div><div class="v">{fmt(pct(ph.cached, ph.queries), 0)} %</div></div>
          <div><div class="label">{t('Blockliste')}</div><div class="v">{t('{a} Domains', { a: fmt(ph.gravity, 0) })}</div></div>
          <div><div class="label">{t('Liste aktualisiert')}</div><div class="v">{fmtAgo(ph.gravity_updated)}</div></div>
        </div>
        {#if ph.top_blocked.length}
          <h3 class="label sub">{t('Am häufigsten geblockt')}</h3>
          <ul class="list">
            {#each ph.top_blocked as d (d.domain)}
              <li><span class="name">{d.domain}</span><span class="num small">{fmt(d.count, 0)}</span></li>
            {/each}
          </ul>
        {/if}
        {#if ph.upstreams.length}
          <h3 class="label sub">{t('Weitergeleitet an')}</h3>
          <ul class="list">
            {#each ph.upstreams as u (u.name)}
              <li>
                <span class="name">{u.name}</span>
                {#if u.ms != null}<span class="muted small num">{fmt(u.ms, 1)} ms</span>{/if}
                <span class="num small">{fmt(u.count, 0)}</span>
              </li>
            {/each}
          </ul>
        {/if}
        <p class="small muted foot">
          {t('Pi-hole {a}{b}', { a: ph.version ?? '', b: ph.updates.length ? t(' · Update verfügbar ({a})', { a: ph.updates.join(', ') }) : '' })}
        </p>
      {/if}
    </Section>

    <Section icon={i.mdiAccessPoint} title={t('WLAN & Switches · UniFi')}>
      {#if uniProblem}
        {@render problem(uniProblem)}
      {:else}
        <ul class="list">
          {#each uni.devices as d (d.id)}
            <li class="dev">
              <span class="ico tone-{d.online ? 'green' : 'red'}"><Icon path={d.features.includes('accessPoint') ? i.mdiAccessPoint : i.mdiEthernet} /></span>
              <div class="grow">
                <div class="name">{d.name ?? d.mac}</div>
                <div class="muted small">
                  {#each [d.model, d.ip, `${clientsOf(d.name)} ${clientsOf(d.name) === 1 ? 'Gerät' : 'Geräte'}`, d.uptime && t('seit {a}', { a: fmtUptime(d.uptime) })].filter(Boolean) as part, k (k)}{k ? ' · ' : ''}<span class="nw">{part}</span>{/each}
                </div>
              </div>
              {#if d.cpu != null}
                <div class="num small muted load">CPU {fmt(d.cpu, 0)} %<br />RAM {fmt(d.mem, 0)} %</div>
              {/if}
              {#if d.update}<span class="pill yellow" title={d.firmware}>{t('Update')}</span>{:else if !d.online}<span class="pill red">{d.state ?? 'Offline'}</span>{/if}
            </li>
          {:else}
            <li class="muted">{t('Keine Geräte gemeldet.')}</li>
          {/each}
        </ul>
        <p class="small muted foot">{t('{clients} verbundene Clients{a}', { clients: uni.clients, a: uni.site ? t(' · Standort {site}', { site: uni.site }) : '' })}</p>
      {/if}
    </Section>

    <ShellyStatus />
  </Arrange>

  <div class="stack below">
    <Section icon={i.mdiDevices} title={t('Geräte im Netz')}>
      {#snippet actions()}
        <span class="muted small">{t('{length} von {a}', { length: shown.length, a: devices.length })}</span>
      {/snippet}
      <div class="tools">
        <div class="seg" role="group" aria-label={t('Netz wählen')}>
          <button aria-pressed={filter === 'lan'} onclick={() => (filter = 'lan')}>{t('Hauptnetz')}</button>
          {#each nets as n (n)}
            <button aria-pressed={filter === n} onclick={() => (filter = n)}>{n}</button>
          {/each}
          <button aria-pressed={filter === 'all'} onclick={() => (filter = 'all')}>{t('Alle')}</button>
        </div>
        <label class="search">
          <Icon path={i.mdiMagnify} />
          <input type="search" placeholder={t('Name, IP, MAC …')} bind:value={query} aria-label={t('Geräte durchsuchen')} />
        </label>
      </div>
      {#if devices.length}
        <div class="table-wrap cards-sm devices">
          <table>
            <thead>
              <tr><th>{t('Name')}</th><th>IP</th><th>{t('Verbindung')}</th><th>{t('Hersteller')}</th><th class="num">{t('DNS-Anfragen')}</th><th>MAC</th></tr>
            </thead>
            <tbody>
              {#each shown as d (d.mac)}
                <tr>
                  <td class="name head">{#if d.name}{d.name}{:else}<span class="unnamed">–</span><span class="unnamed-sm">{d.vendor ?? t('Ohne Namen')}</span>{/if}</td>
                  <td class="num ip end">{d.ip ?? '–'}</td>
                  <td data-label={t('Verbindung')}>
                    {#if d.type}
                      <span class="conn"><Icon path={d.type === 'wireless' ? i.mdiWifi : i.mdiEthernet} />{CONN[d.type] ?? d.type}{d.via ? ` · ${d.via}` : ''}</span>
                      {#if d.since}<span class="muted small since" title={fmtDateTime(d.since)}> {fmtAgo(d.since)}</span>{/if}
                    {:else}
                      <span class="muted">{d.net ?? '–'}</span>
                    {/if}
                  </td>
                  <td class="muted vendor sub" class:none={!d.vendor}>{d.vendor ?? '–'}</td>
                  <td class="num queries" data-label={t('DNS-Anfragen')} title={d.last_query ? t('zuletzt {a}', { a: fmtDateTime(d.last_query) }) : undefined}>{fmt(d.queries, 0)}</td>
                  <td class="muted mac sub">{d.mac}</td>
                </tr>
              {:else}
                <tr><td colspan="6" class="muted full">{t('Kein Gerät passt.')}</td></tr>
              {/each}
            </tbody>
          </table>
        </div>
      {:else}
        <p class="empty">{t('Keine Geräteliste – dafür braucht es OPNsense oder UniFi (oder wenigstens Pi-hole).')}</p>
      {/if}
    </Section>
  </div>
{:else if !error}
  <p class="empty">{t('Netzwerkdaten werden geladen …')}</p>
{/if}

<style>
  .lead { display: flex; align-items: flex-end; justify-content: space-between; gap: 1rem; flex-wrap: wrap; padding-bottom: 0.6rem; margin-bottom: 0.3rem; border-bottom: 1px solid var(--rule); }
  .lead p { margin: 0; }
  h3.sub { margin: 0.9rem 0 0.3rem; font-weight: 600; }
  .foot { margin: 0.6rem 0 0; }

  .gw, .dev { display: flex; align-items: center; gap: 0.7rem; padding: 0.5rem 0; }
  .gw + .gw { border-top: 1px solid var(--rule); }
  .gw { margin-bottom: 0.2rem; }
  .grow { flex: 1; min-width: 0; }
  .name { font-weight: 640; font-stretch: 94%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }

  .list { list-style: none; margin: 0; padding: 0; }
  .list li { display: flex; align-items: center; gap: 0.6rem; padding: 0.4rem 0; border-top: 1px solid var(--rule); }
  .list li:first-child { border-top: 0; }
  .list .name { flex: 1; min-width: 0; font-weight: 500; }
  .list .dev .name { font-weight: 640; }
  .meta::before { content: ' · '; }
  .rates > span + span::before { content: ' · '; }
  .nw { white-space: nowrap; }
  .load { white-space: nowrap; }
  @media (max-width: 560px) { .load { display: none; } }
  .dot { width: 0.55rem; height: 0.55rem; border-radius: 50%; background: var(--off); flex: none; }
  .dot.up { background: var(--green); }

  .below { margin-top: 0.85rem; }
  .tools { display: flex; flex-wrap: wrap; gap: 0.6rem; align-items: center; margin-bottom: 0.6rem; }
  .tools .seg { flex-wrap: wrap; }
  .tools .seg button { padding: 0 0.75rem; }
  @media (pointer: fine) { .tools .seg button, .search input { min-height: 2.2rem; } }
  .search { display: flex; align-items: center; gap: 0.4rem; flex: 1; min-width: 12rem; border: 1px solid var(--rule-strong); border-radius: var(--radius); padding: 0 0.6rem; background: var(--surface); }
  .search :global(svg) { width: 1.1rem; height: 1.1rem; color: var(--muted); flex: none; }
  .search input { border: 0; background: none; outline: none; width: 100%; font: inherit; color: inherit; padding: 0; }
  .search:focus-within { outline: 2px solid var(--accent); outline-offset: 1px; }

  td.name { font-weight: 600; white-space: nowrap; max-width: 16rem; overflow: hidden; text-overflow: ellipsis; }
  td.ip { text-align: left; white-space: nowrap; }
  td.mac { font-variant-numeric: tabular-nums; font-size: 0.8rem; white-space: nowrap; }
  td.vendor { max-width: 12rem; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .conn { display: inline-flex; align-items: center; gap: 0.3rem; white-space: nowrap; }
  .conn :global(svg) { width: 1rem; height: 1rem; color: var(--muted); }
  .unnamed-sm { display: none; }

  /* Handy: Listen zweizeilig statt abgeschnitten, Geräte als Blöcke (app.css .cards-sm) */
  @media (max-width: 719px) {
    .list .name { white-space: normal; overflow-wrap: anywhere; }
    .meta { display: block; }
    .meta::before, .rates > span + span::before { content: none; }
    .rates { display: flex; flex-direction: column; align-items: flex-end; white-space: nowrap; }

    .tools .seg { flex-wrap: nowrap; overflow-x: auto; max-width: 100%; }
    .tools .seg button { flex: none; }
    .search { flex-basis: 100%; }

    .devices tr { grid-template-columns: minmax(0, 1fr) auto; }
    td.name { max-width: none; white-space: normal; }
    .unnamed { display: none; }
    .unnamed-sm { display: inline; color: var(--muted); font-weight: 560; }
    td.vendor, td.mac { order: 1; }
    td.vendor.none { visibility: hidden; }
    .since { display: block; }
    td.queries { text-align: right; }
    td.mac { text-align: right; font-size: 0.78rem; }
    td.vendor { max-width: none; white-space: normal; font-size: 0.8rem; }
    .conn { display: inline; white-space: normal; }
    .conn :global(svg) { vertical-align: -0.15em; margin-right: 0.3rem; }
  }
</style>
