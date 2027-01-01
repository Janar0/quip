<script lang="ts">
  import { goto, replaceState } from '$app/navigation';
  import { page } from '$app/state';
  import { onDestroy, onMount, untrack } from 'svelte';
  import { get } from 'svelte/store';
  import { t } from 'svelte-i18n';
  import { toast } from 'svelte-sonner';
  import { fade, fly } from 'svelte/transition';
  import { D2, easeOut } from '$lib/motion';
  import { currentUser } from '$lib/stores/auth';
  import { activeChat, messages, isLoading, isStreaming, selectedModel, newChatSignal } from '$lib/stores/chat';
  import {
    enterNewChatView,
    loadChat,
    streamChat,
    regenerateMessage,
    editMessage,
    stopResearchPolling,
  } from '$lib/api/chats';
  import type { UploadedFile } from '$lib/api/files';
  import { exportAsMarkdown } from '$lib/utils/export';
  import ChatPane from '$lib/components/chat/ChatPane.svelte';
  import { selectedWorkspaceId, selectWorkspace } from '$lib/stores/workspaces';
  import { activeDrawer, closeDrawer, openDrawer } from '$lib/stores/drawer';
  import { showSidebar } from '$lib/stores/ui';

  let routeActive = true;
  let showExportMenu = $state(false);
  let localChatId = $state<string | undefined>(undefined);
  let lastHandledId: string | null | undefined = undefined;
  let skipLoadForId: string | undefined = undefined;
  let lastNewChatSignal = get(newChatSignal);

  let routeChatId = $derived.by(() => {
    if (page.params.id) return page.params.id;
    const match = page.url.pathname.match(/^\/chat\/([^/]+)$/);
    return match ? decodeURIComponent(match[1]) : undefined;
  });
  let effectiveChatId = $derived(routeChatId ?? localChatId);
  let workspaceId = $derived(
    $activeChat?.workspace_id
      ?? page.url.searchParams.get('workspace')
      ?? $selectedWorkspaceId
      ?? undefined,
  );
  let startMode = $derived(!effectiveChatId && $messages.length === 0);
  let firstName = $derived.by(() => {
    const raw = ($currentUser?.name ?? '').trim();
    return raw ? raw.split(/\s+/)[0] : '';
  });

  function syncChatUrl(newChatId: string) {
    const url = `/chat/${newChatId}`;
    try {
      replaceState(url, {});
    } catch {
      if (typeof window !== 'undefined') {
        window.history.replaceState(window.history.state, '', url);
      }
    }
  }

  function syncStartUrl() {
    const ws = untrack(() => page.url.searchParams.get('workspace') ?? $selectedWorkspaceId);
    const url = ws ? `/chat?workspace=${encodeURIComponent(ws)}` : '/chat';
    try {
      replaceState(url, {});
    } catch {
      if (typeof window !== 'undefined') {
        window.history.replaceState(window.history.state, '', url);
      }
    }
  }

  $effect(() => {
    const sig = $newChatSignal;
    if (sig === lastNewChatSignal) return;
    lastNewChatSignal = sig;
    localChatId = undefined;
    skipLoadForId = undefined;
    if (untrack(() => $activeDrawer) === 'artifacts') closeDrawer();
    if (!untrack(() => routeChatId)) {
      lastHandledId = null;
      if (typeof window !== 'undefined' && window.location.pathname !== '/chat') {
        syncStartUrl();
      }
    }
  });

  $effect(() => {
    const requested = page.url.searchParams.get('workspace');
    if (requested && requested !== $selectedWorkspaceId) selectWorkspace(requested);
  });

  $effect(() => {
    const targetId = routeChatId ?? null;
    if (targetId === lastHandledId) return;
    const prevId = lastHandledId;
    lastHandledId = targetId;

    if (prevId) {
      stopResearchPolling(prevId);
      if (untrack(() => $activeDrawer) === 'artifacts') closeDrawer();
    }

    if (targetId) {
      localChatId = targetId;
      if (skipLoadForId === targetId) {
        skipLoadForId = undefined;
        return;
      }
      skipLoadForId = undefined;
      loadChat(targetId);
    } else {
      skipLoadForId = undefined;
      localChatId = undefined;
      if (!untrack(() => $isStreaming)) {
        enterNewChatView();
      }
    }
  });

  onMount(() => {
    routeActive = true;
    if (page.url.searchParams.get('telegram') === 'linked') {
      toast.success($t('settings.telegramConnected'));
      goto('/chat', { replaceState: true });
    }
    const timer = setInterval(() => {
      const cid = effectiveChatId;
      if (!document.hidden && cid && $activeChat?.source === 'telegram' && !$isLoading && !$isStreaming) {
        loadChat(cid, { background: true });
      }
    }, 4000);
    return () => clearInterval(timer);
  });

  onDestroy(() => {
    routeActive = false;
    if (effectiveChatId) stopResearchPolling(effectiveChatId);
  });

  function adoptNewChatId(newId: string, promptText: string) {
    if (!routeActive || localChatId === newId) return;
    localChatId = newId;
    skipLoadForId = newId;
    lastHandledId = newId;
    if (get(activeChat)?.id !== newId) {
      const now = new Date().toISOString();
      activeChat.set({
        id: newId,
        workspace_id: workspaceId ?? null,
        title: promptText.trim().slice(0, 50) + (promptText.trim().length > 50 ? '...' : ''),
        model: get(selectedModel) || null,
        pinned: false,
        created_at: now,
        updated_at: now,
      });
    }
    syncChatUrl(newId);
  }

  async function handleSend(
    text: string,
    fileIds: string[] = [],
    uploadedFiles: UploadedFile[] = [],
    modeHint?: 'search' | 'research',
  ) {
    const currentId = effectiveChatId;
    const sendSignal = get(newChatSignal);
    const newChatId = await streamChat(
      text,
      currentId,
      fileIds.length ? fileIds : undefined,
      uploadedFiles.length ? uploadedFiles : undefined,
      undefined,
      workspaceId,
      modeHint,
      (ids) => {
        if (ids.chatId && !currentId && get(newChatSignal) === sendSignal) {
          adoptNewChatId(ids.chatId, text);
        }
      },
    );
    if (newChatId && !currentId && get(newChatSignal) === sendSignal) {
      adoptNewChatId(newChatId, text);
    }
  }

  function handleRegenerate(messageId: string) {
    if (effectiveChatId) regenerateMessage(effectiveChatId, messageId);
  }

  function handleEdit(messageId: string, content: string) {
    if (effectiveChatId) editMessage(effectiveChatId, messageId, content);
  }

  function handleExportMarkdown() {
    if ($activeChat) {
      exportAsMarkdown($activeChat, $messages);
      toast.success($t('toast.exported'));
    }
    showExportMenu = false;
  }
</script>

<svelte:window onclick={() => (showExportMenu = false)} />

<div class="relative flex flex-col h-full">
  {#if !startMode}
    <header
      class="h-12 shrink-0 flex items-center justify-between gap-2 pr-3 border-b {$showSidebar ? 'pl-4' : 'pl-14'}"
      style="background: var(--quip-bg); border-color: var(--quip-border)"
      in:fade={{ duration: D2, easing: easeOut }}
    >
      <div class="min-w-0 flex-1">
        {#if $activeChat}
          <h1 class="text-sm font-medium truncate" style="color: var(--quip-text)">{$activeChat.title}</h1>
        {/if}
      </div>
      <div class="flex items-center gap-1 shrink-0">
        {#if workspaceId}
          <button
            type="button"
            class="w-8 h-8 inline-flex items-center justify-center rounded-lg transition-colors quip-theme-hover active:scale-[0.95]"
            style="color: var(--quip-text-dim)"
            onclick={(event) => { event.stopPropagation(); $activeDrawer === 'files' ? closeDrawer() : openDrawer('files'); }}
            title={$t('workspace.files')}
            aria-label={$t('workspace.files')}
          >
            <svg class="w-4 h-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 7.5h7l2 2h9v9.5a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7.5Z"/><path d="M3 7.5v-2A2.5 2.5 0 0 1 5.5 3H9l2 2h7.5A2.5 2.5 0 0 1 21 7.5v2"/></svg>
          </button>
        {/if}
        {#if effectiveChatId}
          <div class="relative">
            <button
              type="button"
              class="w-8 h-8 inline-flex items-center justify-center rounded-lg transition-colors quip-theme-hover active:scale-[0.95]"
              style="color: var(--quip-text-dim)"
              onclick={(e) => { e.stopPropagation(); showExportMenu = !showExportMenu; }}
              title={$t('chat.export')}
              aria-label={$t('chat.export')}
            >
              <svg class="w-4 h-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 15v4a2 2 0 01-2 2H5a2 2 0 01-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/></svg>
            </button>
            {#if showExportMenu}
              <div
                class="quip-export-menu absolute right-0 top-full mt-1 rounded-xl p-1 z-20 min-w-36"
                transition:fly={{ y: -4, duration: D2, easing: easeOut }}
              >
                <button
                  type="button"
                  class="w-full text-left px-3 py-2 text-sm text-foreground hover:bg-elevated rounded-lg transition-colors"
                  onclick={handleExportMarkdown}
                >
                  {$t('chat.exportMarkdown')}
                </button>
              </div>
            {/if}
          </div>
        {/if}
      </div>
    </header>
  {/if}

  <ChatPane
    chatId={effectiveChatId}
    onSend={handleSend}
    onRegenerate={handleRegenerate}
    onEdit={handleEdit}
    loading={$isLoading && !$messages.length}
    {workspaceId}
    {startMode}
  >
    {#snippet startHeader()}
      <h1
        class="font-headline font-medium text-[28px] sm:text-[34px] tracking-[-0.02em] text-center"
        style="color: var(--quip-text)"
      >
        {firstName ? $t('home.greetingPersonal', { values: { name: firstName } }) : $t('home.greeting')}
      </h1>
    {/snippet}

    {#snippet startFooter()}
      <p class="text-[11px] mt-2 text-center" style="color: var(--quip-text-muted)">{$t('home.disclaimer')}</p>
    {/snippet}
  </ChatPane>
</div>
