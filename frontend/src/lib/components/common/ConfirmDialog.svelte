<script lang="ts">
  import { t } from 'svelte-i18n';

  let {
    open = false,
    title = '',
    message = '',
    confirmLabel = '',
    onConfirm,
    onCancel,
  }: {
    open: boolean;
    title: string;
    message?: string;
    confirmLabel?: string;
    onConfirm: () => void;
    onCancel: () => void;
  } = $props();

  const titleId = `confirm-dialog-title-${Math.random().toString(36).slice(2, 9)}`;
  let dialogEl = $state<HTMLDialogElement>();
  let cancelBtn = $state<HTMLButtonElement>();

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
      cancelBtn?.focus();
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
    onCancel();
  }

  function handleClose() {
    if (open) onCancel();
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
    if (!isDialogContent) onCancel();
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
    <h3 id={titleId} class="text-lg font-semibold text-foreground">{title}</h3>
    {#if message}
      <p class="text-sm text-muted">{message}</p>
    {/if}
    <div class="flex justify-end gap-2">
      <button
        type="button"
        bind:this={cancelBtn}
        class="px-3 py-1.5 text-sm rounded-lg border border-outline text-muted hover:text-foreground transition-all active:scale-[0.97]"
        onclick={onCancel}
      >
        {$t('common.cancel')}
      </button>
      <button
        type="button"
        class="px-3 py-1.5 text-sm rounded-lg bg-red-600 text-white hover:bg-red-700 transition-all active:scale-[0.97]"
        onclick={onConfirm}
      >
        {confirmLabel || $t('confirm.delete')}
      </button>
    </div>
  {/if}
</dialog>
