<script lang="ts">
  import { goto, onNavigate } from '$app/navigation';
  import { page } from '$app/state';
  import { onMount } from 'svelte';
  import { isAuthenticated, currentUser, authLoading } from '$lib/stores/auth';
  import { chatList } from '$lib/stores/chat';
  import { showSidebar, toggleSidebar } from '$lib/stores/ui';
  import { t } from 'svelte-i18n';
  import { toast } from 'svelte-sonner';
  import { logout } from '$lib/api/auth';
  import { loadChats, loadMoreChats, canLoadMoreChats, deleteChat, renameChat, togglePin, searchChats, fetchFeatures, enterNewChatView, type SearchResult } from '$lib/api/chats';
  import { fetchModels } from '$lib/stores/models';
  import { loadWidgetTemplates } from '$lib/stores/widgets';
  import { getTimeGroup } from '$lib/utils/time';
  import type { ChatInfo } from '$lib/stores/chat';
  import ConfirmDialog from '$lib/components/common/ConfirmDialog.svelte';
  import ShortcutsModal from '$lib/components/common/ShortcutsModal.svelte';
  import ThemeSwitcher from '$lib/components/common/ThemeSwitcher.svelte';
  import { fade, fly } from 'svelte/transition';
  import { flip } from 'svelte/animate';
  import { D1, D2, D3, easeOut } from '$lib/motion';
  import WorkspaceSwitcher from '$lib/components/workspaces/WorkspaceSwitcher.svelte';
  import { loadWorkspaces, selectedWorkspaceId } from '$lib/stores/workspaces';
  import { rokiEnabled, rokiPresence, refreshRokiPresence } from '$lib/api/roki';
  import { rakazoEntry, rakazoUrl } from '$lib/api/rakazo';
  import { theme } from '$lib/stores/theme';
  import { tryRefresh } from '$lib/api/client';

  let { children } = $props();
  let isAdmin = $derived($currentUser?.role === 'admin');

  // Search
  let searchQuery = $state('');
  let searchResults = $state<SearchResult[]>([]);
  let isSearching = $state(false);
  let searchTimeout: ReturnType<typeof setTimeout>;
  let loadingMore = $state(false);

  function sentinel(node: HTMLElement) {
    const obs = new IntersectionObserver(([e]) => {
      if (e.isIntersecting && canLoadMoreChats() && !loadingMore) {
        loadingMore = true;
        loadMoreChats().finally(() => { loadingMore = false; });
      }
    }, { threshold: 0.1 });
    obs.observe(node);
    return { destroy: () => obs.disconnect() };
  }

  // Rename
  let renamingChatId = $state<string | null>(null);
  let renameValue = $state('');

  // Delete confirm
  let deletingChatId = $state<string | null>(null);

  // Shortcuts modal
  let showShortcuts = $state(false);

  // Mobile detection
  let isMobile = $state(typeof window !== 'undefined' && window.innerWidth < 768);

  // Time-grouped chats (pinned separated)
  const groupOrder = ['today', 'yesterday', 'week', 'month', 'older'] as const;
  let pinnedChats = $derived($chatList.filter((c) => c.pinned));
  let groupedChats = $derived.by(() => {
    const unpinned = $chatList.filter((c) => !c.pinned);
    const groups = Object.groupBy(unpinned, (chat) => getTimeGroup(chat.updated_at));
    return groupOrder.flatMap((g) => {
      const chats = groups[g];
      return chats?.length ? [{ group: g, chats }] : [];
    });
  });

  function handleSearch() {
    clearTimeout(searchTimeout);
    if (!searchQuery.trim()) {
      searchResults = [];
      isSearching = false;
      return;
    }
    isSearching = true;
    searchTimeout = setTimeout(async () => {
      try {
        searchResults = await searchChats(searchQuery);
      } catch {
        searchResults = [];
      } finally {
        isSearching = false;
      }
    }, 300);
  }

  function clearSearch() {
    searchQuery = '';
    searchResults = [];
    isSearching = false;
  }

  // Rename handlers
  function startRename(chatId: string, currentTitle: string) {
    renamingChatId = chatId;
    renameValue = currentTitle;
  }

  async function submitRename() {
    if (renamingChatId && renameValue.trim()) {
      await renameChat(renamingChatId, renameValue.trim());
      toast.success($t('toast.chatRenamed'));
    }
    renamingChatId = null;
  }

  function cancelRename() {
    renamingChatId = null;
  }

  function renameKeydown(e: KeyboardEvent) {
    if (e.key === 'Enter') { e.preventDefault(); submitRename(); }
    if (e.key === 'Escape') { e.preventDefault(); cancelRename(); }
  }

  // Pin handler
  async function togglePinChat(chat: ChatInfo) {
    await togglePin(chat.id, !chat.pinned);
    toast.success($t(chat.pinned ? 'toast.chatUnpinned' : 'toast.chatPinned'));
  }

  // Delete handlers
  async function confirmDelete() {
    if (!deletingChatId) return;
    const deletedId = deletingChatId;
    try {
      await deleteChat(deletedId);
      toast.success($t('toast.chatDeleted'));
      if (page.url.pathname === `/chat/${deletedId}`) {
        enterNewChatView();
        await goto('/chat');
      }
    } catch (error) {
      toast.error(error instanceof Error ? error.message : $t('common.error'));
    } finally {
      deletingChatId = null;
    }
  }

  $effect(() => {
    // Don't redirect while auth is still being resolved (e.g. refresh in flight).
    if (!$authLoading && !$isAuthenticated) {
      goto('/auth/login');
    }
  });

  // Roki's status in the sidebar: light polling only while it is enabled and visible.
  $effect(() => {
    if (!$rokiEnabled || $rakazoUrl) return;
    refreshRokiPresence();
    const timer = setInterval(() => {
      if (!document.hidden) refreshRokiPresence();
    }, 15000);
    return () => clearInterval(timer);
  });
  const rokiBusy = $derived(['working', 'queued'].includes($rokiPresence));
  const rokiDown = $derived(['offline', 'blocked_storage'].includes($rokiPresence));

  // Opened once and then kept alive, so an open chat or computer survives leaving the page.
  const onRakazo = $derived(page.url.pathname.startsWith('/rakazo'));
  let rakazoOpened = $state(false);
  $effect(() => {
    if (!onRakazo || !$rakazoUrl || rakazoOpened) return;
    // A fresh Quip session lets the embedded sign-in finish without a login form.
    tryRefresh().finally(() => (rakazoOpened = true));
  });

  // Auto-close sidebar on mobile navigation
  $effect(() => {
    // eslint-disable-next-line @typescript-eslint/no-unused-expressions
    page.url.pathname;
    if (isMobile) showSidebar.set(false);
  });

  onMount(() => {
    (async () => {
      await loadWorkspaces();
      await Promise.all([loadChats(), fetchModels(), fetchFeatures(), loadWidgetTemplates()]);
    })().catch((e) => console.error('Initial app load failed', e));

    const mql = window.matchMedia('(min-width: 768px)');
    const handler = (e: MediaQueryListEvent) => {
      isMobile = !e.matches;
      if (e.matches) showSidebar.set(true);
    };
    mql.addEventListener('change', handler);
    const chatSync = setInterval(() => {
      if (!document.hidden && !renamingChatId && !searchQuery) {
        loadChats().catch(() => {});
      }
    }, 8000);
    return () => {
      clearInterval(chatSync);
      mql.removeEventListener('change', handler);
    };
  });

  // Page transitions using View Transitions API when available
  onNavigate((navigation) => {
    if (document.startViewTransition) {
      return new Promise((resolve) => {
        document.startViewTransition(async () => {
          resolve();
          await navigation.complete;
        });
      });
    }
  });

  async function handleLogout() {
    await logout();
    goto('/auth/login');
  }

  // Global keyboard shortcuts
  function handleKeydown(e: KeyboardEvent) {
    const target = e.target as HTMLElement;
    const isInput = target.tagName === 'INPUT' || target.tagName === 'TEXTAREA' || target.isContentEditable;

    if (e.key === '/' && !isInput) {
      e.preventDefault();
      document.getElementById('chat-input')?.focus();
    }
    if (e.key === 'N' && e.ctrlKey && e.shiftKey) {
      e.preventDefault();
      enterNewChatView();
      goto('/chat');
    }
    if (e.key === 'Escape' && isMobile && $showSidebar) {
      showSidebar.set(false);
    }
    if (e.key === '?' && !isInput) {
      e.preventDefault();
      showShortcuts = !showShortcuts;
    }
  }
</script>

<svelte:window onkeydown={handleKeydown} />

<ConfirmDialog
  open={!!deletingChatId}
  title={$t('sidebar.confirmDelete')}
  message={$t('sidebar.confirmDeleteMsg')}
  onConfirm={confirmDelete}
  onCancel={() => (deletingChatId = null)}
/>

<ShortcutsModal open={showShortcuts} onClose={() => (showShortcuts = false)} />

{#if $isAuthenticated}
  <div class="flex h-dvh" style="background: var(--quip-bg)">
    <!-- Mobile backdrop -->
    {#if isMobile && $showSidebar}
      <button
        class="fixed inset-0 bg-black/50 z-20 backdrop-blur-sm"
        transition:fade={{ duration: D2 }}
        onclick={() => showSidebar.set(false)}
        aria-label="Close sidebar"
      ></button>
    {/if}

    <!-- Sidebar -->
    {#if $showSidebar}
      <aside
        class="{isMobile ? 'fixed inset-y-0 left-0 z-30' : ''} w-64 border-r flex flex-col overflow-hidden shrink-0"
        style="background: var(--quip-sidebar-bg, var(--quip-bg)); border-color: var(--quip-glass-border); backdrop-filter: blur(28px) saturate(1.4); -webkit-backdrop-filter: blur(28px) saturate(1.4);"
        transition:fly={{ x: -260, duration: D3, easing: easeOut }}
      >
        <!-- Header: Logo + Collapse -->
        <div class="h-14 flex items-center justify-between px-4 shrink-0">
          <span class="flex items-center gap-2.5">
            <span class="quip-brand-mark">Q</span>
            <span class="font-headline text-[15px] font-extrabold tracking-tight" style="color: var(--quip-text)">QUIP</span>
          </span>
          <button
            class="p-1.5 text-muted hover:text-foreground hover:bg-elevated/50 rounded-lg transition-colors"
            onclick={toggleSidebar}
            aria-label="Collapse sidebar"
          >
            <svg class="w-4 h-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M11 19l-7-7 7-7M18 19l-7-7 7-7"/></svg>
          </button>
        </div>

        <WorkspaceSwitcher onchange={() => { clearSearch(); return loadChats(); }} />

        <!-- New Chat Button -->
        <div class="px-3 pt-2 pb-2 shrink-0">
          <a
            href={$selectedWorkspaceId ? `/chat?workspace=${$selectedWorkspaceId}` : '/chat'}
            class="flex items-center justify-between w-full px-3 py-2.5 rounded-[11px] transition-all active:scale-[0.98] group text-[13.5px] font-medium hover:bg-white/[.06]"
            style="background: rgba(255,255,255,.03); border: 1px solid var(--quip-border-strong); color: var(--quip-text); backdrop-filter: blur(6px);"
            onclick={() => { clearSearch(); enterNewChatView(); }}
          >
            <span class="flex items-center gap-2.5">
              <svg class="w-4 h-4 text-muted group-hover:text-foreground" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M12 5v14M5 12h14"/></svg>
              {$t('nav.newChat')}
            </span>
            <span class="text-[10px] text-subtle font-mono">Ctrl+Shift+N</span>
          </a>
        </div>

        {#if $rakazoUrl}
          <div class="px-3 pb-2 shrink-0">
            <a
              href="/rakazo"
              class="flex items-center gap-2.5 w-full px-3 py-2 rounded-[11px] transition-colors text-[13.5px]
                {onRakazo ? 'bg-elevated text-foreground' : 'text-muted hover:text-foreground hover:bg-panel'}"
              aria-current={onRakazo ? 'page' : undefined}
              onclick={() => clearSearch()}
            >
              <span
                class="w-6 h-6 rounded-full grid place-items-center text-[12px] font-extrabold shrink-0"
                style="background: radial-gradient(circle at 35% 30%, #ffb08a, #ff7a45); color: #2a0d00"
                aria-hidden="true">r</span
              >
              <span class="font-medium" style="color: var(--quip-text)">{$t('nav.rakazo')}</span>
            </a>
          </div>
        {:else if $rokiEnabled}
          <!-- Roki lives here, above the chats -->
          <div class="px-3 pb-2 shrink-0">
            <a
              href="/roki"
              class="flex items-center gap-2.5 w-full px-3 py-2 rounded-[11px] transition-colors text-[13.5px]
                {page.url.pathname.startsWith('/roki') ? 'bg-elevated text-foreground' : 'text-muted hover:text-foreground hover:bg-panel'}"
              aria-current={page.url.pathname.startsWith('/roki') ? 'page' : undefined}
              onclick={() => clearSearch()}
            >
              <span
                class="w-6 h-6 rounded-full grid place-items-center text-[12px] font-extrabold shrink-0"
                style="background: radial-gradient(circle at 35% 30%, #ffb08a, #ff7a45); color: #2a0d00"
                aria-hidden="true">r</span
              >
              <span class="flex flex-col min-w-0 leading-tight">
                <span class="font-medium" style="color: var(--quip-text)">{$t('nav.roki')}</span>
                <span class="text-[11px] text-subtle truncate">{$t(`roki.status.${$rokiPresence || 'idle'}`)}</span>
              </span>
              <span
                class="ml-auto w-2 h-2 rounded-full shrink-0"
                style="background: {rokiBusy ? 'var(--quip-success)' : rokiDown ? 'var(--quip-error)' : 'var(--quip-text-muted)'}"
                aria-hidden="true"
              ></span>
            </a>
          </div>
        {/if}

        <!-- Search -->
        <div class="px-3 pb-2 shrink-0">
          <div class="relative">
            <svg class="absolute left-3 top-1/2 -translate-y-1/2 w-3.5 h-3.5 text-muted" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="11" cy="11" r="8"/><path d="M21 21l-4.35-4.35"/></svg>
            <input
              type="text"
              class="w-full rounded-lg pl-9 pr-8 py-2 text-sm focus:outline-none transition-colors"
              style="background: var(--quip-bg-elevated); border: 1px solid var(--quip-border-strong); color: var(--quip-text)"
              placeholder={$t('search.searchChats')}
              bind:value={searchQuery}
              oninput={handleSearch}
            />
            {#if searchQuery}
              <button
                class="absolute right-2.5 top-1/2 -translate-y-1/2 text-muted hover:text-foreground"
                onclick={clearSearch}
                aria-label={$t('search.clear')}
              >
                <svg class="w-3.5 h-3.5" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg>
              </button>
            {/if}
          </div>
        </div>

        <!-- Chat list -->
        <nav class="flex-1 overflow-y-auto px-3 pb-2">
          {#if searchQuery}
            {#if isSearching}
              <p class="text-xs text-muted text-center py-4">{$t('search.searching')}</p>
            {:else if searchResults.length === 0}
              <p class="text-xs text-muted text-center py-4">{$t('search.noResults')}</p>
            {:else}
              {#each searchResults as result (result.id)}
                <a
                  href="/chat/{result.id}"
                  class="block px-3 py-2 rounded-lg text-sm text-muted hover:bg-panel hover:text-foreground transition-colors"
                  onclick={clearSearch}
                >
                  <div class="truncate">{result.title}</div>
                  {#if result.snippet}
                    <div class="text-xs text-subtle truncate mt-0.5">{result.snippet}</div>
                  {/if}
                </a>
              {/each}
            {/if}
          {:else}
            {#snippet chatItem(chat: ChatInfo)}
              {#if renamingChatId === chat.id}
                <div class="px-1" in:fade={{ duration: D1 }}>
                  <!-- svelte-ignore a11y_autofocus -->
                  <input
                    class="w-full bg-panel border border-outline rounded-lg px-3 py-1.5 text-sm text-foreground focus:outline-none focus:border-outline"
                    bind:value={renameValue}
                    onkeydown={renameKeydown}
                    onblur={submitRename}
                    autofocus
                  />
                </div>
              {:else}
                {@const isActive = page.url.pathname === `/chat/${chat.id}`}
                <a
                  href="/chat/{chat.id}"
                  aria-current={isActive ? 'page' : undefined}
                  class="group relative flex items-center px-3 py-2 rounded-lg text-sm transition-colors {isActive ? 'bg-elevated text-foreground font-medium' : 'text-muted hover:bg-panel hover:text-foreground'}"
                  in:fade={{ duration: D1 }}
                  ondblclick={(e) => { e.preventDefault(); startRename(chat.id, chat.title); }}
                >
                  <span class="truncate w-full group-hover:pr-[72px] transition-all flex items-center gap-1.5" style="transition-duration: var(--quip-d-1)">
                    {#if chat.emoji}
                      <span class="shrink-0" aria-hidden="true">{chat.emoji}</span>
                    {/if}
                    {#if chat.source === 'telegram'}
                      <span class="shrink-0 text-[10px] text-sky-400" title={$t('chat.telegram')}>TG</span>
                    {/if}
                    <span class="truncate">{chat.title}</span>
                  </span>
                  <span class="absolute right-0 inset-y-0 flex items-center gap-0.5 opacity-0 group-hover:opacity-100 transition-opacity px-1 rounded-r-lg" style="background: linear-gradient(to right, transparent, var(--quip-sidebar-bg, #0f172a) 20%)">
                    <button
                      class="p-1 rounded hover:bg-elevated text-muted hover:text-foreground"
                      onclick={(e: MouseEvent) => { e.stopPropagation(); e.preventDefault(); togglePinChat(chat); }}
                      title={$t(chat.pinned ? 'sidebar.unpin' : 'sidebar.pin')}
                    >
                      <svg class="w-3.5 h-3.5" viewBox="0 0 24 24" fill={chat.pinned ? 'currentColor' : 'none'} stroke="currentColor" stroke-width="2"><path d="M12 17v5M9 10.76a2 2 0 01-1.11 1.79l-1.78.9A2 2 0 005 15.24V16a1 1 0 001 1h12a1 1 0 001-1v-.76a2 2 0 00-1.11-1.79l-1.78-.9A2 2 0 0115 10.76V7a1 1 0 011-1 1 1 0 001-1V4a1 1 0 00-1-1H8a1 1 0 00-1 1v1a1 1 0 001 1 1 1 0 011 1v3.76z"/></svg>
                    </button>
                    <button
                      class="p-1 rounded hover:bg-elevated text-muted hover:text-foreground"
                      onclick={(e: MouseEvent) => { e.stopPropagation(); e.preventDefault(); startRename(chat.id, chat.title); }}
                      title={$t('sidebar.rename')}
                    >
                      <svg class="w-3.5 h-3.5" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M11 4H4a2 2 0 00-2 2v14a2 2 0 002 2h14a2 2 0 002-2v-7"/><path d="M18.5 2.5a2.121 2.121 0 013 3L12 15l-4 1 1-4 9.5-9.5z"/></svg>
                    </button>
                    <button
                      class="p-1 rounded hover:bg-elevated text-muted hover:text-red-400"
                      onclick={(e: MouseEvent) => { e.stopPropagation(); e.preventDefault(); deletingChatId = chat.id; }}
                      title={$t('confirm.delete')}
                    >
                      <svg class="w-3.5 h-3.5" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M3 6h18M19 6v14a2 2 0 01-2 2H7a2 2 0 01-2-2V6m3 0V4a2 2 0 012-2h4a2 2 0 012 2v2"/></svg>
                    </button>
                  </span>
                </a>
              {/if}
            {/snippet}

            {#if pinnedChats.length > 0}
              <div class="px-2 pt-3 pb-1.5">
                <span class="text-[10px] font-bold text-muted uppercase tracking-widest flex items-center gap-1.5">
                  <svg class="w-3 h-3" viewBox="0 0 24 24" fill="currentColor" stroke="none"><path d="M12 17v5M9 10.76a2 2 0 01-1.11 1.79l-1.78.9A2 2 0 005 15.24V16a1 1 0 001 1h12a1 1 0 001-1v-.76a2 2 0 00-1.11-1.79l-1.78-.9A2 2 0 0115 10.76V7a1 1 0 011-1 1 1 0 001-1V4a1 1 0 00-1-1H8a1 1 0 00-1 1v1a1 1 0 001 1 1 1 0 011 1v3.76z"/></svg>
                  {$t('sidebar.pinned')}
                </span>
              </div>
              {#each pinnedChats as chat (chat.id)}
                <div animate:flip={{ duration: D2 }}>
                  {@render chatItem(chat)}
                </div>
              {/each}
            {/if}

            {#each groupedChats as { group, chats } (group)}
              <div class="px-2 pt-4 pb-1.5">
                <span class="text-[10px] font-bold text-muted uppercase tracking-widest">{$t('sidebar.' + group)}</span>
              </div>
              {#each chats as chat (chat.id)}
                <div animate:flip={{ duration: D2 }}>
                  {@render chatItem(chat)}
                </div>
              {/each}
            {/each}
            {#if !pinnedChats.length && !groupedChats.length}
              <p class="text-xs text-subtle text-center py-8">{$t('sidebar.noChats')}</p>
            {:else if canLoadMoreChats()}
              <div use:sentinel class="h-6 flex items-center justify-center">
                {#if loadingMore}<span class="text-xs opacity-30">···</span>{/if}
              </div>
            {/if}
          {/if}
        </nav>

        <!-- Bottom bar -->
        <div class="flex flex-col gap-1.5 p-3 border-t shrink-0" style="border-color: var(--quip-border)">
          <a href="/settings" class="flex items-center gap-3 px-3 py-2 rounded-lg text-sm text-muted hover:text-foreground hover:bg-panel transition-colors">
            <svg class="w-4 h-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 00.33 1.82l.06.06a2 2 0 01-2.83 2.83l-.06-.06a1.65 1.65 0 00-1.82-.33 1.65 1.65 0 00-1 1.51V21a2 2 0 01-4 0v-.09A1.65 1.65 0 009 19.4a1.65 1.65 0 00-1.82.33l-.06.06a2 2 0 01-2.83-2.83l.06-.06A1.65 1.65 0 004.68 15a1.65 1.65 0 00-1.51-1H3a2 2 0 010-4h.09A1.65 1.65 0 004.6 9a1.65 1.65 0 00-.33-1.82l-.06-.06a2 2 0 012.83-2.83l.06.06A1.65 1.65 0 009 4.68a1.65 1.65 0 001-1.51V3a2 2 0 014 0v.09a1.65 1.65 0 001 1.51 1.65 1.65 0 001.82-.33l.06-.06a2 2 0 012.83 2.83l-.06.06A1.65 1.65 0 0019.4 9a1.65 1.65 0 001.51 1H21a2 2 0 010 4h-.09a1.65 1.65 0 00-1.51 1z"/></svg>
            {$t('nav.settings')}
          </a>
          {#if isAdmin}
            <a href="/admin/settings" class="flex items-center gap-3 px-3 py-2 rounded-lg text-sm text-muted hover:text-foreground hover:bg-panel transition-colors">
              <svg class="w-4 h-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M12 15v2m-6 4h12a2 2 0 002-2v-6a2 2 0 00-2-2H6a2 2 0 00-2 2v6a2 2 0 002 2zm10-10V7a4 4 0 00-8 0v4h8z"/></svg>
              {$t('nav.admin')}
            </a>
          {/if}
          <div class="flex items-center justify-between px-3 py-2">
            <div class="flex items-center gap-2.5">
              <div class="w-7 h-7 rounded-full flex items-center justify-center" style="background: var(--quip-hover); border: 1px solid var(--quip-border-strong)">
                <svg class="w-3.5 h-3.5" style="color: var(--quip-text-dim)" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M20 21v-2a4 4 0 00-4-4H8a4 4 0 00-4 4v2"/><circle cx="12" cy="7" r="4"/></svg>
              </div>
              <span class="text-sm truncate max-w-28" style="color: var(--quip-text-dim)">{$currentUser?.name ?? ''}</span>
            </div>
            <button
              class="text-xs transition-colors" style="color: var(--quip-text-muted)"
              onclick={handleLogout}
            >{$t('auth.logout')}</button>
          </div>
          <div class="flex justify-center pt-1">
            <ThemeSwitcher />
          </div>
        </div>
      </aside>
    {/if}

    <!-- Main content -->
    <main class="flex-1 overflow-hidden flex flex-col relative">
      <!-- Hamburger button when sidebar is hidden -->
      {#if !$showSidebar}
        <button
          class="fixed top-3 left-3 z-20 p-2 rounded-lg transition-colors backdrop-blur-sm"
          style="background: var(--quip-input-bg); border: 1px solid var(--quip-border); color: var(--quip-text-dim)"
          onclick={toggleSidebar}
          aria-label="Open sidebar"
        >
          <svg class="w-5 h-5" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M3 12h18M3 6h18M3 18h18"/></svg>
        </button>
      {/if}
      {#if rakazoOpened && $rakazoUrl && $currentUser}
        <iframe
          src={rakazoEntry($rakazoUrl, $currentUser.email, $theme)}
          title={$t('nav.rakazo')}
          class="flex-1 min-h-0 w-full border-0 {$showSidebar ? '' : 'pt-14'}"
          class:hidden={!onRakazo}
          allow="microphone; camera; clipboard-read; clipboard-write; fullscreen; autoplay; display-capture"
        ></iframe>
      {/if}
      {@render children()}
    </main>
  </div>
{/if}
