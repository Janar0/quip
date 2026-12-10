<script lang="ts">
  import { t } from 'svelte-i18n';
  import { onMount } from 'svelte';
  import { goto } from '$app/navigation';
  import { login } from '$lib/api/auth';
  import { tryRefresh } from '$lib/api/client';
  import { safeNext } from '$lib/api/rakazo';
  import { fly } from 'svelte/transition';
  import { D3, easeOut } from '$lib/motion';

  let email = $state('');
  let password = $state('');
  let error = $state('');
  let loading = $state(false);

  const authQuery = typeof window !== 'undefined' ? new URLSearchParams(window.location.search) : null;
  const telegramError = authQuery?.get('telegram_error');
  const telegramLink = authQuery?.get('telegram_link');
  const next = safeNext(authQuery?.get('next'), typeof window !== 'undefined' ? window.location.origin : '');

  onMount(async () => {
    if (!next) return;
    // An expired access cookie with a live refresh cookie needs no password.
    if (await tryRefresh()) {
      window.location.replace(next);
    } else if (window.self !== window.top) {
      // Embedded in Quip: log in on the whole page, then come back to Rakazo.
      try {
        window.top?.location.assign('/auth/login?next=%2Frakazo');
      } catch {
        // Framed by another site: stay put.
      }
    }
  });

  async function handleSubmit(e: Event) {
    e.preventDefault();
    error = '';
    loading = true;
    try {
      const result = await login({ email, password });

      if (result.ok) {
        if (telegramLink) {
          window.location.assign(`/api/auth/telegram/claim?token=${encodeURIComponent(telegramLink)}`);
        } else if (next) {
          window.location.assign(next);
        } else {
          goto('/chat');
        }
      } else {
        error = result.error ?? 'Login failed';
      }
    } catch {
      error = $t('error.connection');
    } finally {
      loading = false;
    }
  }
</script>

<div class="flex items-center justify-center min-h-dvh p-4">
  <div class="card p-8 w-full max-w-md space-y-6" in:fly={{ y: 20, duration: D3, easing: easeOut }}>
    <h1 class="text-2xl font-bold text-center">{$t('auth.login')}</h1>

    {#if error}
      <aside class="alert preset-filled-error-500">
        <p>{error}</p>
      </aside>
    {/if}

    <form onsubmit={handleSubmit} class="space-y-4">
      <label class="label">
        <span>{$t('auth.email')}</span>
        <input type="email" class="input" bind:value={email} autocomplete="email" required />
      </label>

      <label class="label">
        <span>{$t('auth.password')}</span>
        <input type="password" class="input" bind:value={password} autocomplete="current-password" required />
      </label>

      <button type="submit" class="btn preset-filled-primary-500 w-full" disabled={loading}>
        {loading ? $t('common.loading') : $t('auth.login')}
      </button>
    </form>

    <div class="relative flex items-center gap-3 text-xs opacity-50">
      <span class="h-px flex-1 bg-current"></span>
      <span>{$t('auth.telegram')}</span>
      <span class="h-px flex-1 bg-current"></span>
    </div>

    {#if telegramError === 'not_linked'}
      <p class="text-xs opacity-70">{$t('auth.telegramNotLinked')}</p>
    {:else if telegramError}
      <p class="text-xs opacity-70">{$t('auth.telegramFailed')}</p>
    {/if}

    <a href="/api/auth/telegram/login" class="btn preset-outlined w-full text-center">{$t('auth.telegramLogin')}</a>

    <p class="text-center text-sm opacity-70">
      {$t('auth.noAccount')}
      <a href={telegramLink ? `/auth/register?telegram_link=${encodeURIComponent(telegramLink)}` : '/auth/register'} class="anchor">{$t('auth.register')}</a>
    </p>
  </div>
</div>
