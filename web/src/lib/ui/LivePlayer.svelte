<script>
  import { t } from '$lib/i18n.svelte.js';
  // Live-Bild per WebRTC (go2rtc) mit Ton, Objektivwahl und Gegensprechen. Klappt WebRTC nicht
  // (Port nicht frei, go2rtc aus), zeigt es das Bild über Home Assistant wie bisher.
  // Läuft nur, solange der Player sichtbar und der Tab im Vordergrund ist.
  import * as i from '$lib/icons.js';
  import { canTalk, talk, watch } from '$lib/live.js';
  import { session } from '$lib/session.svelte.js';
  import Camera from './Camera.svelte';
  import Icon from './Icon.svelte';

  /** streams: [{ id, label, entity }] – entity ist das Ersatzbild aus HA.
   *  controls: weitere Bedienung (Schwenken …), steht mit Sprechen im Klappfeld unter dem Bild */
  let { streams, talkStream = null, alt = t('Kamera live'), controls = null, controlsTitle = t('Bedienung') } = $props();

  const MAX_TALK_S = 120;
  const permitted = $derived(!!session.perms?.camera);
  const mayTalk = $derived(!!talkStream && !!session.perms?.control);

  let current = $state(0);
  const stream = $derived(streams[current] ?? streams[0]);

  let box = $state();
  let video = $state();
  let visible = $state(false);
  let foreground = $state(true);
  let phase = $state('idle'); // idle | connecting | connected | failed
  let reason = $state('');
  let attempt = $state(0);
  let muted = $state(true);

  $effect(() => {
    const io = new IntersectionObserver(([e]) => (visible = e.isIntersecting));
    io.observe(box);
    const vis = () => (foreground = document.visibilityState === 'visible');
    document.addEventListener('visibilitychange', vis);
    return () => {
      io.disconnect();
      document.removeEventListener('visibilitychange', vis);
    };
  });

  $effect(() => {
    if (!permitted || !visible || !foreground || !video) return;
    attempt;
    let retry;
    const stop = watch(stream.id, video, (s, why) => {
      if (s === 'closed') {
        // Dienst neu gestartet o. Ä.: still neu verbinden
        phase = 'connecting';
        retry = setTimeout(() => attempt++, 2000);
        return;
      }
      phase = s;
      reason = why ?? '';
    });
    return () => {
      clearTimeout(retry);
      stop();
      video.srcObject = null;
      phase = 'idle';
    };
  });

  function toggleSound() {
    muted = !muted;
    video.muted = muted;
    if (!muted) video.play().catch(() => {});
  }

  function fullscreen() {
    if (document.fullscreenElement) document.exitFullscreen();
    else if (box.requestFullscreen) box.requestFullscreen();
    // iPhone: nur das Video selbst kann Vollbild
    else video?.webkitEnterFullscreen?.();
  }

  // ---- Sprechen -----------------------------------------------------------------------------

  let talkPhase = $state(''); // '' | connecting | connected
  let talkError = $state('');
  let talkSeconds = $state(0);
  let stopTalk = null;
  let tick;

  async function toggleTalk() {
    if (stopTalk || talkPhase) return endTalk();
    talkError = '';
    talkPhase = 'connecting';
    try {
      const stop = await talk(talkStream, (s, why) => {
        if (s === 'connected') {
          talkPhase = 'connected';
          talkSeconds = 0;
          tick = setInterval(() => {
            if (++talkSeconds >= MAX_TALK_S) endTalk();
          }, 1000);
        } else if (s === 'failed' || s === 'closed') {
          if (s === 'failed') talkError = why || t('Sprechen hat nicht geklappt.');
          endTalk();
        }
      });
      // Während der Mikrofon-Abfrage schon wieder abgebrochen
      if (!talkPhase) stop();
      else stopTalk = stop;
    } catch (e) {
      talkPhase = '';
      talkError = e?.name === 'NotAllowedError'
        ? t('Mikrofon nicht erlaubt – in den Browser-Einstellungen für diese Seite freigeben.')
        : t('Kein Mikrofon gefunden.');
    }
  }

  function endTalk() {
    clearInterval(tick);
    stopTalk?.();
    stopTalk = null;
    talkPhase = '';
  }

  // Seite verlassen oder in den Hintergrund: Mikrofon sofort zu
  $effect(() => {
    if (!foreground) endTalk();
  });
  $effect(() => endTalk);

  // Klappfeld zu: Mikrofon auch zu, sonst spräche man ohne sichtbaren Knopf weiter
  let open = $state(false);
  $effect(() => {
    if (!open) endTalk();
  });

  const clock = (s) => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
</script>

<div class="player">
  <div class="stage" bind:this={box}>
    {#if !permitted}
      <div class="ph muted small">{t('Kamerabilder nicht freigegeben')}</div>
    {:else if phase === 'failed'}
      <Camera entity={stream.entity} live allowLive={false} {alt} />
      <div class="note">
        <span>{t('{a} Bild über Home Assistant.', { a: reason || t('Live-Bild nicht erreichbar.') })}</span>
        <button onclick={() => attempt++}>{t('Nochmal')}</button>
      </div>
    {/if}
    <!-- svelte-ignore a11y_media_has_caption -->
    <video bind:this={video} class:hidden={phase === 'failed' || !permitted} autoplay playsinline muted aria-label={alt}></video>

    {#if permitted && phase !== 'failed'}
      <span class="state" class:live={phase === 'connected'} role="status">
        {phase === 'connected' ? 'Live' : t('Verbinde …')}
      </span>
      {#if talkPhase === 'connected'}<span class="onair" role="status">{t('Du sprichst · {a}', { a: clock(talkSeconds) })}</span>{/if}
      <div class="bar">
        {#if streams.length > 1}
          <div class="seg lens" role="group" aria-label={t('Objektiv')}>
            {#each streams as s, n (s.id)}
              <button aria-pressed={n === current} onclick={() => (current = n)}>{s.label}</button>
            {/each}
          </div>
        {/if}
        <span class="grow"></span>
        <button class="icon-btn" onclick={toggleSound} aria-pressed={!muted} aria-label={muted ? t('Ton an') : t('Ton aus')} title={muted ? t('Ton an') : t('Ton aus')}>
          <Icon path={muted ? i.mdiVolumeOff : i.mdiVolumeHigh} />
        </button>
        <button class="icon-btn" onclick={fullscreen} aria-label={t('Vollbild')} title={t('Vollbild')}><Icon path={i.mdiFullscreen} /></button>
      </div>
    {/if}
  </div>

  {#if permitted && (mayTalk || controls)}
    <details class="more" bind:open>
      <summary>{controlsTitle}</summary>
      <div class="more-body">
        {#if mayTalk}
          <div class="talk-row">
            <button
              class="talk"
              class:on={talkPhase === 'connected'}
              onclick={toggleTalk}
              disabled={!canTalk()}
              aria-pressed={!!talkPhase}
            >
              <Icon path={i.mdiMicrophone} />
              {talkPhase === 'connected' ? t('Sprechen beenden') : talkPhase === 'connecting' ? t('Verbinde …') : t('Sprechen')}
            </button>
            <p class="hint small muted" role="status">
              {#if talkError}<span class="problem">{talkError}</span>
              {:else if !canTalk()}{t('Sprechen geht nur über HTTPS.')}
              {:else if talkPhase === 'connected'}{t('Die Kamera spielt dein Mikrofon ab. Endet nach {a} Minuten von selbst.', { a: MAX_TALK_S / 60 })}
              {:else}{t('Einmal tippen, sprechen, nochmal tippen zum Beenden.')}{/if}
            </p>
          </div>
        {/if}
        {@render controls?.()}
      </div>
    </details>
  {/if}
</div>

<style>
  .player { display: grid; gap: 0.6rem; }
  .stage { position: relative; aspect-ratio: 16 / 9; background: #0d0c0a; border-radius: 3px; overflow: hidden; }
  .stage:fullscreen { aspect-ratio: auto; border-radius: 0; }
  video { display: block; width: 100%; height: 100%; object-fit: contain; }
  video.hidden { display: none; }
  .ph { display: grid; place-items: center; height: 100%; }

  .state, .onair, .note {
    position: absolute; border-radius: 3px; font-size: 0.75rem; font-weight: 650;
    background: rgb(0 0 0 / 0.55); color: #fff; padding: 0.25rem 0.6rem;
  }
  .state { top: 0.5rem; left: 0.5rem; display: inline-flex; align-items: center; gap: 0.35rem; }
  .state.live::before { content: ''; width: 0.5rem; height: 0.5rem; border-radius: 50%; background: #ff4d4f; }
  .onair { top: 0.5rem; right: 0.5rem; background: var(--danger); font-variant-numeric: tabular-nums; }
  .note { top: 0.5rem; left: 0.5rem; right: 0.5rem; display: flex; gap: 0.6rem; align-items: center; justify-content: space-between; }
  .note button { min-height: 0; padding: 0.15rem 0.6rem; font-size: 0.75rem; }

  /* Bedienleiste auf dem Bild: halbtransparent, damit das Bild Hauptsache bleibt */
  .bar { position: absolute; left: 0; right: 0; bottom: 0; display: flex; align-items: center; gap: 0.4rem; padding: 0.5rem; }
  .grow { flex: 1; }
  .bar .icon-btn, .bar .seg button { background: rgb(0 0 0 / 0.55); color: #fff; border-color: transparent; }
  .bar .seg { border-color: rgb(255 255 255 / 0.25); }
  .bar .seg button { min-height: 2.2rem; padding-inline: 0.75rem; font-size: 0.8rem; }
  .bar .seg button + button { border-left-color: rgb(255 255 255 / 0.25); }
  .bar .seg button[aria-pressed='true'] { background: var(--chapter); color: var(--on-chapter); }

  .more { border-top: 1px solid var(--border); }
  .more summary { padding: 0.55rem 0; font-weight: 600; }
  .more-body { display: grid; gap: 0.9rem; padding: 0.2rem 0 0.4rem; }
  .talk-row { display: grid; grid-template-columns: auto 1fr; gap: 0.4rem 0.9rem; align-items: center; }
  .talk {
    display: inline-flex; align-items: center; gap: 0.5rem; min-height: 3rem; padding-inline: 1.3rem;
    background: var(--chapter); border-color: var(--chapter); color: var(--on-chapter); font-size: 1rem;
  }
  .talk :global(svg) { width: 1.3rem; height: 1.3rem; }
  .talk.on { background: var(--danger); border-color: var(--danger); color: var(--on-danger); animation: onair 1.6s ease-in-out infinite; }
  @keyframes onair { 50% { box-shadow: 0 0 0 0.35rem rgb(187 36 39 / 0.25); } }
  @media (prefers-reduced-motion: reduce) { .talk.on { animation: none; } }
  .hint { margin: 0; }
  @media (max-width: 599px) {
    .talk-row { grid-template-columns: 1fr; }
    .talk { justify-content: center; width: 100%; }
  }
</style>
