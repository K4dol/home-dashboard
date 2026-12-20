<script>
  import { t } from '$lib/i18n.svelte.js';
  // MeshCore: Nachrichten (Kanäle und direkt), der eigene Repeater mit Nachbarn und Verkehr,
  // der Heltec im WLAN und alle gehörten Knoten. Senden und Abfragen nur mit Schalten-Recht.
  import { tick } from 'svelte';
  import { fmt, fmtAgo, fmtClock, fmtDateTime, fmtHours } from '$lib/format.js';
  import { toast } from '$lib/ha.svelte.js';
  import * as i from '$lib/icons.js';
  import { fmtUptime } from '$lib/lan.js';
  import {
    MAX_CHANNEL_NAME_BYTES, MAX_TEXT_BYTES, NODE_TYPES, addChannel, fmtDbm, fmtHops, fmtRadio, fmtSnr,
    isChannelKey, meshOverview, refreshRepeater, removeChannel, sendMesh, snrTone, textBytes, traceNeighbour
  } from '$lib/mesh.js';
  import { session } from '$lib/session.svelte.js';
  import Arrange from '$lib/ui/Arrange.svelte';
  import Chart from '$lib/ui/Chart.svelte';
  import Icon from '$lib/ui/Icon.svelte';
  import Section from '$lib/ui/Section.svelte';

  const RANGES = [
    { hours: 24, label: '24 h' },
    { hours: 168, label: t('7 Tage') }
  ];

  let hours = $state(24);
  let data = $state(null);
  let error = $state('');

  async function refresh() {
    try {
      data = await meshOverview(hours);
      error = '';
    } catch (e) {
      error = e.message;
    }
  }

  $effect(() => {
    hours;
    refresh();
  });
  $effect(() => {
    const timer = setInterval(refresh, 15000);
    return () => clearInterval(timer);
  });

  const canSend = $derived(!!session.perms?.control);
  const isAdmin = $derived(!!session.perms?.admin);
  const node = $derived(data?.node);
  const st = $derived(data?.stats ?? {});
  const rep = $derived(data?.repeater);
  const rs = $derived(rep?.status);
  const contacts = $derived(data?.contacts ?? []);
  const messages = $derived(data?.messages ?? []);

  // ---- Unterhaltungen ---------------------------------------------------------------------

  // Zuletzt gesehene Nachricht je Unterhaltung, nur in diesem Browser
  let seen = $state(load());
  function load() {
    try {
      return JSON.parse(localStorage.getItem('mesh-seen') ?? '{}');
    } catch {
      return {};
    }
  }
  function markSeen(conv, t) {
    if (!t || (seen[conv] ?? 0) >= t) return;
    seen = { ...seen, [conv]: t };
    try {
      localStorage.setItem('mesh-seen', JSON.stringify(seen));
    } catch {
      // ohne Speicher bleibt nur die Markierung bis zum Neuladen
    }
  }

  // Direkt anschreibbar: Knoten und Raum-Server, nach Namen
  const writable = $derived(
    contacts.filter((c) => c.type === 'chat' || c.type === 'room').sort((a, b) => a.name.localeCompare(b.name, 'de'))
  );

  // Reiter: Kanäle, Unterhaltungen mit Nachrichten und die gerade neu begonnene –
  // nicht jeder gehörte Knoten
  let conv = $state('c0');
  const convs = $derived.by(() => {
    const out = (data?.channels ?? []).map((c) => ({ id: `c${c.idx}`, name: c.name, channel: true }));
    const names = new Map(writable.map((c) => [`d${c.prefix}`, c.name]));
    const direct = new Map();
    for (const m of messages) if (m.conv.startsWith('d') && !direct.has(m.conv)) direct.set(m.conv, names.get(m.conv) ?? m.name ?? m.conv.slice(1, 9));
    if (conv.startsWith('d') && !direct.has(conv) && names.has(conv)) direct.set(conv, names.get(conv));
    for (const [id, name] of direct) out.push({ id, name, channel: false });
    for (const c of out) {
      const own = messages.filter((m) => m.conv === c.id);
      c.last = own.at(-1)?.t ?? (c.channel ? 0 : Infinity); // neu begonnen: vorne
      c.unread = own.filter((m) => m.dir === 'in' && m.t > (seen[c.id] ?? 0)).length;
    }
    // Kanäle zuerst, dann die Unterhaltungen mit der neuesten Nachricht
    return [...out.filter((c) => c.channel), ...out.filter((c) => !c.channel).sort((a, b) => b.last - a.last)];
  });

  const current = $derived(convs.find((c) => c.id === conv) ?? convs[0]);
  const thread = $derived(messages.filter((m) => m.conv === current?.id));

  let box = $state();
  $effect(() => {
    const last = thread.at(-1);
    if (!current || !last) return;
    markSeen(current.id, last.t);
    tick().then(() => box && (box.scrollTop = box.scrollHeight));
  });

  let text = $state('');
  let sending = $state(false);
  const prefixBytes = $derived(current?.channel ? textBytes(`${node?.name ?? ''}: `) : 0);
  const left = $derived(MAX_TEXT_BYTES - prefixBytes - textBytes(text));

  async function send(e) {
    e.preventDefault();
    if (!text.trim() || left < 0 || !current) return;
    sending = true;
    try {
      await sendMesh(current.id, text.trim());
      text = '';
      await refresh();
    } catch (err) {
      toast(err.message);
    }
    sending = false;
  }

  function openDirect(c) {
    conv = `d${c.prefix}`;
    document.getElementById('nachrichten')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  }

  // „Neue Nachricht“: Knoten wählen, dann öffnet sich die Unterhaltung
  let picking = $state(false);
  let input = $state();
  function pick(e) {
    const prefix = e.currentTarget.value;
    if (!prefix) return;
    conv = `d${prefix}`;
    picking = false;
    tick().then(() => input?.focus());
  }

  // Knoten: erst die 5 zuletzt gehörten, „Mehr anzeigen“ holt je 5 weitere
  const STEP = 5;
  let shown = $state(STEP);

  const STATUS = {
    sent: { text: t('gesendet'), tone: 'neutral' },
    acked: { text: t('zugestellt'), tone: 'green' },
    unconfirmed: { text: t('nicht bestätigt'), tone: 'yellow' }
  };

  // ---- Kanäle -----------------------------------------------------------------------------

  const channelKind = (c) => (c.hashtag ? t('Hashtag-Kanal') : c.name === 'Public' ? t('Öffentlicher Kanal') : t('Privater Kanal'));

  let newName = $state('');
  let newKey = $state('');
  let adding = $state(false);
  const hashtag = $derived(newName.trim().startsWith('#'));
  const nameOk = $derived(newName.trim().replace(/^#/, '') !== '' && textBytes(newName.trim()) <= MAX_CHANNEL_NAME_BYTES);
  const keyOk = $derived(hashtag || !newKey.trim() || isChannelKey(newKey.trim()));

  async function add(e) {
    e.preventDefault();
    if (!nameOk || !keyOk) return;
    adding = true;
    try {
      const ch = await addChannel(newName.trim(), hashtag ? null : newKey.trim());
      toast(t('Kanal {name} angelegt.', { name: ch.name }));
      newName = '';
      newKey = '';
      await refresh();
      conv = `c${ch.idx}`;
    } catch (err) {
      toast(err.message);
    }
    adding = false;
  }

  // Entfernen erst beim zweiten Tippen
  let armed = $state(null);
  async function drop(c) {
    if (armed !== c.idx) {
      armed = c.idx;
      setTimeout(() => armed === c.idx && (armed = null), 4000);
      return;
    }
    armed = null;
    try {
      await removeChannel(c.idx);
      toast(t('Kanal {name} entfernt.', { name: c.name }));
      if (conv === `c${c.idx}`) conv = 'c0';
      await refresh();
    } catch (err) {
      toast(err.message);
    }
  }

  async function copy(c) {
    try {
      await navigator.clipboard.writeText(c.key);
      toast(t('Schlüssel von {name} kopiert.', { name: c.name }));
    } catch {
      toast(t('Kopieren nicht möglich – den Schlüssel bitte markieren.'));
    }
  }

  // ---- Repeater ---------------------------------------------------------------------------

  // Abfrage alle 15 min; nach 40 min ohne Antwort gilt er als still
  const fresh = $derived(rep?.t && Date.now() - rep.t < 40 * 60000);
  let asking = $state(false);
  async function ask() {
    asking = true;
    try {
      await refreshRepeater();
      toast(t('Repeater wird abgefragt – die Antwort kommt per Funk in ein paar Sekunden.'));
      setTimeout(refresh, 20000);
    } catch (err) {
      toast(err.message);
    }
    asking = false;
  }

  // Trace: Heltec → Repeater → Nachbar → Repeater → Heltec. Wichtig ist die Strecke zwischen
  // den beiden Repeatern (hin = beim Nachbarn gehört, zurück = bei unserem)
  let tracing = $state(null);
  async function trace(n) {
    tracing = n.prefix;
    try {
      const r = await traceNeighbour(n.prefix.slice(0, 8));
      toast(r.ok ? t('{a} antwortet.', { a: n.name ?? n.prefix }) : t('Keine Antwort von {a}.', { a: n.name ?? n.prefix }));
      await refresh();
    } catch (err) {
      toast(err.message);
    }
    tracing = null;
  }
  const LEGS = [t('Heltec → Repeater'), t('Repeater → Nachbar'), t('Nachbar → Repeater'), t('Repeater → Heltec')];
  const legsTitle = (snr) => snr?.map((v, k) => `${LEGS[k]}: ${fmtSnr(v)}`).join('\n');

  const range = $derived.by(() => {
    data;
    const end = Date.now();
    return { start: end - hours * 3600000, end };
  });
  const pts = (rows, k) => (rows ?? []).filter((r) => r[k] != null).map((r) => ({ t: r.t, v: r[k] }));
  const sum = (...xs) => (xs.some((x) => x == null) ? null : xs.reduce((a, b) => a + b, 0));
</script>

{#snippet rangeSeg()}
  <div class="seg range" role="group" aria-label={t('Zeitraum')}>
    {#each RANGES as r (r.hours)}
      <button aria-pressed={hours === r.hours} onclick={() => (hours = r.hours)}>{r.label}</button>
    {/each}
  </div>
{/snippet}

{#if error}
  <p class="problem">{t('Mesh-Daten nicht geladen: {error}', { error })}</p>
{/if}

{#if data && !data.configured}
  <p class="empty">{t('Kein MeshCore-Gerät eingerichtet – in config/dashboard.yaml fehlt der Abschnitt')} <code>{t('mesh')}</code>.</p>
{:else if data}
  {#if !data.connected}
    <p class="problem">{t('Keine Verbindung zum Heltec{a}. Das Dashboard versucht es weiter.', { a: data.error ? `: ${data.error}` : '' })}</p>
  {/if}

  <Arrange page="mesh">
    <Section icon={i.mdiForum} title={t('Nachrichten')} id="nachrichten">
      {#snippet actions()}
        {#if canSend && writable.length}
          <button type="button" onclick={() => (picking = !picking)} aria-expanded={picking}><Icon path={i.mdiPlus} />{t('Neue Nachricht')}</button>
        {/if}
      {/snippet}
      {#if picking}
        <label class="pick">
          <span class="label">{t('An welchen Knoten?')}</span>
          <!-- svelte-ignore a11y_autofocus -->
          <select onchange={pick} autofocus>
            <option value="">{t('Knoten wählen …')}</option>
            {#each writable as c (c.key)}
              <option value={c.prefix}>{c.name}{c.type === 'room' ? t(' (Raum-Server)') : ''} · {fmtHops(c.hops)}</option>
            {/each}
          </select>
        </label>
      {/if}
      <div class="convs" role="tablist" aria-label={t('Unterhaltung wählen')}>
        {#each convs as c (c.id)}
          <button role="tab" aria-selected={c.id === current?.id} class:active={c.id === current?.id} onclick={() => (conv = c.id)}>
            <Icon path={c.channel ? i.mdiPound : i.mdiAccountGroup} />
            <span>{c.name}</span>
            {#if c.unread && c.id !== current?.id}<span class="badge" aria-label={t('{unread} neu', { unread: c.unread })}>{c.unread}</span>{/if}
          </button>
        {/each}
      </div>

      <div class="thread" bind:this={box} aria-live="polite">
        {#each thread as m (m.id)}
          <div class="msg" class:out={m.dir === 'out'}>
            <div class="meta small">
              <span class="who">{m.dir === 'out' ? t('Ich') : (m.name ?? t('Unbekannt'))}</span>
              <span class="muted" title={fmtDateTime(m.t)}>{Date.now() - m.t < 864e5 ? fmtClock(m.t) : fmtDateTime(m.t)}</span>
              {#if m.dir === 'in'}
                <span class="muted">{fmtHops(m.hops)}{m.snr != null ? ` · SNR ${fmtSnr(m.snr)}` : ''}</span>
              {:else if STATUS[m.status] && !current?.channel}
                <span class="pill {STATUS[m.status].tone}">{STATUS[m.status].text}</span>
              {/if}
            </div>
            <p class="text">{m.text}</p>
          </div>
        {:else}
          <p class="empty small">{t('Noch keine Nachrichten{a}.', { a: current?.channel ? t(' in #{name}', { name: current.name }) : '' })}</p>
        {/each}
      </div>

      {#if canSend && current}
        <form class="compose" onsubmit={send}>
          <input bind:this={input} bind:value={text} placeholder={current.channel ? t('Nachricht an #{name}', { name: current.name }) : t('Nachricht an {name}', { name: current.name })}
            aria-label={t('Nachricht')} maxlength="150" autocomplete="off" disabled={!data.connected} />
          <button class="primary" disabled={sending || !text.trim() || left < 0 || !data.connected} aria-label={t('Senden')}>
            <Icon path={i.mdiSend} />
          </button>
        </form>
        <p class="small muted hint" class:over={left < 0}>
          {left < 0 ? t('{a} Byte zu lang', { a: -left }) : t('noch {left} Byte', { left })}{current.channel ? t(' · im Kanal liest jeder mit') : ''}
        </p>
      {/if}
    </Section>

    <Section icon={i.mdiPound} title={t('Kanäle')}>
      {#snippet actions()}
        <span class="muted small">{data.channels.length}</span>
      {/snippet}
      <ul class="list chans">
        {#each data.channels as c (c.idx)}
          <li>
            <span class="ico tone-{c.hashtag ? 'blue' : c.name === 'Public' ? 'green' : 'purple'}"><Icon path={c.hashtag ? i.mdiPound : c.name === 'Public' ? i.mdiForum : i.mdiLock} /></span>
            <span class="name">
              {c.name}
              <span class="meta muted small">{t('{a} · Platz {idx}', { a: channelKind(c), idx: c.idx })}</span>
              {#if c.key}<code class="key">{c.key}</code>{/if}
            </span>
            {#if isAdmin}
              <span class="tools">
                {#if c.key}
                  <button type="button" class="icon-btn" onclick={() => copy(c)} aria-label={t('Schlüssel von {name} kopieren', { name: c.name })} title={t('Schlüssel kopieren')}>
                    <Icon path={i.mdiContentCopy} />
                  </button>
                {/if}
                <button type="button" class={armed === c.idx ? 'danger' : 'icon-btn'} onclick={() => drop(c)} disabled={!data.connected}
                  aria-label={armed === c.idx ? t('{name} wirklich entfernen', { name: c.name }) : t('{name} entfernen', { name: c.name })} title={t('Kanal entfernen')}>
                  <Icon path={i.mdiTrashCan} />{#if armed === c.idx}{t('Wirklich entfernen')}{/if}
                </button>
              </span>
            {/if}
          </li>
        {:else}
          <li class="muted small">{t('Keine Kanäle eingerichtet.')}</li>
        {/each}
      </ul>
      {#if armed != null}
        <p class="small muted hint">{t('Die gespeicherten Nachrichten des Kanals gehen mit.')}</p>
      {/if}

      {#if isAdmin}
        <form class="addch" onsubmit={add}>
          <h3 class="label sub">{t('Kanal hinzufügen')}</h3>
          <div class="row">
            <input bind:value={newName} placeholder={t('#test oder Verein')} aria-label={t('Kanalname')} autocomplete="off" autocapitalize="none" spellcheck="false" />
            {#if newName.trim() && !hashtag}
              <input class="mono" bind:value={newKey} placeholder={t('Schlüssel (32 Hex), leer = zufällig')} aria-label={t('Schlüssel')} autocomplete="off" autocapitalize="none" spellcheck="false" maxlength="32" />
            {/if}
            <button class="primary" disabled={adding || !nameOk || !keyOk || !data.connected}><Icon path={i.mdiPlus} />{t('Hinzufügen')}</button>
          </div>
          <p class="small muted hint" class:over={newName.trim() && (!nameOk || !keyOk)}>
            {#if newName.trim() && !nameOk}
              {t('Name zu lang (höchstens {MAX_CHANNEL_NAME_BYTES} Byte).', { MAX_CHANNEL_NAME_BYTES })}
            {:else if !keyOk}
              {t('Der Schlüssel braucht genau 32 Hex-Zeichen (0–9, a–f).')}
            {:else if hashtag}
              {t('Hashtag-Kanal: Der Schlüssel ergibt sich aus dem Namen, jeder mit demselben #Namen liest mit.')}
            {:else if newName.trim()}
              {t('Privater Kanal: Wer mitlesen soll, braucht Name und Schlüssel.')}
            {:else}
              {t('Mit # davor tritt der Heltec einem Hashtag-Kanal bei, ohne # entsteht ein privater Kanal.')}
            {/if}
          </p>
        </form>
      {/if}
    </Section>

    {#if rep}
      <Section icon={i.mdiRadioTower} title={t('Repeater')}>
        {#snippet actions()}
          {#if canSend && data.connected}
            <button type="button" onclick={ask} disabled={asking}><Icon path={i.mdiRefresh} />{t('Abfragen')}</button>
          {/if}
        {/snippet}
        <div class="lead">
          <div>
            <div class="label">{rep.name}</div>
            <div class="value">{rep.neighbours.length} <span class="small">{rep.neighbours.length === 1 ? t('Nachbar') : t('Nachbarn')}</span></div>
          </div>
          {#if fresh}
            <span class="pill green">{t('Antwortet')}</span>
          {:else if rep.t}
            <span class="pill yellow">{t('Zuletzt {a}', { a: fmtAgo(rep.t) })}</span>
          {:else}
            <span class="pill neutral">{t('Noch nie erreicht')}</span>
          {/if}
        </div>
        {#if rep.error}<p class="problem small">{rep.error}</p>{/if}

        {#if rs}
          <div class="values">
            <div><div class="label">{t('Läuft seit')}</div><div class="v">{fmtUptime(rs.uptime)}</div></div>
            <div><div class="label">{t('Rauschpegel')}</div><div class="v">{fmtDbm(rs.noise_floor)}</div></div>
            <div><div class="label">{t('Letztes Signal')}</div><div class="v">{fmtDbm(rs.last_rssi)} · {fmtSnr(rs.last_snr)}</div></div>
            <div><div class="label">{t('Warteschlange')}</div><div class="v">{fmt(rs.tx_queue_len, 0)}</div></div>
          </div>

          <h3 class="label sub">{t('Netzwerkverkehr')}</h3>
          <div class="values">
            <div><div class="label">{t('Empfangen')}</div><div class="v">{fmt(rs.nb_recv, 0)}</div></div>
            <div><div class="label">{t('Gesendet')}</div><div class="v">{fmt(rs.nb_sent, 0)}</div></div>
            <div><div class="label">{t('Flood ↓ / ↑')}</div><div class="v">{fmt(rs.recv_flood, 0)} / {fmt(rs.sent_flood, 0)}</div></div>
            <div><div class="label">{t('Direkt ↓ / ↑')}</div><div class="v">{fmt(rs.recv_direct, 0)} / {fmt(rs.sent_direct, 0)}</div></div>
            <div><div class="label">{t('Duplikate')}</div><div class="v">{fmt(sum(rs.flood_dups, rs.direct_dups), 0)}</div></div>
            <div><div class="label">{t('Empfangsfehler')}</div><div class="v">{fmt(rs.recv_errors, 0)}</div></div>
            <div><div class="label">{t('Sendezeit')}</div><div class="v">{fmtHours(rs.airtime / 3600)}</div></div>
            <div><div class="label">{t('Empfangszeit')}</div><div class="v">{fmtHours(rs.rx_airtime / 3600)}</div></div>
          </div>
          {@render rangeSeg()}
          {#if rep.traffic.length > 1}
            <Chart unit="Pakete/h" digits={0} height={150} yMin={0} {...range}
              label={t('Pakete je Stunde am Repeater, empfangen und gesendet')}
              series={[
                { name: t('Empfangen'), color: 'var(--s1)', points: pts(rep.traffic, 'rx') },
                { name: t('Gesendet'), color: 'var(--s2)', points: pts(rep.traffic, 'tx') }
              ]} />
            <h3 class="label sub">{t('Sendezeit-Anteil')}</h3>
            <Chart unit="%" digits={2} height={90} yMin={0} {...range}
              label={t('Anteil der Zeit, in der der Repeater sendet')}
              series={[{ name: t('Sendezeit'), color: 'var(--s3)', points: pts(rep.traffic, 'tx_air') }]} />
          {:else}
            <p class="muted small">{t('Der Verlauf entsteht mit jeder Abfrage (alle 15 Minuten).')}</p>
          {/if}
        {/if}

        <h3 class="label sub">{t('Nachbarn')}</h3>
        <ul class="list">
          {#each rep.neighbours as n (n.prefix)}
            {@const tr = n.trace}
            <li>
              <span class="name">
                {n.name ?? n.prefix}{#if n.name}<span class="meta muted small">{n.prefix}</span>{/if}
                {#if tr}
                  <span class="meta small trace" class:bad={!tr.ok} title={legsTitle(tr.snr)}>
                    {t('Trace {a}:', { a: fmtAgo(tr.t) })} {#if !tr.ok}{t('keine Antwort')}{:else}{t('Antwort in {a} s', { a: fmt(tr.ms / 1000, 1) })}{#if tr.snr} {t('· hin {a} · zurück {b}', { a: fmtSnr(tr.snr[1]), b: fmtSnr(tr.snr[2]) })}{/if}{/if}
                  </span>
                {/if}
              </span>
              <span class="muted small" title={fmtDateTime(n.heard)}>{fmtAgo(n.heard)}</span>
              <span class="pill {snrTone(n.snr)}">SNR {fmtSnr(n.snr)}</span>
              {#if canSend && data.connected}
                <button type="button" class="trace-btn" onclick={() => trace(n)} disabled={tracing != null}
                  aria-label={t('Trace zu {a}', { a: n.name ?? n.prefix })} title={t('Testpaket über unseren Repeater zu diesem Nachbarn und zurück')}>
                  <Icon path={i.mdiRadar} />{tracing === n.prefix ? t('Läuft …') : t('Trace')}
                </button>
              {/if}
            </li>
          {:else}
            <li class="muted small">{rs ? t('Der Repeater hat noch keinen anderen Knoten direkt gehört.') : t('Noch keine Antwort vom Repeater.')}</li>
          {/each}
        </ul>
        {#if tracing}<p class="small muted hint">{t('Trace läuft – die Antwort kommt per Funk, das kann bis zu einer Minute dauern.')}</p>{/if}
        <p class="small muted foot">{t('Schlüssel {a}…{b}', { a: rep.key.slice(0, 12), b: rep.t ? t(' · abgefragt {a}', { a: fmtAgo(rep.t) }) : '' })}</p>
      </Section>
    {/if}

    <Section icon={i.mdiRouterWireless} title={node?.name ? `Heltec · ${node.name}` : t('Heltec')}>
      {#snippet actions()}
        <span class="pill {data.connected ? 'green' : 'red'}">{data.connected ? t('Verbunden') : t('Getrennt')}</span>
      {/snippet}
      <div class="values">
        <div><div class="label">{t('Rauschpegel')}</div><div class="v">{fmtDbm(st.noise_floor)}</div></div>
        <div><div class="label">{t('Letztes Signal')}</div><div class="v">{fmtDbm(st.last_rssi)} · {fmtSnr(st.last_snr)}</div></div>
        <div><div class="label">{t('Empfangen')}</div><div class="v">{fmt(st.recv, 0)}</div></div>
        <div><div class="label">{t('Gesendet')}</div><div class="v">{fmt(st.sent, 0)}</div></div>
        <div><div class="label">{t('Flood ↓ / ↑')}</div><div class="v">{fmt(st.flood_rx, 0)} / {fmt(st.flood_tx, 0)}</div></div>
        <div><div class="label">{t('Direkt ↓ / ↑')}</div><div class="v">{fmt(st.direct_rx, 0)} / {fmt(st.direct_tx, 0)}</div></div>
        <div><div class="label">{t('Sendezeit')}</div><div class="v">{st.tx_air_secs == null ? '–' : fmtHours(st.tx_air_secs / 3600)}</div></div>
        <div><div class="label">{t('Läuft seit')}</div><div class="v">{fmtUptime(st.uptime_secs)}</div></div>
      </div>
      {#if !rep}{@render rangeSeg()}{/if}
      {#if data.traffic.length > 1}
        <h3 class="label sub">{t('Pakete je Stunde')}</h3>
        <Chart unit="Pakete/h" digits={0} height={120} yMin={0} {...range}
          label={t('Pakete je Stunde am Heltec, empfangen und gesendet')}
          series={[
            { name: t('Empfangen'), color: 'var(--s1)', points: pts(data.traffic, 'rx') },
            { name: t('Gesendet'), color: 'var(--s2)', points: pts(data.traffic, 'tx') }
          ]} />
      {/if}
      <p class="small muted foot">
        {[node?.model, node?.firmware, fmtRadio(node), node?.host].filter(Boolean).join(' · ')}
      </p>
    </Section>

    <Section icon={i.mdiAccessPointNetwork} title={t('Knoten')}>
      {#snippet actions()}
        <span class="muted small">{contacts.length}</span>
      {/snippet}
      <ul class="list nodes">
        {#each contacts.slice(0, shown) as c (c.key)}
          {@const nt = NODE_TYPES[c.type] ?? NODE_TYPES.chat}
          <li>
            <span class="ico tone-{c.own_repeater ? 'accent' : c.heard ? 'green' : 'off'}" title={nt.label}><Icon path={nt.icon} /></span>
            <span class="name">
              {c.name}{#if c.own_repeater}<span class="pill neutral tag">{t('eigener')}</span>{/if}
              <span class="meta muted small">{nt.label} · {fmtHops(c.hops)} · {c.heard ? t('gehört {a}', { a: fmtAgo(c.heard) }) : t('noch nie gehört')}</span>
            </span>
            {#if canSend && (c.type === 'chat' || c.type === 'room')}
              <button type="button" class="icon-btn" onclick={() => openDirect(c)} aria-label={t('Nachricht an {name}', { name: c.name })} title={t('Nachricht schreiben')}>
                <Icon path={i.mdiMessageText} />
              </button>
            {/if}
          </li>
        {:else}
          <li class="muted small">{t('Der Heltec hat noch keinen Knoten gehört.')}</li>
        {/each}
      </ul>
      {#if contacts.length > shown}
        <button class="more" onclick={() => (shown += STEP)}>{t('Mehr anzeigen ({a})', { a: contacts.length - shown })}</button>
      {/if}
    </Section>
  </Arrange>
{:else if !error}
  <p class="empty">{t('Mesh-Daten werden geladen …')}</p>
{/if}

<style>
  .lead { display: flex; align-items: flex-end; justify-content: space-between; gap: 1rem; flex-wrap: wrap; padding-bottom: 0.6rem; margin-bottom: 0.3rem; border-bottom: 1px solid var(--rule); }
  h3.sub { margin: 0.9rem 0 0.3rem; font-weight: 600; }
  .foot { margin: 0.6rem 0 0; }
  .range { margin: 0.5rem 0 0.4rem; }
  .range button { padding: 0 0.75rem; }
  button :global(svg) { width: 1.1rem; height: 1.1rem; }

  /* Unterhaltungen als Reiter, am Handy waagrecht scrollbar */
  .convs { display: flex; gap: 0.4rem; overflow-x: auto; padding-bottom: 0.5rem; border-bottom: 1px solid var(--rule); }
  .convs button { flex: none; display: inline-flex; align-items: center; gap: 0.35rem; padding: 0 0.7rem; background: var(--surface); }
  .convs button.active { background: var(--chapter); border-color: var(--chapter); color: var(--on-chapter); font-weight: 650; }
  .badge { min-width: 1.2rem; padding: 0 0.3rem; border-radius: 0.6rem; background: var(--chapter); color: var(--on-chapter); font-size: 0.72rem; font-weight: 700; text-align: center; font-variant-numeric: tabular-nums; }

  .thread { max-height: 26rem; min-height: 6rem; overflow-y: auto; padding: 0.3rem 0; }
  .msg { padding: 0.45rem 0; border-top: 1px solid var(--rule); max-width: 92%; }
  .msg:first-child { border-top: 0; }
  .msg.out { margin-left: auto; text-align: right; }
  .msg.out .meta { justify-content: flex-end; }
  .msg.out .text { display: inline-block; text-align: left; padding: 0.3rem 0.55rem; background: var(--sunk); border-radius: var(--radius); }
  .meta { display: flex; flex-wrap: wrap; align-items: center; gap: 0.15rem 0.6rem; }
  .who { font-weight: 650; }
  .text { margin: 0.15rem 0 0; white-space: pre-wrap; overflow-wrap: anywhere; }

  .compose { display: flex; gap: 0.5rem; margin-top: 0.5rem; }
  .compose input { flex: 1; min-width: 0; }
  .compose button { flex: none; display: inline-grid; place-items: center; padding: 0 0.9rem; }
  .hint { margin: 0.3rem 0 0; }
  .hint.over { color: var(--red); }

  .list { list-style: none; margin: 0; padding: 0; }
  .list li { display: flex; align-items: center; gap: 0.6rem; padding: 0.4rem 0; border-top: 1px solid var(--rule); }
  .list li:first-child { border-top: 0; }
  .list .name { flex: 1; min-width: 0; font-weight: 600; overflow-wrap: anywhere; }
  .meta { font-weight: 450; }
  .list .name > .meta { display: block; }
  .nodes .ico, .chans .ico { flex: none; }
  .key { display: block; margin-top: 0.15rem; font-size: 0.78rem; color: var(--muted); overflow-wrap: anywhere; user-select: all; }
  .tools { display: flex; align-items: center; gap: 0.3rem; flex: none; }
  .tools .danger { display: inline-flex; align-items: center; gap: 0.3rem; padding: 0 0.6rem; }
  .addch { margin-top: 0.4rem; border-top: 1px solid var(--rule); }
  .addch .row { display: flex; flex-wrap: wrap; gap: 0.5rem; }
  .addch input { flex: 1 1 10rem; min-width: 0; }
  .addch .mono { flex-basis: 18rem; font-variant-numeric: tabular-nums; }
  .addch button { display: inline-flex; align-items: center; gap: 0.35rem; }
  .pick { display: flex; flex-direction: column; gap: 0.25rem; padding-bottom: 0.6rem; margin-bottom: 0.5rem; border-bottom: 1px solid var(--rule); }
  .more { margin-top: 0.6rem; width: 100%; }
  .trace { color: var(--muted); }
  .trace.bad { color: var(--red); }
  .trace-btn { flex: none; display: inline-flex; align-items: center; gap: 0.3rem; padding: 0 0.6rem; }
  .tag { margin-left: 0.4rem; font-size: 0.7rem; vertical-align: 0.1em; }
</style>
