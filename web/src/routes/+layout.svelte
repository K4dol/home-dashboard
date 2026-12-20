<script>
  import '../app.css';
  import { onNavigate } from '$app/navigation';
  import { page } from '$app/state';
  import { logout } from '$lib/api.js';
  import Chapter from '$lib/Chapter.svelte';
  import { connect, disconnect, link } from '$lib/ha.svelte.js';
  import Login from '$lib/Login.svelte';
  import { allowedAreas, areaOf, pageAllowed, pageLabel, pageOf } from '$lib/pages.js';
  import { conf, loadConfig } from '$lib/config.svelte.js';
  import { lang, setDefaultLanguage, t } from '$lib/i18n.svelte.js';
  import { registerWorker } from '$lib/push.js';
  import { fmtClock } from '$lib/format.js';
  import { loadBrand, redeemGuestLink, refreshSession, session } from '$lib/session.svelte.js';
  import { initTheme, paintStatusBar, theme, toggleTheme } from '$lib/theme.svelte.js';
  import ArrangeButton from '$lib/ui/ArrangeButton.svelte';
  import Toasts from '$lib/ui/Toasts.svelte';

  let { children } = $props();

  // Nur Bereiche und Seiten, die der Benutzer sehen darf; Einstellungen hat jeder
  const visible = $derived(session.perms ? allowedAreas(session.perms) : []);
  const tabs = $derived(visible.filter((a) => !a.hidden));
  const area = $derived(areaOf(page.url.pathname));
  const areaPages = $derived(visible.find((a) => a.id === area.id)?.pages ?? []);
  const current = $derived(pageOf(page.url.pathname));
  const title = $derived(current ? pageLabel(current, 'title') : t(area.label));
  const brand = $derived(conf.general.title || 'Home');
  const isHome = $derived(page.url.pathname === '/');
  // Direkt aufgerufene Seite ohne Recht: Hinweis statt Inhalt
  const here = $derived(pageOf(page.url.pathname));
  const blocked = $derived(!!(here && session.perms && !pageAllowed(session.perms, here)));
  const fallback = $derived(tabs[0]?.pages[0] ?? null);

  let retrying = $state(false);

  async function retry() {
    retrying = true;
    await refreshSession();
    retrying = false;
  }

  $effect(() => {
    // Über den QR-Code gekommen: erst als Gast anmelden, dann wie sonst die Session laden
    loadBrand();
    redeemGuestLink().then(refreshSession);
    return initTheme();
  });

  // Zustands-Stream und Konfiguration nur mit Login
  $effect(() => {
    if (session.user) {
      connect();
      loadConfig()
        .then(() => setDefaultLanguage(conf.general.language))
        .catch(() => {});
    } else disconnect();
  });

  $effect(() => {
    document.documentElement.lang = lang.code;
  });

  // Service Worker für Meldungen (Web-Push); ohne HTTPS gibt es ihn nicht
  $effect(() => {
    if (session.user) registerWorker().catch(() => {});
  });

  // Kapitelfarbe für die ganze Seite (auch Dialoge, Auswahl, Statusleiste)
  $effect(() => {
    document.documentElement.dataset.area = area.id;
    paintStatusBar();
  });

  // Bereichswechsel: die neue Farbe schiebt sich aus der Richtung des Ziel-Bereichs herein;
  // innerhalb eines Bereichs blendet nur der Inhalt über
  const order = ['zuhause', 'raeume', 'energie', 'kamera', 'geraete', 'netzwerk', 'technik'];
  onNavigate((navigation) => {
    if (!document.startViewTransition || !navigation.to) return;
    const from = order.indexOf(areaOf(navigation.from?.url.pathname ?? '/').id);
    const to = areaOf(navigation.to.url.pathname);
    const root = document.documentElement;
    root.dataset.dir = to.id === order[from] ? 'same' : order.indexOf(to.id) > from ? 'right' : 'left';
    return new Promise((resolve) => {
      document.startViewTransition(async () => {
        resolve();
        await navigation.complete;
        root.dataset.area = to.id;
        paintStatusBar();
      });
    });
  });

  async function doLogout() {
    await logout();
    session.user = null;
  }

  const status = $derived(
    !link.socket ? { tone: 'wait', text: t('Verbinde'), title: t('Verbindung zum Server wird aufgebaut') }
      : conf.demo ? { tone: 'live', text: t('Demo'), title: t('Ausgedachte Werte, kein Home Assistant') }
      : !link.ha ? { tone: 'down', text: t('HA getrennt'), title: t('Home Assistant ist nicht erreichbar') }
      : { tone: 'live', text: 'Live', title: t('Zustände kommen live von Home Assistant') }
  );
</script>

<svelte:head><title>{isHome ? brand : `${title} · ${brand}`}</title></svelte:head>

{#snippet themeButton()}
  <button class="icon" onclick={toggleTheme} aria-label={theme.dark ? t('Helles Design') : t('Dunkles Design')} title={theme.dark ? t('Helles Design') : t('Dunkles Design')}>
    <svg viewBox="0 0 24 24" aria-hidden="true">
      {#if theme.dark}
        <path d="M12 16a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" />
      {:else}
        <path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z" />
      {/if}
    </svg>
  </button>
{/snippet}

{#snippet badges()}
  <span class="stamp {status.tone}" role="status" title={status.title}>{status.text}</span>
  {#if session.guestUntil}<span class="stamp view guest" title={t('Gast-Anmeldung gilt bis {time}', { time: fmtClock(session.guestUntil) })}>{t('Gast')}</span>{/if}
  {#if !session.perms.control}<span class="stamp view" title={t('Dieses Konto darf nichts schalten')}>{t('Nur ansehen')}</span>{/if}
{/snippet}

{#if !session.checked}
  <div class="splash" aria-busy="true"><span class="wordmark">{brand}</span></div>
{:else if session.error}
  <main class="offline">
    <div class="card" role="alert">
      <span class="wordmark">{brand}</span>
      <h1>{t('Server nicht erreichbar')}</h1>
      <p>{session.error}</p>
      <button class="primary" onclick={retry} disabled={retrying}>
        {retrying ? t('Verbinde …') : t('Erneut versuchen')}
      </button>
    </div>
  </main>
{:else if !session.user}
  <Login onsuccess={refreshSession} notice={session.notice} />
{:else}
  <div class="shell">
    <aside class="rail" aria-label={t('Bereiche')}>
      <a class="brand" href="/"><span class="wordmark">{brand}</span></a>
      <div class="rail-badges">{@render badges()}</div>
      <nav>
        {#each tabs as a (a.id)}
          {@const on = a.id === area.id}
          <a class="chapter-link" class:on href={a.pages[0].href} style="--c: var(--{a.id})" aria-current={on && page.url.pathname === a.pages[0].href ? 'page' : undefined}>
            <i aria-hidden="true"></i>{t(a.label)}
          </a>
          {#if on && a.pages.length > 1}
            <div class="sub">
              {#each a.pages as p (p.href)}
                <a href={p.href} aria-current={page.url.pathname === p.href ? 'page' : undefined}>{pageLabel(p, 'title')}</a>
              {/each}
            </div>
          {/if}
        {/each}
      </nav>
      <div class="rail-foot">
        <a class="chapter-link" class:on={area.id === 'technik'} href="/settings/" style="--c: var(--technik-ink)">
          <i aria-hidden="true"></i>{t('Einstellungen')}
        </a>
        <div class="row">
          {@render themeButton()}
          <button class="quiet" onclick={doLogout}>{t('Abmelden')}</button>
        </div>
      </div>
    </aside>

    <div class="page">
      <header class="topbar">
        <a class="brand" href="/"><span class="wordmark">{brand}</span></a>
        {@render badges()}
        <span class="spacer"></span>
        {@render themeButton()}
        <a class="icon" href="/settings/" aria-label={t('Einstellungen')} aria-current={area.id === 'technik' ? 'page' : undefined}>
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6z" /><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z" /></svg>
        </a>
      </header>

      {#if link.loaded && !link.ha && !conf.demo}
        <div class="banner" role="alert">
          {t('Home Assistant ist gerade nicht erreichbar. Angezeigt wird der letzte Stand; Schalten geht erst wieder nach der Verbindung.')}
        </div>
      {/if}

      <main>
        {#if blocked}
          <Chapter title={pageLabel(here, 'title')} />
          <div class="card denied" role="alert">
            <h2>{conf.loaded && here.key && !conf.pages.includes(here.key) && here.key !== 'overview' ? t('Nicht eingerichtet') : t('Keine Berechtigung')}</h2>
            <p class="muted">
              {#if conf.loaded && here.key && !conf.pages.includes(here.key) && here.key !== 'overview'}
                {t('Die Seite {page} ist ausgeschaltet. Administratoren schalten sie unter Einstellungen → Einrichtung ein.', { page: pageLabel(here) })}
              {:else}
                {t('Die Seite {page} ist für dein Konto nicht freigegeben. Rechte vergibt ein Administrator unter Einstellungen.', { page: pageLabel(here) })}
              {/if}
            </p>
            {#if fallback}<a href={fallback.href}>{t('Weiter zu {page}', { page: pageLabel(fallback, 'title') })}</a>{/if}
          </div>
        {:else}
          {#if !isHome}
            <Chapter {title} pages={areaPages}>
              {#snippet aside()}<ArrangeButton />{/snippet}
            </Chapter>
          {/if}
          {#if link.loaded && conf.loaded}
            {@render children()}
          {:else}
            <p class="empty">{t('Lade Zustände …')}</p>
          {/if}
        {/if}
        {#if area.id === 'technik'}
          <p class="signout"><button class="textlink" onclick={doLogout}>{t('Abmelden')}</button> <span class="muted">{session.guestUntil ? t('als Gast, bis {time}', { time: fmtClock(session.guestUntil) }) : t('als {user}', { user: session.user })}</span></p>
        {/if}
      </main>
    </div>

    <nav class="tabs" aria-label={t('Bereiche')} style="--n: {tabs.length}">
      {#each tabs as a (a.id)}
        <a href={a.pages[0].href} style="--c: var(--{a.id}); --ci: var(--{a.id}-ink)" aria-current={a.id === area.id ? 'page' : undefined}>
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d={a.icon} /></svg>
          <span>{t(a.label)}</span>
        </a>
      {/each}
    </nav>
  </div>
  <Toasts />
{/if}

<style>
  .wordmark { font-weight: 800; font-stretch: 75%; font-size: 1.2rem; letter-spacing: 0.01em; text-transform: uppercase; }
  .splash { min-height: 100dvh; display: grid; place-items: center; background: var(--chapter); color: var(--on-chapter); }
  .splash .wordmark { font-size: 1.6rem; animation: breathe 1.4s ease-in-out infinite alternate; }
  @keyframes breathe { from { opacity: 0.55; } }

  .offline { min-height: 100dvh; display: grid; place-items: center; padding: 1rem; }
  .offline .card { width: min(380px, 100%); display: grid; gap: 0.8rem; border-top: 4px solid var(--chapter); }
  .offline :is(h1, p) { margin: 0; }
  .offline h1 { font-size: 1.4rem; }

  /* Verbindungsstempel: Live, Verbinde, HA getrennt – Form und Wort, nicht nur Farbe */
  .stamp {
    display: inline-flex;
    align-items: center;
    gap: 0.4em;
    font-size: 0.68rem;
    font-weight: 750;
    font-stretch: 80%;
    letter-spacing: 0.12em;
    text-transform: uppercase;
    padding: 0.18rem 0.45rem 0.14rem;
    border-radius: 2px;
    border: 1.5px solid currentColor;
    line-height: 1.2;
    align-self: center;
    flex: none;
    white-space: nowrap;
  }
  .stamp::before { content: ''; width: 0.5em; height: 0.5em; border-radius: 50%; background: currentColor; }
  .stamp.live::before { animation: beat 2.4s ease-in-out infinite; }
  .stamp.wait::before { border-radius: 1px; transform: rotate(45deg); animation: beat 0.9s ease-in-out infinite alternate; }
  .stamp.down { background: var(--danger); border-color: var(--danger); color: #fff; }
  .stamp.down::before { border-radius: 1px; }
  .stamp.view::before { display: none; }
  @keyframes beat { 50% { opacity: 0.35; } }

  .icon {
    display: inline-grid;
    place-items: center;
    width: 2.75rem;
    height: 2.75rem;
    min-height: 0;
    padding: 0;
    border: 0;
    border-radius: 50%;
    background: none;
    color: inherit;
  }
  .icon svg { width: 1.3rem; height: 1.3rem; fill: none; stroke: currentColor; stroke-width: 1.7; stroke-linecap: round; stroke-linejoin: round; }
  @media (hover: hover) { .icon:hover:not(:disabled) { background: color-mix(in srgb, currentColor 14%, transparent); } }
  .icon:focus-visible { outline: 2px solid currentColor; outline-offset: -2px; }

  .banner {
    background: var(--loss-bg);
    color: var(--text);
    border-bottom: 1px solid var(--loss);
    padding: 0.6rem 1rem;
    font-size: 0.9rem;
    text-align: center;
  }
  .denied { max-width: 32rem; }
  .denied h2 { margin-bottom: 0.4rem; }

  .signout { margin: 2rem 0 0; padding-top: 1rem; border-top: 1px solid var(--rule); font-size: 0.9rem; }
  .textlink { padding: 0; min-height: 0; border: 0; background: none; color: var(--accent); font-weight: 650; text-decoration: underline; text-underline-offset: 0.18em; }
  .textlink:active:not(:disabled) { transform: none; }

  /* ---------- Handy und Tablet: Kopfzeile in Kapitelfarbe, Bereiche unten ---------- */
  .rail { display: none; }

  .topbar {
    view-transition-name: chapterbar;
    position: sticky;
    top: 0;
    z-index: 20;
    display: flex;
    align-items: center;
    gap: 0.5rem;
    min-height: calc(3.25rem + env(safe-area-inset-top));
    padding: env(safe-area-inset-top) max(0.5rem, env(safe-area-inset-right)) 0 max(1rem, env(safe-area-inset-left));
    background: var(--chapter);
    color: var(--on-chapter);
  }
  .topbar .brand { color: inherit; text-decoration: none; margin-right: 0.15rem; }
  .topbar .stamp:not(.down) { color: var(--on-chapter); }
  .topbar .stamp.down { background: #fff; border-color: #fff; color: #b3171b; }
  .spacer { flex: 1; }

  main {
    view-transition-name: content;
    max-width: 1280px;
    margin: 0 auto;
    padding: 0 1rem calc(5.25rem + env(safe-area-inset-bottom));
  }

  .tabs {
    view-transition-name: tabs;
    position: fixed;
    inset: auto 0 0;
    z-index: 20;
    display: grid;
    grid-template-columns: repeat(var(--n, 5), minmax(0, 1fr));
    padding: 0 env(safe-area-inset-right) env(safe-area-inset-bottom) env(safe-area-inset-left);
    background: var(--surface);
    border-top: 1px solid var(--rule);
  }
  .tabs a {
    position: relative;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    gap: 0.2rem;
    min-height: 3.6rem;
    padding: 0.45rem 0.15rem 0.4rem;
    color: var(--muted);
    font-size: 0.72rem;
    font-weight: 560;
    font-stretch: 90%;
    line-height: 1.1;
    text-decoration: none;
  }
  /* Kapitelindex: jede Farbe immer sichtbar als kleines Quadrat, das aktive wird zur Leiste */
  .tabs a::before {
    content: '';
    position: absolute;
    top: -1px;
    left: 50%;
    width: 62%;
    height: 3px;
    translate: -50% 0;
    scale: 0.14 1;
    background: var(--c);
    border-radius: 0 0 1px 1px;
    transition: scale 0.35s var(--ease-out);
  }
  .tabs svg { width: 1.45rem; height: 1.45rem; fill: none; stroke: currentColor; stroke-width: 1.7; stroke-linecap: round; stroke-linejoin: round; transition: transform 0.3s var(--ease-out); }
  .tabs a[aria-current='page'] { color: var(--ci); font-weight: 720; }
  .tabs a[aria-current='page']::before { scale: 1 1; }
  .tabs a[aria-current='page'] svg { transform: translateY(-1px); stroke-width: 2; }
  .tabs a:active { background: var(--sunk); }
  .tabs a:focus-visible { outline: 2px solid var(--ci); outline-offset: -3px; }

  /* Sehr schmal: „Nur ansehen“ weicht, damit Marke und Knöpfe in eine Zeile passen */
  @media (max-width: 380px) {
    .topbar .stamp.view:not(.guest) { display: none; }
  }

  /* Handy quer: wenig Höhe – Kopfzeile scrollt mit */
  @media (max-height: 500px) {
    .topbar { position: static; }
  }

  /* ---------- Desktop: Kapitel-Index links, keine untere Leiste ---------- */
  @media (min-width: 1024px) {
    .shell { display: grid; grid-template-columns: 15rem minmax(0, 1fr); min-height: 100dvh; }
    .topbar, .tabs { display: none; }
    main { padding: 0 2rem 4rem; }
    .page { padding-top: 1.5rem; }
    .banner { margin: 0 2rem 1rem; border: 1px solid var(--loss); border-radius: var(--radius); }

    .rail {
      display: flex;
      flex-direction: column;
      gap: 1rem;
      position: sticky;
      top: 0;
      height: 100dvh;
      padding: 1.5rem 1rem 1.25rem;
      border-right: 1px solid var(--rule);
      background: var(--surface);
      overflow-y: auto;
    }
    .rail .brand { display: flex; align-items: center; gap: 0.6rem; padding: 0 0.6rem; color: var(--text); text-decoration: none; }
    .rail-badges { display: flex; flex-wrap: wrap; gap: 0.4rem; padding: 0 0.6rem; }
    .rail-badges .stamp.live { color: var(--gain); }
    .rail-badges .stamp.wait { color: var(--warn); }
    .rail-badges .stamp.view { color: var(--muted); }
    .rail nav { display: grid; gap: 0.15rem; margin-top: 0.25rem; }
    .chapter-link {
      display: flex;
      align-items: center;
      gap: 0.7rem;
      padding: 0.55rem 0.6rem;
      border-radius: var(--radius);
      color: var(--text);
      font-weight: 620;
      font-stretch: 92%;
      text-decoration: none;
      transition: background-color 0.2s, color 0.2s;
    }
    .chapter-link i { width: 0.7rem; height: 0.7rem; border-radius: 1px; background: var(--c); flex: none; transition: background-color 0.2s; }
    .chapter-link:hover { background: var(--sunk); }
    .chapter-link.on { background: var(--chapter); color: var(--on-chapter); }
    .chapter-link.on i { background: var(--on-chapter); }
    .sub { display: grid; margin: 0.2rem 0 0.5rem 1.4rem; border-left: 1px solid var(--rule); }
    .sub a { padding: 0.4rem 0.75rem; color: var(--muted); text-decoration: none; font-size: 0.9rem; border-radius: var(--radius); margin-left: 0.35rem; }
    .sub a:hover { color: var(--text); background: var(--sunk); }
    .sub a[aria-current='page'] { color: var(--text); background: var(--sunk); font-weight: 680; }
    .rail-foot { margin-top: auto; display: grid; gap: 0.5rem; }
    .rail-foot .row { display: flex; align-items: center; gap: 0.5rem; padding: 0 0.3rem; }
    .rail-foot .icon { color: var(--muted); }
    .quiet { background: none; border-color: var(--rule); color: var(--muted); font-weight: 560; }
  }
</style>
