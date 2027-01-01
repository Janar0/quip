<script lang="ts">
  import type { ToolExecution } from '$lib/stores/sandbox';
  import { untilFound } from '$lib/actions/until-found';
  import { t } from 'svelte-i18n';
  import ToolExecutionBlock, { formatToolLabel, parseToolArgs } from './ToolExecutionBlock.svelte';

  let { executions, chatId }: { executions: ToolExecution[]; chatId: string } = $props();

  function execHasError(exec: ToolExecution): boolean {
    const r = exec.result as Record<string, unknown> | undefined;
    return exec.status === 'error' || !!r?.error || ((r?.exit_code as number) ?? 0) !== 0;
  }

  let isRunning = $derived(executions.some((e) => e.status === 'running'));
  let isError = $derived(!isRunning && executions.some(execHasError));
  let isSuccess = $derived(!isRunning && !isError && executions.every((e) => e.status === 'completed'));

  let manualExpanded = $state<boolean | null>(null);
  let expanded = $derived(manualExpanded ?? isError);

  let primaryExecution = $derived.by(() => {
    const running = executions.findLast((e) => e.status === 'running');
    if (running) return running;
    const nonSkill = executions.findLast((e) => e.name !== 'load_skill');
    return nonSkill ?? executions[executions.length - 1];
  });

  let summaryLabel = $derived.by(() => {
    if (!primaryExecution) return $t('tools.usedTools');
    return formatToolLabel(primaryExecution.name, parseToolArgs(primaryExecution.arguments), $t);
  });
</script>

{#if executions.length === 1}
  <ToolExecutionBlock execution={executions[0]} {chatId} />
{:else if executions.length > 1}
  <div class="quip-activity-quiet">
    <button
      type="button"
      class="quip-activity-quiet-trigger"
      aria-expanded={expanded}
      onclick={() => (manualExpanded = !expanded)}
    >
      <span class="flex-shrink-0 w-3.5 h-3.5 flex items-center justify-center">
        {#if isRunning}
          <span class="spinner-ring" style="width: 10px; height: 10px; border-width: 1.5px"></span>
        {:else if isError}
          <svg class="w-3.5 h-3.5" viewBox="0 0 24 24" fill="none" stroke="var(--quip-error)" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M18 6L6 18M6 6l12 12"/></svg>
        {:else if isSuccess}
          <svg class="w-3.5 h-3.5 opacity-70" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"><path d="M14.7 6.3a1 1 0 000 1.4l1.6 1.6a1 1 0 001.4 0l3.77-3.77a6 6 0 01-7.94 7.94l-6.91 6.91a2.12 2.12 0 01-3-3l6.91-6.91a6 6 0 017.94-7.94l-3.76 3.76z"/></svg>
        {:else}
          <span class="block w-1.5 h-1.5 rounded-full opacity-60" style="background: var(--quip-text-muted)"></span>
        {/if}
      </span>

      <span class="min-w-0 truncate text-[12.5px]">{summaryLabel}</span>

      <span class="text-subtle shrink-0" aria-hidden="true">·</span>
      <span class="text-[11.5px] text-subtle shrink-0">{$t('tools.steps', { values: { count: executions.length } })}</span>

      <svg
        class="w-[13px] h-[13px] flex-shrink-0 opacity-60"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        stroke-width="1.75"
        stroke-linecap="round"
        stroke-linejoin="round"
        style="transition: transform var(--quip-d-2) var(--quip-ease-out); transform: rotate({expanded ? 90 : 0}deg)"
      >
        <path d="M9 5l7 7-7 7" />
      </svg>
    </button>

    <div
      class="quip-disclosure {expanded ? 'is-open' : ''}"
      use:untilFound={{ open: expanded, onReveal: () => (manualExpanded = true) }}
    >
      <div class="quip-disclosure-inner">
        <div class="quip-activity-quiet-body space-y-0.5">
          {#each executions as execution (execution.id)}
            <ToolExecutionBlock {execution} {chatId} embedded={true} />
          {/each}
        </div>
      </div>
    </div>
  </div>
{/if}
