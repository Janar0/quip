<script lang="ts">
  import { page } from '$app/state';
  import { t } from 'svelte-i18n';
  import { toast } from 'svelte-sonner';
  import { fly } from 'svelte/transition';
  import { D2, easeOut } from '$lib/motion';
  import { loadChat, streamChat, regenerateMessage, editMessage, stopResearchPolling } from '$lib/api/chats';
  import { activeChat, messages, isLoading, isStreaming } from '$lib/stores/chat';
  import type { UploadedFile } from '$lib/api/files';
  import { exportAsMarkdown } from '$lib/utils/export';
  import ChatPane from '$lib/components/chat/ChatPane.svelte';
  import { selectedWorkspaceId } from '$lib/stores/workspaces';
  import { onDestroy, onMount } from 'svelte';
  import { activeDrawer, closeDrawer, openDrawer } from '$lib/stores/drawer';
  import { showSidebar } from '$lib/stores/ui';

  let chatId = $derived(page.params.id ?? '');
  let showExportMenu = $state(false);
  let workspaceId = $derived($activeChat?.workspace_id ?? $selectedWorkspaceId ?? undefined);

  $effect(() => {
    if (chatId) loadChat(chatId);
  });

  onDestroy(() => stopResearchPolling(chatId));

  onMount(() => {
    const timer = setInterval(() => {
      if (!document.hidden && chatId && $activeChat?.source === 'telegram' && !$isLoading && !$isStreaming) {
        loadChat(chatId, { background: true });
      }
    }, 4000);
    return () => clearInterval(timer);
  });

  async function handleSend(text: string, fileIds: string[] = [], uploadedFiles: UploadedFile[] = [], modeHint?: 'search' | 'research') {
    await streamChat(
      text,
      chatId,
      fileIds.length ? fileIds : undefined,
      uploadedFiles.length ? uploadedFiles : undefined,
      undefined,
      workspaceId,
      modeHint,
    );
  }

  function handleRegenerate(messageId: string) {
    if (chatId) regenerateMessage(chatId, messageId);
  }

  function handleEdit(messageId: string, content: string) {
    if (chatId) editMessage(chatId, messageId, content);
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
  <header
    class="h-12 shrink-0 flex items-center justify-between gap-2 pr-3 border-b {$showSidebar ? 'pl-4' : 'pl-14'}"
    style="background: var(--quip-bg); border-color: var(--quip-border)"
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
      <!-- Export -->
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
    </div>
  </header>
  <ChatPane
    chatId={chatId}
    onSend={handleSend}
    onRegenerate={handleRegenerate}
    onEdit={handleEdit}
    loading={$isLoading && !$messages.length}
    {workspaceId}
  />
</div>
