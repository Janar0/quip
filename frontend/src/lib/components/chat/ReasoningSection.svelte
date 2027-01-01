<script lang="ts">
  import { selectableHtml } from '$lib/actions/selectable-html';
  import { untilFound } from '$lib/actions/until-found';
  import { t } from 'svelte-i18n';
  import { isStreaming } from '$lib/stores/chat';

  let {
    reasoning,
    html,
    active,
  }: { reasoning: string; html: string; active?: boolean } = $props();
  let open = $state(false);

  let isThinking = $derived(active ?? ($isStreaming && reasoning.length > 0));
</script>

<div class="quip-activity-quiet mb-2">
  <button
    type="button"
    class="quip-activity-quiet-trigger select-none"
    aria-expanded={open}
    onclick={() => (open = !open)}
  >
    <span class="flex-shrink-0 w-3.5 h-3.5 flex items-center justify-center">
      {#if isThinking}
        <span class="spinner-ring" style="width: 10px; height: 10px; border-width: 1.5px"></span>
      {:else}
        <svg class="w-3.5 h-3.5 opacity-70" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round">
          <circle cx="12" cy="12" r="9"/>
          <path d="M12 8v4l2.5 2.5"/>
        </svg>
      {/if}
    </span>

    <span class="min-w-0 truncate text-[12.5px]">
      {isThinking ? $t('chat.thinking') : (open ? $t('chat.hideThinking') : $t('chat.showThinking'))}
    </span>

    <span class="text-subtle shrink-0" aria-hidden="true">·</span>
    <span class="text-[11.5px] text-subtle shrink-0">{reasoning.length} {$t('chat.chars')}</span>

    <svg
      class="w-[13px] h-[13px] flex-shrink-0 opacity-60"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      stroke-width="1.75"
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
      <div class="quip-activity-quiet-body pb-1">
        <div class="text-sm break-words prose prose-sm max-w-none text-muted" use:selectableHtml={html}></div>
      </div>
    </div>
  </div>
</div>
