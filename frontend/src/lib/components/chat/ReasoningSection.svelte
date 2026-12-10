<script lang="ts">
  import { selectableHtml } from '$lib/actions/selectable-html';
  import { untilFound } from '$lib/actions/until-found';
  import { t } from 'svelte-i18n';
  import { isStreaming } from '$lib/stores/chat';

  let { reasoning, html }: { reasoning: string; html: string } = $props();
  let open = $state(false);

  let isThinking = $derived($isStreaming && reasoning.length > 0);
</script>

<div class="quip-activity-card mb-3">
  <button
    type="button"
    class="quip-activity-header cursor-pointer select-none"
    aria-expanded={open}
    onclick={() => (open = !open)}
  >
    <span class="flex-shrink-0 w-3.5 h-3.5 flex items-center justify-center">
      {#if isThinking}
        <span class="spinner-ring" style="width: 10px; height: 10px; border-width: 1.5px"></span>
      {:else}
        <svg class="w-3.5 h-3.5 text-subtle" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
          <circle cx="12" cy="12" r="9"/>
          <path d="M12 8v4l2.5 2.5"/>
        </svg>
      {/if}
    </span>

    <span class="flex-1 min-w-0 truncate text-[12px] text-foreground/90 font-medium">
      {isThinking ? $t('chat.thinking') : (open ? $t('chat.hideThinking') : $t('chat.showThinking'))}
    </span>

    <span class="quip-activity-badge">{reasoning.length} {$t('chat.chars')}</span>

    <svg
      class="w-3 h-3 flex-shrink-0 opacity-45"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      stroke-width="2.5"
      stroke-linecap="round"
      stroke-linejoin="round"
      style="transition: transform var(--quip-d-2) var(--quip-ease-out); transform: rotate({open ? 90 : 0}deg)"
    >
      <path d="M9 5l7 7-7 7" />
    </svg>
  </button>

  <div
    class="quip-disclosure {open ? 'is-open' : ''}"
    use:untilFound={{ open, onReveal: () => (open = true) }}
  >
    <div class="quip-disclosure-inner">
      <div class="quip-activity-body">
        <div class="text-sm break-words prose prose-invert prose-sm max-w-none text-muted" use:selectableHtml={html}></div>
      </div>
    </div>
  </div>
</div>
