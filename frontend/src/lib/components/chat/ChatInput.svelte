<script module lang="ts">
  let nextComposerId = 0;
</script>

<script lang="ts">
  import { onMount, tick } from 'svelte';
  import { t } from 'svelte-i18n';
  import { toast } from 'svelte-sonner';
  import { fade } from 'svelte/transition';
  import { D1 } from '$lib/motion';
  import { isStreaming, newChatSignal, researchEnabled } from '$lib/stores/chat';
  import { stopGeneration } from '$lib/api/chats';
  import { uploadFiles, deleteFile, type UploadedFile } from '$lib/api/files';
  import ModelSelector from './ModelSelector.svelte';

  const composerUid = ++nextComposerId;
  const attachLabelId = `composer-attach-label-${composerUid}`;
  const attachHintId = `composer-attach-hint-${composerUid}`;
  const researchLabelId = `composer-research-label-${composerUid}`;
  const researchHintId = `composer-research-hint-${composerUid}`;

  let {
    onSend,
    chatId,
    workspaceId,
    variant = 'chat',
  }: {
    onSend: (text: string, fileIds: string[], uploadedFiles: UploadedFile[], modeHint?: 'search' | 'research') => void;
    chatId?: string;
    workspaceId?: string;
    variant?: 'chat' | 'start';
  } = $props();

  let text = $state('');
  let deepResearch = $state(false);
  let plusMenuOpen = $state(false);
  let textareaEl: HTMLTextAreaElement;
  let fileInputEl: HTMLInputElement;
  let plusMenuWrapperEl = $state<HTMLDivElement | undefined>();
  let isDragOver = $state(false);
  let dragCounter = 0;

  function isCoarsePointer(): boolean {
    return typeof window !== 'undefined'
      && typeof window.matchMedia === 'function'
      && window.matchMedia('(pointer: coarse)').matches;
  }

  function focusTextarea() {
    if (!textareaEl || isCoarsePointer()) return;
    const active = document.activeElement;
    if (active instanceof Element && active !== document.body && active !== textareaEl) {
      if (active.closest('[role="dialog"], dialog')) return;
    }
    textareaEl.focus({ preventScroll: true });
  }

  onMount(() => {
    focusTextarea();
    tick().then(focusTextarea);
  });

  // Auto-focus when entering a new chat, switching chats, or returning to the start screen.
  $effect(() => {
    void chatId;
    void variant;
    void $newChatSignal;
    tick().then(focusTextarea);
  });

  // Let desktop users start typing immediately without clicking inside the composer first.
  function handleGlobalTypeToFocus(e: KeyboardEvent) {
    if (!textareaEl || e.defaultPrevented || e.ctrlKey || e.metaKey || e.altKey) return;
    if (e.key.length !== 1) return;
    if (e.key === '/' || e.key === '?') return;
    const target = e.target instanceof HTMLElement ? e.target : null;
    if (
      target && (
        target.tagName === 'INPUT'
        || target.tagName === 'TEXTAREA'
        || target.tagName === 'SELECT'
        || target.isContentEditable
        || target.closest('[role="dialog"], dialog, [role="menu"], [popover]')
      )
    ) {
      return;
    }
    if (e.key === ' ' && target && target.closest('button, a, summary, [role="button"]')) {
      return;
    }
    textareaEl.focus({ preventScroll: true });
  }

  function handleShellClick(e: MouseEvent) {
    const target = e.target instanceof Element ? e.target : null;
    if (target?.closest('button, a, input, textarea, [role="menu"], [popover]')) return;
    textareaEl?.focus();
  }

  interface AttachedFile {
    _id: number;
    file: File;
    preview?: string;
    uploading: boolean;
    uploaded?: UploadedFile;
    error?: string;
  }

  let _nextId = 0;
  let attachedFiles = $state<AttachedFile[]>([]);

  // Cleanup ObjectURLs when component unmounts
  $effect(() => {
    return () => {
      for (const att of attachedFiles) {
        if (att.preview) URL.revokeObjectURL(att.preview);
      }
    };
  });

  // Auto-resize textarea (fallback when CSS field-sizing: content is unsupported)
  $effect(() => {
    void text;
    if (typeof CSS !== 'undefined' && CSS.supports?.('field-sizing', 'content')) return;
    if (textareaEl) {
      textareaEl.style.height = 'auto';
      textareaEl.style.height = Math.max(34, Math.min(textareaEl.scrollHeight, 200)) + 'px';
    }
  });

  function isImageFile(file: File): boolean {
    return file.type.startsWith('image/');
  }

  async function addFiles(files: FileList | File[]) {
    const fileArray = Array.from(files);
    if (!fileArray.length) return;

    const batchIds: number[] = [];
    const newAttachments: AttachedFile[] = fileArray.map((file) => {
      const id = _nextId++;
      batchIds.push(id);
      const att: AttachedFile = { _id: id, file, uploading: true };
      if (isImageFile(file)) {
        att.preview = URL.createObjectURL(file);
      }
      return att;
    });

    attachedFiles = [...attachedFiles, ...newAttachments];

    try {
      const uploaded = await uploadFiles(fileArray, chatId, workspaceId);
      attachedFiles = attachedFiles.map((att) => {
        const batchIdx = batchIds.indexOf(att._id);
        if (batchIdx < 0) return att;
        if (batchIdx < uploaded.length) {
          return { ...att, uploading: false, uploaded: uploaded[batchIdx] };
        }
        return { ...att, uploading: false, error: 'Upload failed' };
      });
    } catch {
      toast.error($t('chat.uploadFailed'));
      attachedFiles = attachedFiles.map((att) =>
        batchIds.includes(att._id) && att.uploading ? { ...att, uploading: false, error: 'Upload failed' } : att,
      );
    }
  }

  async function removeAttachment(index: number) {
    const att = attachedFiles[index];
    if (att.preview) URL.revokeObjectURL(att.preview);
    if (att.uploaded) {
      deleteFile(att.uploaded.id).catch(() => {});
    }
    attachedFiles = attachedFiles.filter((_, i) => i !== index);
  }

  function handleFileSelect(e: Event) {
    const input = e.target as HTMLInputElement;
    if (input.files?.length) {
      addFiles(input.files);
      input.value = '';
    }
  }

  // Window-level drag-and-drop
  $effect(() => {
    function onDragEnter(e: DragEvent) {
      if (e.dataTransfer?.types.includes('Files')) {
        e.preventDefault();
        dragCounter++;
        isDragOver = true;
      }
    }
    function onDragOver(e: DragEvent) {
      if (e.dataTransfer?.types.includes('Files')) {
        e.preventDefault();
      }
    }
    function onDragLeave() {
      dragCounter--;
      if (dragCounter <= 0) {
        dragCounter = 0;
        isDragOver = false;
      }
    }
    function onDrop(e: DragEvent) {
      e.preventDefault();
      dragCounter = 0;
      isDragOver = false;
      if (e.dataTransfer?.files?.length) {
        addFiles(e.dataTransfer.files);
      }
    }

    document.addEventListener('dragenter', onDragEnter);
    document.addEventListener('dragover', onDragOver);
    document.addEventListener('dragleave', onDragLeave);
    document.addEventListener('drop', onDrop);

    return () => {
      document.removeEventListener('dragenter', onDragEnter);
      document.removeEventListener('dragover', onDragOver);
      document.removeEventListener('dragleave', onDragLeave);
      document.removeEventListener('drop', onDrop);
    };
  });

  // Close + popover on Escape or outside mousedown
  $effect(() => {
    if (!plusMenuOpen) return;
    if (!$researchEnabled) {
      plusMenuOpen = false;
      return;
    }
    function onDocMousedown(e: MouseEvent) {
      if (plusMenuWrapperEl && !plusMenuWrapperEl.contains(e.target as Node)) {
        plusMenuOpen = false;
      }
    }
    function onDocKeydown(e: KeyboardEvent) {
      if (e.key === 'Escape') {
        e.preventDefault();
        plusMenuOpen = false;
      }
    }
    document.addEventListener('mousedown', onDocMousedown);
    document.addEventListener('keydown', onDocKeydown);
    return () => {
      document.removeEventListener('mousedown', onDocMousedown);
      document.removeEventListener('keydown', onDocKeydown);
    };
  });

  function handlePlusClick() {
    if ($researchEnabled) {
      plusMenuOpen = !plusMenuOpen;
    } else {
      fileInputEl.click();
    }
  }

  function handleAttachFromMenu() {
    plusMenuOpen = false;
    fileInputEl.click();
  }

  function handleDeepResearchFromMenu() {
    deepResearch = true;
    plusMenuOpen = false;
  }

  function handlePaste(e: ClipboardEvent) {
    const items = e.clipboardData?.items;
    if (!items) return;

    const imageFiles: File[] = [];
    for (const item of items) {
      if (item.kind === 'file' && item.type.startsWith('image/')) {
        const file = item.getAsFile();
        if (file) imageFiles.push(file);
      }
    }
    if (imageFiles.length) {
      e.preventDefault();
      addFiles(imageFiles);
    }
  }

  function handleSubmit(e: Event) {
    e.preventDefault();
    const trimmed = text.trim();
    const hasFiles = attachedFiles.some((a) => a.uploaded);
    if ((!trimmed && !hasFiles) || $isStreaming) return;
    if (attachedFiles.some((a) => a.error)) return;
    if (attachedFiles.some((a) => a.uploading)) return;

    const uploaded = attachedFiles
      .filter((a) => a.uploaded)
      .map((a) => a.uploaded!);
    const fileIds = uploaded.map((u) => u.id);
    const enabledMode = deepResearch && $researchEnabled ? 'research' : undefined;
    onSend(trimmed || ' ', fileIds, uploaded, enabledMode);
    deepResearch = false;
    plusMenuOpen = false;

    for (const att of attachedFiles) {
      if (att.preview) URL.revokeObjectURL(att.preview);
    }
    text = '';
    attachedFiles = [];
    queueMicrotask(() => focusTextarea());
  }

  function handleKeydown(e: KeyboardEvent) {
    if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) {
      e.preventDefault();
      handleSubmit(e);
    }
  }

  type FileIconKind = 'image' | 'video' | 'pdf' | 'doc' | 'sheet' | 'file';

  function getFileIcon(file: File): FileIconKind {
    if (file.type.startsWith('image/')) return 'image';
    if (file.type.startsWith('video/')) return 'video';
    if (file.type === 'application/pdf') return 'pdf';
    if (file.type.includes('word') || file.type.includes('docx')) return 'doc';
    if (file.type.includes('csv') || file.type.includes('spreadsheet')) return 'sheet';
    return 'file';
  }

  function formatSize(bytes: number): string {
    if (bytes < 1024) return bytes + ' B';
    if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + ' KB';
    return (bytes / (1024 * 1024)).toFixed(1) + ' MB';
  }
</script>

<svelte:window onkeydown={handleGlobalTypeToFocus} />

{#if isDragOver}
  <div
    class="fixed inset-0 z-50 bg-elevated/5 border-2 border-dashed border-outline/40 pointer-events-none flex items-center justify-center"
    transition:fade={{ duration: D1 }}
  >
    <span class="text-lg text-muted">{$t('chat.dropFiles')}</span>
  </div>
{/if}

<form
  onsubmit={handleSubmit}
  class="relative px-4 pb-4 pt-2 {variant === 'start' ? 'quip-home-composer' : ''}"
  aria-label="Chat input"
>
  <div class="max-w-3xl mx-auto">
    <!-- svelte-ignore a11y_click_events_have_key_events -->
    <!-- svelte-ignore a11y_no_static_element_interactions -->
    <div
      class="quip-composer-shell rounded-[26px] cursor-text {$isStreaming && variant === 'chat' ? 'is-streaming' : ''}"
      onclick={handleShellClick}
    >
      <!-- Attachment preview strip -->
      {#if attachedFiles.length > 0}
        <div class="flex gap-2 px-3.5 pt-3 pb-1 overflow-x-auto">
          {#each attachedFiles as att, i}
            <div class="relative group flex-shrink-0">
              {#if att.preview}
                <div class="w-16 h-16 rounded-lg overflow-hidden border border-outline/40 bg-elevated">
                  <img src={att.preview} alt={att.file.name} class="w-full h-full object-cover" />
                  {#if att.uploading}
                    <div class="absolute inset-0 bg-black/50 flex items-center justify-center rounded-lg">
                      <div class="w-5 h-5 border-2 border-white/50 border-t-white rounded-full animate-spin"></div>
                    </div>
                  {/if}
                  {#if att.error}
                    <div class="absolute inset-0 bg-red-500/50 flex items-center justify-center rounded-lg">
                      <svg class="w-5 h-5 text-white" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="10"/><line x1="15" y1="9" x2="9" y2="15"/><line x1="9" y1="9" x2="15" y2="15"/></svg>
                    </div>
                  {/if}
                </div>
              {:else}
                {@const iconKind = getFileIcon(att.file)}
                <div class="flex items-center gap-2 px-3 py-2 rounded-lg border border-outline/40 bg-elevated max-w-48">
                  <svg class="w-4 h-4 shrink-0" style="color: var(--quip-text-dim);" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                    {#if iconKind === 'image'}
                      <rect x="3" y="3" width="18" height="18" rx="2"/><circle cx="8.5" cy="8.5" r="1.5"/><path d="m21 15-5-5L5 21"/>
                    {:else if iconKind === 'video'}
                      <rect x="2" y="4" width="20" height="16" rx="2"/><polygon points="10 9 15 12 10 15 10 9"/>
                    {:else if iconKind === 'pdf'}
                      <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/><path d="M9 15h6"/><path d="M9 11h3"/>
                    {:else if iconKind === 'doc'}
                      <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/><line x1="8" y1="13" x2="16" y2="13"/><line x1="8" y1="17" x2="14" y2="17"/>
                    {:else if iconKind === 'sheet'}
                      <rect x="3" y="3" width="18" height="18" rx="2"/><line x1="3" y1="9" x2="21" y2="9"/><line x1="3" y1="15" x2="21" y2="15"/><line x1="9" y1="3" x2="9" y2="21"/>
                    {:else}
                      <path d="M21.44 11.05l-9.19 9.19a6 6 0 0 1-8.49-8.49l9.19-9.19a4 4 0 0 1 5.66 5.66l-9.2 9.19a2 2 0 0 1-2.83-2.83l8.49-8.48"/>
                    {/if}
                  </svg>
                  <div class="min-w-0 flex-1">
                    <div class="text-xs font-medium truncate text-foreground">{att.file.name}</div>
                    <div class="text-[10px] text-muted">{formatSize(att.file.size)}</div>
                  </div>
                  {#if att.uploading}
                    <div class="w-4 h-4 border-2 border-outline border-t-foreground rounded-full animate-spin flex-shrink-0"></div>
                  {/if}
                  {#if att.error}
                    <svg class="w-4 h-4 shrink-0" style="color: var(--quip-error);" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="10"/><line x1="15" y1="9" x2="9" y2="15"/><line x1="9" y1="9" x2="15" y2="15"/></svg>
                  {/if}
                </div>
              {/if}
              <button
                type="button"
                class="absolute -top-1.5 -right-1.5 w-5 h-5 rounded-full bg-elevated border border-outline flex items-center justify-center opacity-0 group-hover:opacity-100 transition-opacity text-foreground hover:bg-red-500 hover:text-white"
                onclick={() => removeAttachment(i)}
                aria-label="Remove attachment"
              >
                <svg class="w-3 h-3" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg>
              </button>
            </div>
          {/each}
        </div>
      {/if}

      <!-- Active mode chip (only when Deep Research is explicitly enabled) -->
      {#if deepResearch && $researchEnabled}
        <div class="flex items-center gap-1.5 px-3.5 pt-2.5 pb-0 min-w-0">
          <div
            class="inline-flex items-center gap-1.5 h-7 pl-2.5 pr-1.5 rounded-full text-xs font-medium min-w-0 max-w-full"
            style="background: var(--quip-bg-elevated); border: 1px solid var(--quip-border-strong); color: var(--quip-text);"
          >
            <svg class="w-3.5 h-3.5 shrink-0" style="color: var(--quip-text-dim);" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
              <circle cx="11" cy="11" r="7"/>
              <path d="m21 21-4.35-4.35"/>
            </svg>
            <span class="truncate min-w-0">{$t('research.mode')}</span>
            <button
              type="button"
              class="inline-flex items-center justify-center w-4 h-4 shrink-0 rounded-full transition-colors quip-theme-hover cursor-pointer"
              style="color: var(--quip-text-dim);"
              onclick={() => (deepResearch = false)}
              aria-label={$t('common.close')}
              title={$t('common.close')}
              disabled={$isStreaming}
            >
              <svg class="w-3 h-3" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                <line x1="18" y1="6" x2="6" y2="18"/>
                <line x1="6" y1="6" x2="18" y2="18"/>
              </svg>
            </button>
          </div>
        </div>
      {/if}

      <!-- Single-row composer bar (auto-expands vertically for multiline prompts) -->
      <div class="flex items-end gap-2 px-2.5 py-2">
        <!-- + button (opens popover when researchEnabled, direct file picker otherwise) -->
        <div class="relative shrink-0 flex items-center h-[34px]" bind:this={plusMenuWrapperEl}>
          <button
            type="button"
            class="quip-composer-plus-btn"
            onclick={handlePlusClick}
            title={$researchEnabled ? $t('chat.addMenu') : $t('chat.attach')}
            aria-label={$researchEnabled ? $t('chat.addMenu') : $t('chat.attach')}
            aria-haspopup={$researchEnabled ? 'menu' : undefined}
            aria-expanded={$researchEnabled ? plusMenuOpen : undefined}
            disabled={$isStreaming}
          >
            <svg class="w-[18px] h-[18px]" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
              <line x1="12" y1="5" x2="12" y2="19"/>
              <line x1="5" y1="12" x2="19" y2="12"/>
            </svg>
          </button>
          {#if plusMenuOpen && $researchEnabled}
            <div
              class="quip-composer-popover absolute bottom-full left-0 mb-2 w-64 flex flex-col gap-0.5"
              role="menu"
              aria-label={$t('chat.addMenu')}
            >
              <button
                type="button"
                role="menuitem"
                aria-labelledby={attachLabelId}
                aria-describedby={attachHintId}
                class="flex items-start gap-2.5 w-full px-2.5 py-2 rounded-[10px] text-left transition-colors quip-theme-hover cursor-pointer"
                onclick={handleAttachFromMenu}
              >
                <svg class="w-4 h-4 mt-0.5 shrink-0" style="color: var(--quip-text-dim);" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                  <path d="M21.44 11.05l-9.19 9.19a6 6 0 01-8.49-8.49l9.19-9.19a4 4 0 015.66 5.66l-9.2 9.19a2 2 0 01-2.83-2.83l8.49-8.48"/>
                </svg>
                <span class="min-w-0 flex flex-col">
                  <span id={attachLabelId} class="text-[13px] font-medium leading-tight text-foreground">{$t('chat.attach')}</span>
                  <span id={attachHintId} class="text-[11px] leading-tight mt-0.5 text-muted">{$t('chat.attachFilesHint')}</span>
                </span>
              </button>
              <button
                type="button"
                role="menuitem"
                aria-labelledby={researchLabelId}
                aria-describedby={researchHintId}
                class="flex items-start gap-2.5 w-full px-2.5 py-2 rounded-[10px] text-left transition-colors quip-theme-hover cursor-pointer"
                onclick={handleDeepResearchFromMenu}
              >
                <svg class="w-4 h-4 mt-0.5 shrink-0" style="color: var(--quip-text-dim);" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                  <circle cx="11" cy="11" r="7"/>
                  <path d="m21 21-4.35-4.35"/>
                </svg>
                <span class="min-w-0 flex flex-col">
                  <span id={researchLabelId} class="text-[13px] font-medium leading-tight text-foreground">{$t('research.mode')}</span>
                  <span id={researchHintId} class="text-[11px] leading-tight mt-0.5 text-muted">{$t('research.modeHint')}</span>
                </span>
              </button>
            </div>
          {/if}
        </div>

        <input
          type="file"
          multiple
          class="hidden"
          bind:this={fileInputEl}
          onchange={handleFileSelect}
          accept="*/*"
        />

        <!-- Textarea -->
        <textarea
          id="chat-input"
          rows="1"
          class="quip-composer-textarea flex-1 min-w-0 max-h-[200px] resize-none bg-transparent border-none focus:outline-none text-sm leading-[22px] py-[6px]"
          style="color: var(--quip-text); --tw-placeholder-opacity: 1"
          placeholder={isDragOver ? $t('chat.dropFiles') : (variant === 'chat' ? $t('chat.replyPlaceholder') : $t('home.startChat'))}
          bind:value={text}
          bind:this={textareaEl}
          onkeydown={handleKeydown}
          onpaste={handlePaste}
        ></textarea>

        <!-- Model selector & Send / Stop -->
        <div class="flex items-center gap-1 min-w-0 h-[34px] max-w-[190px] sm:max-w-[230px]">
          <ModelSelector variant="composer" />
          {#if $isStreaming}
            <button
              type="button"
              class="quip-send-btn"
              onclick={stopGeneration}
              title={$t('chat.stopGeneration')}
              aria-label={$t('chat.stopGeneration')}
            >
              <svg class="w-3.5 h-3.5" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><rect x="6" y="6" width="12" height="12" rx="2"/></svg>
            </button>
          {:else}
            <button
              type="submit"
              class="quip-send-btn"
              disabled={(!text.trim() && !attachedFiles.some((a) => a.uploaded)) || attachedFiles.some((a) => a.uploading || a.error)}
              aria-label={$t('chat.sendMessage')}
            >
              <svg class="w-4 h-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.25" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 19V5M5 12l7-7 7 7"/></svg>
            </button>
          {/if}
        </div>
      </div>
    </div>
  </div>
</form>
