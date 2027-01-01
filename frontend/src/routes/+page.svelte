<script lang="ts">
  import { t, locale } from 'svelte-i18n';
  import { goto } from '$app/navigation';
  import { authLoading, isAuthenticated } from '$lib/stores/auth';

  // Installed PWAs launch at /; wait for the root layout to restore cookies.
  $effect(() => {
    if (!$authLoading && $isAuthenticated) {
      goto('/chat', { replaceState: true });
    }
  });
</script>

{#if $authLoading || $isAuthenticated}
  <div class="flex items-center justify-center min-h-dvh" style="background: var(--quip-bg)">
    <p class="text-sm" style="color: var(--quip-text-muted)">{$t('common.loading')}</p>
  </div>
{:else}
  <div class="flex flex-col items-center justify-center min-h-dvh gap-5 p-8" style="background: var(--quip-bg)">
    <h1 class="font-headline text-5xl font-extrabold tracking-tight" style="color: var(--quip-text)">QUIP</h1>

    <p class="text-base text-center" style="color: var(--quip-text-dim)">{$t('home.subtitle')}</p>

    <div class="flex gap-3 mt-3">
      <a href="/auth/login" class="btn preset-filled-primary-500 px-8">{$t('auth.login')}</a>
      <a href="/auth/register" class="btn preset-outlined px-8">{$t('auth.register')}</a>
    </div>

    <div class="flex gap-2 mt-6">
      <button class="btn btn-sm preset-outlined" onclick={() => { $locale = 'en'; localStorage.setItem('locale', 'en'); }}>EN</button>
      <button class="btn btn-sm preset-outlined" onclick={() => { $locale = 'ru'; localStorage.setItem('locale', 'ru'); }}>RU</button>
    </div>
  </div>
{/if}
