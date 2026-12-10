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
  <div class="quip-activity-card">
    <button
      type="button"
      class="quip-activity-header cursor-pointer"
      aria-expanded={expanded}
      onclick={() => (manualExpanded = !expanded)}
    >
      <span class="flex-shrink-0 w-3.5 h-3.5 flex items-center justify-center">
        {#if isRunning}
          <span class="spinner-ring" style="width: 10px; height: 10px; border-width: 1.5px"></span>
        {:else if isError}
          <svg class="w-3.5 h-3.5" viewBox="0 0 24 24" fill="none" stroke="var(--quip-error)" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><path d="M18 6L6 18M6 6l12 12"/></svg>
        {:else if isSuccess}
          <svg class="w-3.5 h-3.5" viewBox="0 0 24 24" fill="none" stroke="var(--quip-success)" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><path d="M5 13l4 4L19 7"/></svg>
        {:else}
          <span class="block w-1.5 h-1.5 rounded-full" style="background: var(--quip-text-muted)"></span>
        {/if}
      </span>

      <span class="flex-1 min-w-0 truncate text-[12px] text-foreground/90 font-medium">{summaryLabel}</span>

      <span class="quip-activity-badge">{$t('tools.steps', { values: { count: executions.length } })}</span>

      <svg
        class="w-3 h-3 flex-shrink-0 opacity-45"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        stroke-width="2.5"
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
        <div class="quip-activity-body">
          <div class="quip-activity-timeline space-y-0.5">
            {#each executions as execution (execution.id)}
              <ToolExecutionBlock {execution} {chatId} embedded={true} />
            {/each}
          </div>
        </div>
      </div>
    </div>
  </div>
{/if}
