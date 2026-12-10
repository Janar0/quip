<script lang="ts">
  import { t } from 'svelte-i18n';

  let { open = false, onClose }: { open: boolean; onClose: () => void } = $props();

  const titleId = `shortcuts-dialog-title-${Math.random().toString(36).slice(2, 9)}`;
  let dialogEl = $state<HTMLDialogElement>();
  let closeBtn = $state<HTMLButtonElement>();

  const shortcuts = [
    { keys: ['/'], label: 'shortcuts.focusInput' },
    { keys: ['Ctrl', 'Shift', 'N'], label: 'shortcuts.newChat' },
    { keys: ['?'], label: 'shortcuts.showShortcuts' },
    { keys: ['Esc'], label: 'shortcuts.closeSidebar' },
    { keys: ['Enter'], label: 'shortcuts.sendMessage' },
    { keys: ['Shift', 'Enter'], label: 'shortcuts.newLine' },
  ];

  $effect(() => {
    if (!dialogEl) return;
    if (open) {
      if (!dialogEl.open) {
        if (typeof dialogEl.showModal === 'function') {
          dialogEl.showModal();
        } else {
          dialogEl.setAttribute('open', '');
        }
      }
      closeBtn?.focus();
    } else if (dialogEl.open) {
      if (typeof dialogEl.close === 'function') {
        dialogEl.close();
      } else {
        dialogEl.removeAttribute('open');
      }
    }
  });

  function handleCancel(e: Event) {
    e.preventDefault();
    onClose();
  }

  function handleClose() {
    if (open) onClose();
  }

  function handleDialogClick(event: MouseEvent) {
    if (!dialogEl || event.target !== dialogEl) return;
    if (typeof HTMLDialogElement !== 'undefined' && 'closedBy' in HTMLDialogElement.prototype) return;
    const rect = dialogEl.getBoundingClientRect();
    if (rect.width === 0 && rect.height === 0) return;
    const isDialogContent =
      rect.top <= event.clientY &&
      event.clientY <= rect.top + rect.height &&
      rect.left <= event.clientX &&
      event.clientX <= rect.left + rect.width;
    if (!isDialogContent) onClose();
  }
</script>

<dialog
  bind:this={dialogEl}
  {...({ closedby: 'any' } as Record<string, string>)}
  class="quip-dialog bg-panel border border-outline rounded-xl p-6 w-full max-w-sm space-y-4 shadow-xl"
  aria-labelledby={titleId}
  oncancel={handleCancel}
  onclose={handleClose}
  onclick={handleDialogClick}
>
  {#if open}
    <h3 id={titleId} class="text-lg font-semibold text-foreground">{$t('shortcuts.title')}</h3>
    <div class="space-y-2">
      {#each shortcuts as s}
        <div class="flex items-center justify-between text-sm">
          <span class="text-muted">{$t(s.label)}</span>
          <span class="flex gap-1">
            {#each s.keys as key}
              <kbd class="bg-elevated px-2 py-0.5 rounded text-xs font-mono text-foreground">{key}</kbd>
            {/each}
          </span>
        </div>
      {/each}
    </div>
    <button
      type="button"
      bind:this={closeBtn}
      class="w-full px-3 py-1.5 text-sm rounded-lg border border-outline text-muted hover:text-foreground transition-all active:scale-[0.98]"
      onclick={onClose}
    >
      {$t('common.cancel')}
    </button>
  {/if}
</dialog>
