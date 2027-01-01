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
  <div class="flex items-center justify-center min-h-dvh">
    <p class="opacity-50">{$t('common.loading')}</p>
  </div>
{:else}
<div class="flex flex-col items-center justify-center min-h-dvh gap-6 p-8 ambient-glow">
  <div class="text-center">
    <h1 class="text-6xl font-black tracking-widest">QUIP</h1>
  </div>

  <p class="text-lg opacity-70">{$t('home.subtitle')}</p>

  <div class="flex gap-3 mt-4">
    <a href="/auth/login" class="btn preset-filled-primary-500 px-8">{$t('auth.login')}</a>
    <a href="/auth/register" class="btn preset-filled px-8">{$t('auth.register')}</a>
  </div>

  <div class="flex gap-2 mt-8 opacity-50">
    <button class="btn btn-sm preset-outlined" onclick={() => { $locale = 'en'; localStorage.setItem('locale', 'en'); }}>EN</button>
    <button class="btn btn-sm preset-outlined" onclick={() => { $locale = 'ru'; localStorage.setItem('locale', 'ru'); }}>RU</button>
  </div>
</div>
{/if}
