<script lang="ts">
  import { t } from 'svelte-i18n';
  import type { UploadedFile } from '$lib/api/files';
  import MessageList from './MessageList.svelte';
  import ChatInput from './ChatInput.svelte';
  import ArtifactPanel from '$lib/components/artifacts/ArtifactPanel.svelte';
  import WorkspaceFilesPanel from '$lib/components/workspaces/WorkspaceFilesPanel.svelte';
  import { activeDrawer, closeDrawer } from '$lib/stores/drawer';

  interface Props {
    chatId: string | undefined;
    workspaceId?: string;
    onSend: (text: string, fileIds?: string[], uploadedFiles?: UploadedFile[], modeHint?: 'search' | 'research') => void | Promise<void>;
    onRegenerate?: (messageId: string) => void;
    onEdit?: (messageId: string, content: string) => void;
    loading?: boolean;
  }
  let { chatId, workspaceId, onSend, onRegenerate, onEdit, loading = false }: Props = $props();

  function handleWindowKeydown(event: KeyboardEvent) {
    if (event.key === 'Escape' && ($activeDrawer === 'artifacts' || $activeDrawer === 'files')) closeDrawer();
  }
</script>

<svelte:window onkeydown={handleWindowKeydown} />

<div class="quip-chat-pane relative flex flex-1 min-h-0 overflow-hidden">
  <div class="relative flex flex-col flex-1 min-w-0">
    {#if loading}
      <div class="flex-1 flex items-center justify-center">
        <div class="w-6 h-6 border-2 border-outline rounded-full animate-spin" style="border-top-color: var(--quip-text-dim)"></div>
      </div>
    {:else}
      <MessageList {onRegenerate} {onEdit} />
    {/if}
    <div class="shrink-0">
      <ChatInput {onSend} {chatId} {workspaceId} />
    </div>
  </div>
  {#if $activeDrawer === 'artifacts'}
    <aside
      class="quip-chat-drawer quip-chat-drawer--artifacts flex flex-col"
      aria-label={$t('artifacts.panelLabel')}
    >
      <ArtifactPanel />
    </aside>
  {:else if $activeDrawer === 'files' && workspaceId}
    <aside
      class="quip-chat-drawer quip-chat-drawer--files flex flex-col"
      aria-label={$t('workspace.files')}
    >
      <WorkspaceFilesPanel {workspaceId} {chatId} />
    </aside>
  {/if}
</div>
