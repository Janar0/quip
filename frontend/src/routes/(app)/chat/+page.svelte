<script lang="ts">
  import { t } from 'svelte-i18n';
  import { onDestroy, onMount } from 'svelte';
  import { toast } from 'svelte-sonner';
  import { goto } from '$app/navigation';
  import { page } from '$app/state';
  import { messages } from '$lib/stores/chat';
  import { enterNewChatView, streamChat, regenerateMessage, editMessage } from '$lib/api/chats';
  import type { UploadedFile } from '$lib/api/files';
  import ChatInput from '$lib/components/chat/ChatInput.svelte';
  import { selectedWorkspace, selectedWorkspaceId, selectWorkspace } from '$lib/stores/workspaces';
  import { activeDrawer, closeDrawer, openDrawer } from '$lib/stores/drawer';
  import { showSidebar } from '$lib/stores/ui';

  // ChatPane (and its heavy deps: MessageList, MessageBubble, markdown, katex, hljs,
  // ArtifactPanel) is never needed on the home screen — load it asynchronously.
  let ChatPane = $state<any>(null);
  let routeActive = true;

  let chatId = $state<string | undefined>(undefined);
  let mounted = $state(false);
  let hasMessages = $derived($messages.length > 0);
  let workspaceId = $derived(page.url.searchParams.get('workspace') ?? $selectedWorkspaceId ?? undefined);

  $effect(() => {
    const requested = page.url.searchParams.get('workspace');
    if (requested && requested !== $selectedWorkspaceId) selectWorkspace(requested);
  });

  onMount(() => {
    if (page.url.searchParams.get('telegram') === 'linked') {
      toast.success($t('settings.telegramConnected'));
      goto('/chat', { replaceState: true });
    }
    enterNewChatView();
    chatId = undefined;
    routeActive = true;
    mounted = true;
    // Preload chat pane (MessageList + composer + artifacts) off the critical path
    import('$lib/components/chat/ChatPane.svelte').then(m => { ChatPane = m.default; });
  });

  onDestroy(() => { routeActive = false; });

  async function handleSend(text: string, fileIds: string[] = [], uploadedFiles: UploadedFile[] = [], modeHint?: 'search' | 'research') {
    const newChatId = await streamChat(
      text,
      chatId,
      fileIds.length ? fileIds : undefined,
      uploadedFiles.length ? uploadedFiles : undefined,
      undefined,
      workspaceId,
      modeHint,
      (ids) => {
        if (ids.chatId && !chatId && routeActive) {
          chatId = ids.chatId;
          goto(`/chat/${ids.chatId}`, { replaceState: true });
        }
      },
    );
    if (newChatId && !chatId) {
      chatId = newChatId;
      goto(`/chat/${newChatId}`, { replaceState: true });
    }
  }

  function handleRegenerate(messageId: string) {
    if (chatId) regenerateMessage(chatId, messageId);
  }

  function handleEdit(messageId: string, content: string) {
    if (chatId) editMessage(chatId, messageId, content);
  }
</script>

<div class="relative flex flex-col h-full">
  {#if hasMessages}
    <header
      class="h-12 shrink-0 flex items-center justify-end border-b {$showSidebar ? 'px-4' : 'pl-14 pr-4'}"
      style="background: var(--quip-bg); border-color: var(--quip-border)"
    >
      {#if workspaceId}
        <button
          type="button"
          class="w-8 h-8 inline-flex items-center justify-center rounded-lg transition-colors quip-theme-hover active:scale-[0.95]"
          style="color: var(--quip-text-dim)"
          onclick={() => $activeDrawer === 'files' ? closeDrawer() : openDrawer('files')}
          title={$t('workspace.files')}
          aria-label={$t('workspace.files')}
        >
          <svg class="w-4 h-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 7.5h7l2 2h9v9.5a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7.5Z"/><path d="M3 7.5v-2A2.5 2.5 0 0 1 5.5 3H9l2 2h7.5A2.5 2.5 0 0 1 21 7.5v2"/></svg>
        </button>
      {/if}
    </header>
    {#if ChatPane}
      {@const Pane = ChatPane}
      <Pane
        chatId={chatId}
        onSend={handleSend}
        onRegenerate={handleRegenerate}
        onEdit={handleEdit}
        {workspaceId}
      />
    {/if}
  {:else}
    <div class="flex-1 flex flex-col items-center justify-center px-4">
      {#if mounted}
        <h1
          class="font-headline font-bold text-[28px] sm:text-[32px] tracking-tight text-center mb-6"
          style="color: var(--quip-text)"
        >
          {$t('home.greeting')}
        </h1>

        {#if $selectedWorkspace}
          <a
            href={`/workspace/${$selectedWorkspace.id}`}
            class="quip-theme-hover mb-3 text-[11.5px] px-3 py-1 rounded-full transition-colors"
            style="color: var(--quip-text-dim); border: 1px solid var(--quip-border)"
          >
            {$t('workspace.label')}: {$selectedWorkspace.name}
          </a>
        {/if}

        <div class="w-full max-w-3xl">
          <ChatInput onSend={handleSend} chatId={chatId} {workspaceId} variant="start" />
        </div>

        <p class="text-[11px] mt-3.5 text-center" style="color: var(--quip-text-muted)">{$t('home.disclaimer')}</p>
      {/if}
    </div>
  {/if}
</div>
