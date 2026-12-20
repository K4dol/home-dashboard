<script>
  import { t } from '$lib/i18n.svelte.js';
  import {
    changeOwnPassword, createUser, deleteUser, listUsers, resetPassword, Unauthorized, updateUser
  } from '$lib/api.js';
  import { fmtDateTime } from '$lib/format.js';
  import { masonry } from '$lib/masonry.js';
  import * as i from '$lib/icons.js';
  import { shownPages } from '$lib/pages.js';
  import { lang, setLanguage } from '$lib/i18n.svelte.js';
  import Slot from '$lib/ui/Slot.svelte';
  import { refreshSession, session } from '$lib/session.svelte.js';
  import GuestAccess from '$lib/ui/GuestAccess.svelte';
  import Icon from '$lib/ui/Icon.svelte';
  import Notifications from '$lib/ui/Notifications.svelte';
  import NotifyHistory from '$lib/ui/NotifyHistory.svelte';
  import PermissionsForm from '$lib/ui/PermissionsForm.svelte';
  import Section from '$lib/ui/Section.svelte';
  import ServiceLog from '$lib/ui/ServiceLog.svelte';
  import { setTheme, theme } from '$lib/theme.svelte.js';

  const MIN = 10;
  const NAME = /^[A-Za-z0-9][A-Za-z0-9._-]{0,31}$/;
  const isAdmin = $derived(session.perms.admin);
  const isGuest = $derived(session.role === 'guest');

  /** API-Aufruf; abgelaufene Session → zurück zum Login, sonst Fehlertext */
  async function run(fn) {
    try {
      return { ok: await fn() };
    } catch (e) {
      if (e instanceof Unauthorized) session.user = null;
      return { error: e.message };
    }
  }

  function summary(u) {
    if (u.admin) return t('Administrator · alle Seiten');
    const pages = shownPages();
    const visible = pages.filter((p) => u.pages.includes(p.key) && (!['camera', 'babycam'].includes(p.key) || u.camera));
    const parts = [u.control ? t('Schalten') : t('Nur ansehen')];
    if (u.camera) parts.push(t('Kamera'));
    parts.push(visible.length === pages.length ? t('alle Seiten') : t('{length} von {a} Seiten', { length: visible.length, a: pages.length }));
    return parts.join(' · ');
  }

  const permsOf = (u) => ({ admin: u.admin, control: u.control, camera: u.camera, pages: [...u.pages] });

  // ---- Eigenes Passwort -------------------------------------------------------------------

  let own = $state({ current: '', password: '', repeat: '', busy: false, error: '', done: false });

  async function saveOwn(e) {
    e.preventDefault();
    own.error = '';
    own.done = false;
    if (own.password.length < MIN) return (own.error = t('Das neue Passwort braucht mindestens {MIN} Zeichen.', { MIN }));
    if (own.password !== own.repeat) return (own.error = t('Die Wiederholung stimmt nicht überein.'));
    own.busy = true;
    const r = await run(() => changeOwnPassword(own.current, own.password));
    own.busy = false;
    if (r.error) return (own.error = r.error);
    own = { current: '', password: '', repeat: '', busy: false, error: '', done: true };
  }

  // ---- Benutzerliste (Administratoren) ----------------------------------------------------

  let users = $state([]);
  let listError = $state('');
  let loaded = $state(false);

  async function reload() {
    const r = await run(listUsers);
    if (r.error) listError = r.error;
    else users = r.ok;
    loaded = true;
  }

  $effect(() => {
    if (isAdmin) reload();
  });

  /** Offener Editor: Name eines Benutzers oder '+' für einen neuen */
  let open = $state(null);
  let edit = $state(null);

  function startEdit(u) {
    open = u.name;
    edit = { perms: permsOf(u), password: '', busy: false, error: '', note: '', confirmDelete: false };
  }

  function startNew() {
    open = '+';
    edit = {
      name: '', password: '', busy: false, error: '', note: '',
      perms: { admin: false, control: true, camera: false, pages: shownPages().filter((p) => !['camera', 'babycam'].includes(p.key)).map((p) => p.key) }
    };
  }

  function close() {
    open = null;
    edit = null;
  }

  async function busy(fn) {
    edit.busy = true;
    edit.error = '';
    edit.note = '';
    const r = await run(fn);
    if (edit) {
      edit.busy = false;
      if (r.error) edit.error = r.error;
    }
    return r;
  }

  async function saveNew(e) {
    e.preventDefault();
    edit.name = edit.name.trim();
    if (!NAME.test(edit.name)) return (edit.error = t('Name: Buchstaben, Ziffern, Punkt, Unter- oder Bindestrich, höchstens 32 Zeichen.'));
    if (edit.password.length < MIN) return (edit.error = t('Das Passwort braucht mindestens {MIN} Zeichen.', { MIN }));
    const r = await busy(() => createUser({ name: edit.name, password: edit.password, ...edit.perms }));
    if (r.error) return;
    users = [...users, r.ok].sort((a, b) => a.name.localeCompare(b.name, 'de-AT'));
    close();
  }

  async function savePerms(name) {
    const r = await busy(() => updateUser(name, edit.perms));
    if (r.error) return;
    users = users.map((u) => (u.name === name ? r.ok : u));
    if (name === session.user) await refreshSession();
    close();
  }

  async function setPassword(name) {
    if (edit.password.length < MIN) return (edit.error = t('Das Passwort braucht mindestens {MIN} Zeichen.', { MIN }));
    const r = await busy(() => resetPassword(name, edit.password));
    if (r.error) return;
    edit.password = '';
    edit.note = name === session.user
      ? t('Passwort gesetzt. Andere Geräte müssen sich neu anmelden.')
      : t('Passwort gesetzt. {name} muss sich überall neu anmelden.', { name });
  }

  async function remove(name) {
    // Löschen erst nach zweitem Tippen
    if (!edit.confirmDelete) {
      edit.confirmDelete = true;
      setTimeout(() => edit && (edit.confirmDelete = false), 4000);
      return;
    }
    const r = await busy(() => deleteUser(name));
    if (r.error) return;
    users = users.filter((u) => u.name !== name);
    close();
  }
</script>

<div class="columns" use:masonry>
  <Section icon={i.mdiPalette} title={t('Darstellung')}>
    <div class="ctl">
      <div class="wide">
        <div class="seg looks" role="group" aria-label={t('Hell oder dunkel')}>
          {#each [[null, t('Wie System')], ['light', t('Hell')], ['dark', t('Dunkel')]] as [value, text] (text)}
            <button aria-pressed={theme.choice === value} onclick={() => setTheme(value)}>{text}</button>
          {/each}
        </div>
        <p class="muted small hint">{t('Gilt nur auf diesem Gerät. „Wie System“ folgt der Einstellung des Handys oder Rechners.')}</p>
      </div>
    </div>
    <div class="ctl">
      <div class="wide">
        <div class="seg looks" role="group" aria-label={t('Sprache')}>
          {#each [['de', 'Deutsch'], ['en', 'English']] as [code, text] (code)}
            <button aria-pressed={lang.code === code} onclick={() => setLanguage(code)}>{text}</button>
          {/each}
        </div>
      </div>
    </div>
  </Section>

  {#if isGuest}
    <Section icon={i.mdiAccountClock} title={t('Gast')}>
      <div class="ctl">
        <span class="ico tone-accent"><Icon path={i.mdiAccountClock} /></span>
        <div>
          <div class="name">{t('Angemeldet als Gast')}</div>
          <div class="sub">{t('bis {a} · {b}', { a: fmtDateTime(session.guestUntil), b: summary(session.perms) })}</div>
        </div>
      </div>
      <p class="muted small hint">{t('Danach einfach den QR-Code nochmal scannen.')}</p>
    </Section>
  {:else}
    <Section icon={i.mdiAccount} title={t('Mein Konto')}>
      <div class="ctl">
        <span class="ico tone-{isAdmin ? 'purple' : 'accent'}"><Icon path={isAdmin ? i.mdiShieldAccount : i.mdiAccount} /></span>
        <div>
          <div class="name">{session.user}</div>
          <div class="sub">{summary(session.perms)}</div>
        </div>
      </div>

      <form class="form" onsubmit={saveOwn}>
        <h3 class="label">{t('Passwort ändern')}</h3>
        <!-- Benutzername für Passwort-Manager -->
        <input class="hidden" autocomplete="username" value={session.user} readonly tabindex="-1" aria-hidden="true" />
        <label>
          <span class="small muted">{t('Aktuelles Passwort')}</span>
          <input type="password" bind:value={own.current} autocomplete="current-password" required />
        </label>
        <label>
          <span class="small muted">{t('Neues Passwort (mind. {MIN} Zeichen)', { MIN })}</span>
          <input type="password" bind:value={own.password} autocomplete="new-password" required />
        </label>
        <label>
          <span class="small muted">{t('Wiederholen')}</span>
          <input type="password" bind:value={own.repeat} autocomplete="new-password" required />
        </label>
        {#if own.error}<p class="problem" role="alert">{own.error}</p>{/if}
        {#if own.done}<p class="ok" role="status">{t('Passwort geändert. Andere Geräte müssen sich neu anmelden.')}</p>{/if}
        <button class="primary" disabled={own.busy}>{own.busy ? t('Speichere …') : t('Passwort ändern')}</button>
      </form>
    </Section>

    <Section icon={i.mdiBellRing} title={t('Meldungen')}>
      <Notifications />
    </Section>

    <!-- Plugins can add their own sections here (e.g. paired watches) -->
    <Slot name="settings" />

    <Section icon={i.mdiHistory} title={t('Verlauf der Meldungen')}>
      <NotifyHistory />
    </Section>
  {/if}

  {#if isAdmin}
    <Section icon={i.mdiAccountMultiple} title={t('Benutzer')}>
      {#snippet actions()}
        {#if open !== '+'}
          <button class="add" onclick={startNew}><Icon path={i.mdiAccountPlus} /> {t('Neu')}</button>
        {/if}
      {/snippet}

      {#if open === '+'}
        <form class="editor" onsubmit={saveNew}>
          <h3 class="label">{t('Neuer Benutzer')}</h3>
          <label>
            <span class="small muted">{t('Name')}</span>
            <input bind:value={edit.name} autocomplete="off" autocapitalize="none" spellcheck="false" maxlength="32" required />
          </label>
          <label>
            <span class="small muted">{t('Passwort (mind. {MIN} Zeichen)', { MIN })}</span>
            <input type="password" bind:value={edit.password} autocomplete="new-password" required />
          </label>
          <PermissionsForm bind:value={edit.perms} />
          {#if edit.error}<p class="problem" role="alert">{edit.error}</p>{/if}
          <div class="buttons">
            <button type="button" onclick={close}>{t('Abbrechen')}</button>
            <button class="primary" disabled={edit.busy}>{edit.busy ? t('Lege an …') : t('Anlegen')}</button>
          </div>
        </form>
      {/if}

      {#if listError}
        <p class="problem" role="alert">{listError}</p>
      {:else if !loaded}
        <p class="empty">{t('Lade Benutzer …')}</p>
      {/if}

      {#each users as u (u.name)}
        {@const self = u.name === session.user}
        <div class="ctl">
          <span class="ico tone-{u.admin ? 'purple' : u.control ? 'accent' : 'off'}">
            <Icon path={u.admin ? i.mdiShieldAccount : u.control ? i.mdiAccount : i.mdiEyeOutline} />
          </span>
          <div>
            <div class="name">{u.name}{#if self} <span class="pill neutral">{t('du')}</span>{/if}</div>
            <div class="sub">{summary(u)}</div>
          </div>
          {#if open !== u.name}
            <button onclick={() => startEdit(u)} aria-label={t('{name} bearbeiten', { name: u.name })}>{t('Bearbeiten')}</button>
          {/if}
        </div>

        {#if open === u.name}
          <div class="editor">
            <PermissionsForm bind:value={edit.perms} lockAdmin={self} />
            <div class="buttons">
              <button type="button" onclick={close}>{t('Abbrechen')}</button>
              <button class="primary" disabled={edit.busy} onclick={() => savePerms(u.name)}>{t('Rechte speichern')}</button>
            </div>

            <form class="pw" onsubmit={(e) => (e.preventDefault(), setPassword(u.name))}>
              <h3 class="label"><Icon path={i.mdiKey} /> {t('Passwort neu setzen')}</h3>
              <input class="hidden" autocomplete="username" value={u.name} readonly tabindex="-1" aria-hidden="true" />
              <div class="row">
                <input type="password" bind:value={edit.password} autocomplete="new-password"
                  placeholder={t('Mind. {MIN} Zeichen', { MIN })} aria-label={t('Neues Passwort für {name}', { name: u.name })} />
                <button disabled={edit.busy || !edit.password}>{t('Setzen')}</button>
              </div>
            </form>

            {#if edit.error}<p class="problem" role="alert">{edit.error}</p>{/if}
            {#if edit.note}<p class="ok" role="status">{edit.note}</p>{/if}

            {#if !self}
              <div class="delete">
                <span class="small muted">{edit.confirmDelete ? t('Nochmal tippen zum Löschen') : t('Konto und alle Anmeldungen entfernen')}</span>
                <button class={edit.confirmDelete ? 'danger' : ''} disabled={edit.busy} onclick={() => remove(u.name)}>
                  <Icon path={i.mdiTrashCan} /> {edit.confirmDelete ? t('Wirklich löschen') : t('Löschen')}
                </button>
              </div>
            {/if}
          </div>
        {/if}
      {/each}
    </Section>

    <GuestAccess />

    <Section icon={i.mdiTuneVariant} title={t('Einrichtung')}>
      <p class="muted small hint">{t('Module ein- und ausschalten, Entitäten zuordnen, Räume anlegen.')}</p>
      <a class="button primary setup" href="/settings/setup/"><Icon path={i.mdiTuneVariant} /> {t('Einrichtung öffnen')}</a>
    </Section>
  {/if}
</div>

{#if isAdmin}
  <!-- Volle Breite, unter dem Raster -->
  <div class="full">
    <Section icon={i.mdiTextBoxSearchOutline} title={t('Protokoll')}>
      <ServiceLog />
    </Section>
  </div>
{/if}

<style>
  .form, .editor { display: grid; gap: 0.75rem; }
  .form { margin-top: 0.75rem; padding-top: 0.75rem; border-top: 1px solid var(--border); }
  .editor { padding: 0.75rem 0 1rem; border-top: 1px solid var(--border); }
  .editor + .ctl { border-top: 1px solid var(--border); }
  label { display: grid; gap: 0.25rem; }
  h3.label { margin: 0; display: flex; align-items: center; gap: 0.35rem; font-weight: 600; }
  h3 :global(svg) { width: 1rem; height: 1rem; }
  .hidden { position: absolute; width: 1px; height: 1px; opacity: 0; pointer-events: none; }
  .buttons { display: flex; justify-content: flex-end; gap: 0.5rem; flex-wrap: wrap; }
  .pw { display: grid; gap: 0.4rem; padding-top: 0.75rem; border-top: 1px solid var(--border); }
  .pw .row { flex-wrap: nowrap; }
  .pw input { flex: 1; min-width: 0; }
  .delete { display: flex; align-items: center; justify-content: space-between; gap: 0.75rem; padding-top: 0.75rem; border-top: 1px solid var(--border); }
  .add, .delete button { display: inline-flex; align-items: center; gap: 0.35rem; }
  .add :global(svg), .delete :global(svg) { width: 1.1rem; height: 1.1rem; }
  .ok { color: var(--green); margin: 0; }
  .problem { margin: 0; }
  .pill { font-size: 0.72rem; vertical-align: 0.1em; margin-left: 0.3rem; }
  .looks { display: flex; }
  .looks button { flex: 1; }
  .hint { margin: 0.5rem 0 0; }
  .full { margin-top: 0.75rem; }
  .setup { display: inline-flex; align-items: center; gap: 0.4rem; margin-top: 0.6rem; }
  .setup :global(svg) { width: 1.1rem; height: 1.1rem; }
</style>
