<script>
  import { t, tMsg } from '$lib/i18n.svelte.js';
  import { brand } from '$lib/session.svelte.js';
  import { ApiError, login, Unauthorized } from '$lib/api.js';

  // notice: Hinweis von außen, z. B. ein abgelaufener Gast-Code
  let { onsuccess, notice = '' } = $props();
  let username = $state('');
  let password = $state('');
  let error = $state('');
  let busy = $state(false);

  async function submit(e) {
    e.preventDefault();
    busy = true;
    error = '';
    try {
      await login(username, password);
      password = '';
      onsuccess();
    } catch (err) {
      if (err instanceof Unauthorized) error = t('Benutzer oder Passwort falsch.');
      else if (err instanceof ApiError && err.status === 429) error = t('Zu viele Versuche – bitte eine Minute warten.');
      else error = err.message;
    } finally {
      busy = false;
    }
  }
</script>

<main class="login">
  <form class="card" onsubmit={submit}>
    <h1>{brand.title || t('Zuhause')}</h1>
    {#if notice}
      <p class="notice" role="alert">{notice}</p>
    {/if}
    <label>
      <span class="label">{t('Benutzer')}</span>
      <input bind:value={username} autocomplete="username" required />
    </label>
    <label>
      <span class="label">{t('Passwort')}</span>
      <input type="password" bind:value={password} autocomplete="current-password" required />
    </label>
    {#if error}<p class="error" role="alert">{error}</p>{/if}
    <button class="primary" disabled={busy}>{busy ? t('Anmelden …') : t('Anmelden')}</button>
  </form>
</main>

<style>
  .login { min-height: 100dvh; display: grid; place-items: center; padding: 1rem; }
  form { width: min(360px, 100%); display: grid; gap: 0.9rem; }
  label { display: grid; gap: 0.3rem; }
  .error { color: var(--red); margin: 0; }
  .notice { margin: 0; padding: 0.6rem 0.75rem; border-left: 3px solid var(--warn); background: var(--warn-bg); }
</style>
