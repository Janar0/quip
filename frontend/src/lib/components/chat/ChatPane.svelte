<script lang="ts">
  import type { Snippet } from 'svelte';
  import { t } from 'svelte-i18n';
  import { fade } from 'svelte/transition';
  import { D2, easeOut, prm } from '$lib/motion';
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
    startMode?: boolean;
    startHeader?: Snippet;
    startFooter?: Snippet;
  }
  let {
    chatId,
    workspaceId,
    onSend,
    onRegenerate,
    onEdit,
    loading = false,
    startMode = false,
    startHeader,
    startFooter,
  }: Props = $props();

  let composerDockEl = $state<HTMLDivElement>();
  let prevStartMode: boolean | undefined;
  let pendingComposerTop: number | null = null;

  // Capture composer vertical position right before startMode flips true -> false
  // so the exact same ChatInput DOM node glides smoothly from center to bottom.
  $effect.pre(() => {
    const isStart = startMode;
    if (prevStartMode === true && !isStart && composerDockEl) {
      pendingComposerTop = composerDockEl.getBoundingClientRect().top;
    } else if (prevStartMode === false && isStart) {
      pendingComposerTop = null;
    }
    prevStartMode = isStart;
  });

  $effect(() => {
    const isStart = startMode;
    if (!isStart && pendingComposerTop !== null && composerDockEl && typeof composerDockEl.animate === 'function') {
      const fromTop = pendingComposerTop;
      pendingComposerTop = null;
      const toTop = composerDockEl.getBoundingClientRect().top;
      const deltaY = fromTop - toTop;
      const duration = prm(360);
      if (Math.abs(deltaY) > 4 && duration > 0) {
        composerDockEl.animate(
          [
            { transform: `translateY(${deltaY}px)` },
            { transform: 'translateY(0)' },
          ],
          { duration, easing: 'cubic-bezier(0.22, 1, 0.36, 1)' },
        );
      }
    }
  });

  function handleWindowKeydown(event: KeyboardEvent) {
    if (event.key === 'Escape' && ($activeDrawer === 'artifacts' || $activeDrawer === 'files')) closeDrawer();
  }
</script>

<svelte:window onkeydown={handleWindowKeydown} />

<div class="quip-chat-pane relative flex flex-1 min-h-0 overflow-hidden">
  <div class="quip-start-halo {startMode ? 'is-active' : ''}" aria-hidden="true"></div>
  <div class="relative z-10 flex flex-col flex-1 min-w-0">
    {#if startMode}
      <div class="flex-1 flex flex-col items-center justify-end px-4 pb-6">
        {@render startHeader?.()}
      </div>
    {:else if loading}
      <div class="flex-1 flex items-center justify-center">
        <div class="w-6 h-6 border-2 border-outline rounded-full animate-spin" style="border-top-color: var(--quip-text-dim)"></div>
      </div>
    {:else}
      <div class="flex-1 min-h-0 flex flex-col" in:fade={{ duration: D2, easing: easeOut }}>
        <MessageList {onRegenerate} {onEdit} />
      </div>
    {/if}

    <div bind:this={composerDockEl} class="shrink-0 w-full">
      <ChatInput {onSend} {chatId} {workspaceId} variant={startMode ? 'start' : 'chat'} />
    </div>

    {#if startMode}
      <div class="flex-1 flex flex-col items-center justify-start px-4 pt-2">
        {@render startFooter?.()}
      </div>
    {/if}
  </div>

  {#if !startMode && $activeDrawer === 'artifacts'}
    <aside
      class="quip-chat-drawer quip-chat-drawer--artifacts relative z-20 flex flex-col"
      aria-label={$t('artifacts.panelLabel')}
    >
      <ArtifactPanel />
    </aside>
  {:else if !startMode && $activeDrawer === 'files' && workspaceId}
    <aside
      class="quip-chat-drawer quip-chat-drawer--files relative z-20 flex flex-col"
      aria-label={$t('workspace.files')}
    >
      <WorkspaceFilesPanel {workspaceId} {chatId} />
    </aside>
  {/if}
</div>
