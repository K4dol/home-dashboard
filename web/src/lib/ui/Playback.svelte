<script>
  import { t } from '$lib/i18n.svelte.js';
  // Aufnahmen vom NAS: Tag wählen, Clips auf einer 24-Stunden-Leiste und als Vorschaubilder,
  // abspielen direkt vom NAS (über das Backend). Nach dem Ende läuft der nächste Clip weiter.
  import { untrack } from 'svelte';
  import { fmtClock } from '$lib/format.js';
  import * as i from '$lib/icons.js';
  import { load } from '$lib/session.svelte.js';
  import Icon from './Icon.svelte';

  /** days: verfügbare Tage (YYYY-MM-DD, neueste zuerst); jump: { time } = zu dieser Zeit springen */
  let { days, jump = null, lenses = [t('Weitwinkel'), 'Tele'] } = $props();

  // H.265 (4K-Hauptstream der Kamera) können Safari und Chrome/Edge mit Hardware-Decoder
  const hevc = typeof document !== 'undefined' && !!document.createElement('video').canPlayType('video/mp4; codecs="hvc1.1.6.L153.B0"');
  const dayFmt = new Intl.DateTimeFormat('de-AT', { weekday: 'short', day: '2-digit', month: '2-digit', year: 'numeric' });

  // Startet beim neuesten Tag; danach wählt man selbst
  let day = $state(untrack(() => days[0]));
  let lens = $state(0);
  let clips = $state([]);
  let loading = $state(false);
  let error = $state('');
  let current = $state(null);
  let videoError = $state(false);
  let autoNext = $state(true);
  let note = $state('');
  let pendingTime = null;
  let video = $state();

  const shown = $derived(clips.filter((c) => c.lens === lens));
  const dayIndex = $derived(days.indexOf(day));
  const localDay = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
  const secondsOfDay = (iso) => {
    const d = new Date(iso);
    return d.getHours() * 3600 + d.getMinutes() * 60 + d.getSeconds();
  };

  $effect(() => {
    const d = day;
    loading = true;
    error = '';
    load(`/recordings?day=${d}`)
      .then((list) => {
        if (d !== day) return;
        clips = list;
        if (pendingTime) pickNear(pendingTime);
        else if (!current || current.path.slice(0, 10) !== d.replaceAll('-', '/')) current = null;
      })
      .catch((e) => (error = e.message))
      .finally(() => (loading = false));
  });

  // Von einer Erkennung hierher: Tag der Erkennung, Clip um diese Zeit
  $effect(() => {
    if (!jump) return;
    const t = new Date(jump.time);
    untrack(() => jumpTo(t));
  });

  function jumpTo(t) {
    pendingTime = t;
    lens = 0;
    const d = localDay(t);
    if (!days.includes(d)) {
      note = t('Zu dieser Zeit gibt es keine Aufnahme auf dem NAS.');
      pendingTime = null;
      return;
    }
    if (d === day && clips.length) pickNear(t);
    else day = d;
  }

  function pickNear(t) {
    pendingTime = null;
    const list = clips.filter((c) => c.lens === lens);
    const ms = t.getTime();
    // Letzter Clip, der vor der Erkennung (mit etwas Vorlauf) begann, sonst der nächste danach
    const before = list.filter((c) => new Date(c.start).getTime() <= ms + 10000).at(-1);
    const pick = before && ms - new Date(before.start).getTime() < 180000 ? before : list.find((c) => new Date(c.start).getTime() > ms);
    note = pick ? '' : t('Zu dieser Zeit gibt es keine Aufnahme auf dem NAS.');
    if (pick) play(pick);
  }

  function play(c) {
    current = c;
    videoError = false;
    note = '';
  }

  function next() {
    if (!autoNext || !current) return;
    const idx = shown.findIndex((c) => c.path === current.path);
    if (idx >= 0 && idx + 1 < shown.length) play(shown[idx + 1]);
  }

  const step = (dir) => {
    const n = dayIndex + dir;
    if (n >= 0 && n < days.length) day = days[n];
  };
</script>

<div class="playback">
  <div class="stage">
    {#if current}
      <!-- svelte-ignore a11y_media_has_caption -->
      <video
        bind:this={video}
        src="/api/recordings/file/{current.path}"
        controls
        autoplay
        playsinline
        preload="metadata"
        onended={next}
        onerror={() => (videoError = true)}
      ></video>
      <span class="stamp-on">{t('{a} · {b} Uhr', { a: lenses[current.lens] ?? '', b: fmtClock(current.start) })}</span>
      {#if videoError}
        <div class="over">
          <p>{hevc ? t('Clip lässt sich nicht abspielen.') : t('Dieser Browser kann die Aufnahmen (H.265, 4K) nicht abspielen.')}</p>
          <p class="small">{t('Safari sowie Chrome und Edge auf Handy, Mac und Windows können es meist. Herunterladen geht immer.')}</p>
          <a class="dl" href="/api/recordings/file/{current.path}?download=1"><Icon path={i.mdiDownload} /> {t('Herunterladen')}</a>
        </div>
      {/if}
    {:else}
      <div class="ph muted small">{loading ? t('Lade Aufnahmen …') : shown.length ? t('Clip auswählen') : t('Keine Aufnahmen an diesem Tag')}</div>
    {/if}
  </div>

  <div class="tools">
    <div class="days">
      <button class="icon-btn" onclick={() => step(1)} disabled={dayIndex >= days.length - 1} aria-label={t('Tag davor')}><Icon path={i.mdiChevronLeft} /></button>
      <select bind:value={day} aria-label={t('Tag')}>
        {#each days as d (d)}<option value={d}>{dayFmt.format(new Date(`${d}T12:00`))}</option>{/each}
      </select>
      <button class="icon-btn" onclick={() => step(-1)} disabled={dayIndex <= 0} aria-label={t('Tag danach')}><Icon path={i.mdiChevronRight} /></button>
    </div>
    <div class="seg" role="group" aria-label={t('Objektiv')}>
      {#each lenses as text, n (text)}
        <button aria-pressed={lens === n} onclick={() => (lens = n)}>{text}</button>
      {/each}
    </div>
    <label class="auto small"><input type="checkbox" bind:checked={autoNext} /> {t('Weiter abspielen')}</label>
    {#if current}
      <a class="icon-btn dl-btn" href="/api/recordings/file/{current.path}?download=1" aria-label={t('Clip herunterladen')} title={t('Clip herunterladen')}><Icon path={i.mdiDownload} /></a>
    {/if}
  </div>

  {#if !hevc}
    <p class="small muted">{t('Hinweis: Dieser Browser meldet keine H.265-Unterstützung – die 4K-Aufnahmen laufen evtl. nur als Download.')}</p>
  {/if}
  {#if note}<p class="small problem" role="status">{note}</p>{/if}
  {#if error}<p class="small problem" role="alert">{error}</p>{/if}

  <!-- 24-Stunden-Leiste: jeder Strich ein Clip -->
  <div class="timeline" aria-hidden="true">
    {#each shown as c (c.path)}
      <button
        class="mark"
        class:on={current?.path === c.path}
        style="left: {(secondsOfDay(c.start) / 86400) * 100}%"
        tabindex="-1"
        aria-label={t('Clip um {a} Uhr', { a: fmtClock(c.start) })}
        onclick={() => play(c)}
      ></button>
    {/each}
    {#each [0, 6, 12, 18] as h (h)}<span class="tick" style="left: {(h / 24) * 100}%">{h}</span>{/each}
  </div>

  {#if shown.length}
    <p class="label count">{t('{length} Clips · {a}', { length: shown.length, a: lenses[lens] })}</p>
    <ul class="clips">
      {#each shown as c (c.path)}
        <li>
          <button class="clip" class:on={current?.path === c.path} onclick={() => play(c)} aria-label={t('Clip um {a} Uhr', { a: fmtClock(c.start) })} aria-current={current?.path === c.path}>
            {#if c.thumb}<img src="/api/recordings/thumb/{c.thumb}" alt="" loading="lazy" decoding="async" />{/if}
            <span class="time num">{fmtClock(c.start)}</span>
          </button>
        </li>
      {/each}
    </ul>
  {/if}
</div>

<style>
  .playback { display: grid; gap: 0.6rem; }
  .stage { position: relative; aspect-ratio: 16 / 9; background: #0d0c0a; border-radius: 3px; overflow: hidden; }
  video { display: block; width: 100%; height: 100%; object-fit: contain; }
  .ph { display: grid; place-items: center; height: 100%; color: #b8b2a6; }
  .stamp-on {
    position: absolute; top: 0.5rem; left: 0.5rem; border-radius: 3px; font-size: 0.75rem; font-weight: 650;
    background: rgb(0 0 0 / 0.55); color: #fff; padding: 0.25rem 0.6rem; font-variant-numeric: tabular-nums; pointer-events: none;
  }
  .over {
    position: absolute; inset: 0; display: grid; place-content: center; justify-items: center; gap: 0.3rem;
    padding: 1rem; text-align: center; background: rgb(0 0 0 / 0.75); color: #fff;
  }
  .over p { margin: 0; max-width: 30rem; }
  .dl { display: inline-flex; gap: 0.35rem; align-items: center; margin-top: 0.4rem; color: #fff; font-weight: 650; }
  .dl :global(svg) { width: 1.1rem; height: 1.1rem; fill: currentColor; }

  .tools { display: flex; flex-wrap: wrap; gap: 0.5rem; align-items: center; }
  .days { display: flex; gap: 0.3rem; align-items: center; }
  .days select { min-width: 10.5rem; font-variant-numeric: tabular-nums; }
  .seg button { padding-inline: 0.8rem; font-size: 0.85rem; }
  .auto { display: inline-flex; gap: 0.35rem; align-items: center; color: var(--muted); }
  .dl-btn { margin-left: auto; border: 1px solid var(--rule-strong); border-radius: var(--radius); color: var(--text); }
  .dl-btn :global(svg) { fill: currentColor; }

  .timeline { position: relative; height: 2.4rem; border-bottom: 1px solid var(--rule-strong); margin: 0.2rem 0.4rem 0.9rem; }
  .mark {
    position: absolute; bottom: 0; width: 3px; height: 1.6rem; padding: 0; min-height: 0; border: none; border-radius: 1px;
    background: var(--accent); opacity: 0.55; transform: translateX(-1px);
  }
  .mark.on { opacity: 1; height: 2.2rem; background: var(--danger); }
  .tick { position: absolute; top: 100%; transform: translateX(-50%); font-size: 0.68rem; color: var(--muted); font-variant-numeric: tabular-nums; }

  .count { margin: 0; }
  .clips { list-style: none; margin: 0; padding: 0; display: grid; gap: 0.4rem; grid-template-columns: repeat(auto-fill, minmax(7.5rem, 1fr)); max-height: 22rem; overflow-y: auto; }
  .clip { position: relative; display: block; width: 100%; padding: 0; aspect-ratio: 16 / 9; border: 2px solid transparent; border-radius: 3px; overflow: hidden; background: var(--sunk); }
  .clip.on { border-color: var(--accent); }
  .clip img { display: block; width: 100%; height: 100%; object-fit: cover; }
  .time {
    position: absolute; left: 0.25rem; bottom: 0.25rem; background: rgb(0 0 0 / 0.6); color: #fff;
    border-radius: 3px; padding: 0.05rem 0.35rem; font-size: 0.72rem; font-weight: 650;
  }
</style>
