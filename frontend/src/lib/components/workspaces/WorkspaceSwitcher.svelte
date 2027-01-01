<script lang="ts">
  import { goto } from '$app/navigation';
  import { t } from 'svelte-i18n';
  import { toast } from 'svelte-sonner';
  import {
    addWorkspace,
    selectWorkspace,
    selectedWorkspace,
    workspaces,
  } from '$lib/stores/workspaces';

  let { onchange }: { onchange?: () => void | Promise<void> } = $props();

  let open = $state(false);
  let creating = $state(false);
  let name = $state('');
  let saving = $state(false);
  let rootEl: HTMLDivElement;
  let triggerEl = $state<HTMLButtonElement | undefined>(undefined);
  let menuEl = $state<HTMLDivElement | undefined>(undefined);
  let menuStyle = $state('');

  function portal(node: HTMLElement) {
    document.body.appendChild(node);
    return { destroy: () => { if (node.parentNode) node.parentNode.removeChild(node); } };
  }

  function placeMenu() {
    if (!triggerEl) return;
    const rect = triggerEl.getBoundingClientRect();
    const viewportWidth = window.innerWidth;
    const width = Math.max(0, Math.min(Math.max(rect.width, 280), viewportWidth - 16));
    const left = Math.max(8, Math.min(viewportWidth - width - 8, rect.left + rect.width / 2 - width / 2));
    const gap = 8;
    const spaceAbove = Math.max(0, rect.top - gap - 8);
    const spaceBelow = Math.max(0, window.innerHeight - rect.bottom - gap - 8);
    const opensAbove = spaceAbove > spaceBelow;
    const available = opensAbove ? spaceAbove : spaceBelow;
    const maxHeight = Math.min(360, available);
    const top = opensAbove ? rect.top - gap - maxHeight : rect.bottom + gap;
    menuStyle = `top: ${Math.round(top)}px; left: ${Math.round(left)}px; width: ${Math.round(width)}px; max-height: ${Math.round(maxHeight)}px;`;
  }

  function toggleMenu() {
    open = !open;
  }

  $effect(() => {
    if (!open) return;
    placeMenu();
    function onDocumentMouseDown(event: MouseEvent) {
      const target = event.target as Node;
      if (rootEl && !rootEl.contains(target) && !menuEl?.contains(target)) open = false;
    }
    function onKeydown(event: KeyboardEvent) {
      if (event.key === 'Escape') open = false;
    }
    document.addEventListener('mousedown', onDocumentMouseDown);
    document.addEventListener('keydown', onKeydown);
    window.addEventListener('resize', placeMenu);
    window.addEventListener('scroll', placeMenu, true);
    return () => {
      document.removeEventListener('mousedown', onDocumentMouseDown);
      document.removeEventListener('keydown', onKeydown);
      window.removeEventListener('resize', placeMenu);
      window.removeEventListener('scroll', placeMenu, true);
    };
  });

  async function choose(id: string) {
    selectWorkspace(id);
    open = false;
    await onchange?.();
    await goto(`/workspace/${id}`);
  }

  async function create() {
    const trimmed = name.trim();
    if (!trimmed || saving) return;
    saving = true;
    try {
      const workspace = await addWorkspace({ name: trimmed });
      name = '';
      creating = false;
      open = false;
      await onchange?.();
      await goto(`/workspace/${workspace.id}`);
    } catch {
      toast.error($t('workspace.createError'));
    } finally {
      saving = false;
    }
  }
</script>

<div class="relative px-3 pb-1.5" bind:this={rootEl}>
  <button
    type="button"
    class="quip-workspace-trigger group"
    bind:this={triggerEl}
    aria-haspopup="dialog"
    aria-expanded={open}
    onclick={toggleMenu}
  >
    <span class="quip-workspace-avatar" aria-hidden="true">
      {($selectedWorkspace?.name ?? 'W').slice(0, 1).toUpperCase()}
    </span>
    <span class="min-w-0 flex-1 flex items-center gap-1.5">
      <span class="sr-only">{$t('workspace.label')}</span>
      <span class="truncate text-[13.5px] font-medium" style="color: var(--quip-text)">{$selectedWorkspace?.name ?? $t('common.loading')}</span>
    </span>
    <svg
      class="w-3.5 h-3.5 shrink-0 opacity-55 group-hover:opacity-90 transition-opacity"
      style="color: var(--quip-text-dim)"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      stroke-width="2"
      stroke-linecap="round"
      stroke-linejoin="round"
      aria-hidden="true"
    >
      <path d="m7 15 5 5 5-5" />
      <path d="m7 9 5-5 5 5" />
    </svg>
  </button>

  {#if open}
    <div
      class="quip-workspace-menu"
      bind:this={menuEl}
      style={menuStyle}
      role="dialog"
      aria-label={$t('workspace.label')}
      use:portal
    >
      <div class="px-2.5 pt-1 pb-1.5 text-[10px] font-semibold uppercase tracking-[0.12em]" style="color: var(--quip-text-muted)">
        {$t('workspace.label')}
      </div>
      {#each $workspaces as workspace (workspace.id)}
        {@const isSelected = workspace.id === $selectedWorkspace?.id}
        <button
          type="button"
          class="quip-theme-hover w-full flex items-center gap-2.5 rounded-lg px-2 py-1.5 text-left text-[13px] transition-colors {isSelected ? 'quip-theme-selected font-medium' : ''}"
          onclick={() => choose(workspace.id)}
        >
          <span class="quip-workspace-avatar quip-workspace-avatar-sm" aria-hidden="true">
            {workspace.name.slice(0, 1).toUpperCase()}
          </span>
          <span class="truncate flex-1" style="color: var(--quip-text)">{workspace.name}</span>
          {#if workspace.is_personal}
            <span
              class="text-[10px] px-1.5 py-0.5 rounded-md shrink-0"
              style="color: var(--quip-text-muted); background: var(--quip-hover)"
            >{$t('workspace.personal')}</span>
          {/if}
          {#if isSelected}
            <svg class="w-3.5 h-3.5 shrink-0" style="color: var(--quip-text)" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.25" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
              <polyline points="20 6 9 17 4 12" />
            </svg>
          {/if}
        </button>
      {/each}

      <div class="mt-1.5 pt-1.5 border-t" style="border-color: var(--quip-border)">
        {#if creating}
          <form class="flex gap-1.5 p-1" onsubmit={(event) => { event.preventDefault(); create(); }}>
            <input
              class="min-w-0 flex-1 rounded-lg px-2.5 py-1.5 text-xs bg-transparent focus:outline-none"
              style="border: 1px solid var(--quip-border-strong); color: var(--quip-text)"
              bind:value={name}
              placeholder={$t('workspace.namePlaceholder')}
              aria-label={$t('workspace.name')}
              maxlength="255"
            />
            <button
              class="quip-theme-hover px-2.5 text-xs rounded-lg font-medium"
              style="border: 1px solid var(--quip-border); color: var(--quip-text)"
              disabled={saving}
            >{saving ? '…' : '↵'}</button>
          </form>
        {:else}
          <button
            type="button"
            class="quip-theme-hover w-full flex items-center gap-2 px-2.5 py-1.5 rounded-lg text-left text-xs transition-colors"
            style="color: var(--quip-text-dim)"
            onclick={() => (creating = true)}
          >
            <svg class="w-3.5 h-3.5 shrink-0" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 5v14M5 12h14"/></svg>
            <span>{$t('workspace.new')}</span>
          </button>
        {/if}
      </div>
    </div>
  {/if}
</div>
