<script lang="ts">
  import type { ResearchRunStatus, ResearchSnapshotInfo, ResearchStatusInfo } from '$lib/stores/chat';
  import { steerChatRun } from '$lib/api/chat-runs';
  import SubAgentCard from '$lib/components/chat/SubAgentCard.svelte';
  import { t } from 'svelte-i18n';
  import { toast } from 'svelte-sonner';

  let {
    history,
    current,
    status = 'running',
    errors = [],
    truncated = false,
    subagents,
    chatId,
    runId,
    onStop,
  }: {
    history: ResearchStatusInfo[];
    current: ResearchStatusInfo;
    status?: ResearchRunStatus;
    errors?: { message: string }[];
    truncated?: boolean;
    subagents?: ResearchSnapshotInfo['subagents'];
    chatId?: string;
    runId?: string;
    onStop?: () => void;
  } = $props();

  let manualToggle = $state<boolean | null>(null);
  let steerText = $state('');
  let isSteering = $state(false);
  let isRunning = $derived(status === 'queued' || status === 'running' || status === 'cancelling');
  let isDone = $derived(!isRunning);
  let isError = $derived(status === 'failed' || status === 'interrupted');
  let isSynthesizing = $derived(current.phase === 'synthesizing');
  let expanded = $derived(manualToggle ?? isRunning);
  let showTimeline = $derived(expanded);
  let subagentList = $derived(Object.values(subagents ?? {}));
  let canSteer = $derived(isRunning && Boolean(chatId && runId));

  async function handleSteer(e: SubmitEvent) {
    e.preventDefault();
    const trimmed = steerText.trim();
    if (!trimmed || !chatId || !runId || isSteering) return;
    isSteering = true;
    try {
      const ok = await steerChatRun(chatId, runId, trimmed);
      if (ok) {
        steerText = '';
        toast.success($t('research.steerSent'));
      } else {
        toast.error($t('research.steerFailed'));
      }
    } catch {
      toast.error($t('research.steerFailed'));
    } finally {
      isSteering = false;
    }
  }
  const statusLabels: Record<ResearchRunStatus, string> = {
    queued: 'research.status.queued',
    running: 'research.status.running',
    cancelling: 'research.status.cancelling',
    completed: 'research.status.completed',
    partial: 'research.status.partial',
    failed: 'research.status.failed',
    cancelled: 'research.status.cancelled',
    interrupted: 'research.status.interrupted',
  };

  function domainFromUrl(url: string): string {
    try {
      return new URL(url).hostname.replace(/^www\./, '');
    } catch {
      return url.slice(0, 40);
    }
  }
</script>

<div class="quip-activity-card mb-3">
  <div class="flex items-center">
    <button
      type="button"
      class="quip-activity-header cursor-pointer flex-1 min-w-0"
      aria-expanded={expanded}
      onclick={() => (manualToggle = manualToggle === null ? !isRunning : !manualToggle)}
    >
      <span class="flex-shrink-0 w-3.5 h-3.5 flex items-center justify-center">
        {#if !isDone}
          <span class="spinner-ring" style="width: 10px; height: 10px; border-width: 1.5px"></span>
        {:else if isError}
          <svg class="w-3.5 h-3.5" viewBox="0 0 24 24" fill="none" stroke="var(--quip-error)" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><path d="M18 6L6 18M6 6l12 12"/></svg>
        {:else}
          <svg class="w-3.5 h-3.5 text-muted opacity-75" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M5 13l4 4L19 7"/></svg>
        {/if}
      </span>

      <span class="flex-1 min-w-0 truncate text-[12px] text-foreground/90 font-medium">
        {#if isSynthesizing || isDone}
          {$t(statusLabels[status])}
        {:else}
          {$t(statusLabels[status])}{#if current.detail} — {current.detail}{/if}
        {/if}
      </span>

      <svg
        class="w-3 h-3 flex-shrink-0 opacity-45"
        viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"
        style="transition: transform var(--quip-d-2) var(--quip-ease-out); transform: rotate({expanded ? 90 : 0}deg)"
      >
        <path d="M9 5l7 7-7 7" />
      </svg>
    </button>

    {#if isRunning && onStop}
      <button
        type="button"
        class="mr-2.5 px-2 py-1 rounded-lg text-[11px] font-medium border border-outline/60 text-muted hover:text-foreground hover:bg-elevated/50 transition-colors cursor-pointer shrink-0"
        onclick={onStop}
      >
        {$t(status === 'cancelling' ? 'research.stopRequested' : 'chat.stopGeneration')}
      </button>
    {/if}
  </div>

  {#if showTimeline || errors.length > 0 || truncated}
    <div class="quip-activity-body quip-activity-body-animate space-y-2">
      {#if showTimeline && history.length > 0}
        <div class="quip-activity-timeline space-y-1">
          {#each history as step, i}
            {@const isActive = i === history.length - 1 && isRunning && step.phase !== 'synthesizing'}

            {#if step.phase === 'decomposing'}
              <div class="flex items-center gap-1.5 text-[11.5px] text-muted">
                {#if isActive}
                  <span class="spinner-ring flex-shrink-0" style="width: 9px; height: 9px; border-width: 1.5px"></span>
                {:else}
                  <svg class="w-2.5 h-2.5 flex-shrink-0 text-muted opacity-75" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M5 13l4 4L19 7"/></svg>
                {/if}
                <span>{$t('research.decomposing')}</span>
              </div>

            {:else if step.phase === 'searching'}
              {#if step.sub_queries?.length}
                {#each step.sub_queries as query}
                  <div class="flex items-center gap-1.5 text-[11.5px] text-muted">
                    {#if isActive}
                      <span class="spinner-ring flex-shrink-0" style="width: 9px; height: 9px; border-width: 1.5px"></span>
                    {:else}
                      <svg class="w-2.5 h-2.5 flex-shrink-0 text-muted opacity-75" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M5 13l4 4L19 7"/></svg>
                    {/if}
                    <span class="truncate">{query}</span>
                  </div>
                {/each}
              {:else}
                <div class="flex items-center gap-1.5 text-[11.5px] text-muted">
                  <span class="spinner-ring flex-shrink-0" style="width: 9px; height: 9px; border-width: 1.5px"></span>
                  <span>{$t('research.searching')}...</span>
                </div>
              {/if}

            {:else if step.phase === 'search_complete'}
              <div class="flex items-center gap-1.5 text-[11.5px] text-subtle">
                <svg class="w-2.5 h-2.5 flex-shrink-0 text-muted opacity-75" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M5 13l4 4L19 7"/></svg>
                <span>{$t('research.sourcesFound', { values: { count: step.sources_found ?? 0 } })}</span>
              </div>

            {:else if step.phase === 'reading'}
              <div class="flex items-center gap-1.5 text-[11.5px] text-muted">
                {#if isActive}
                  <span class="spinner-ring flex-shrink-0" style="width: 9px; height: 9px; border-width: 1.5px"></span>
                {:else}
                  <svg class="w-2.5 h-2.5 flex-shrink-0 text-muted opacity-75" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M5 13l4 4L19 7"/></svg>
                {/if}
                <span>
                  {$t('research.reading')}{step.urls_reading?.length ? ` (${step.urls_reading.length})` : ''}
                </span>
              </div>
              {#if step.urls_reading?.length}
                <div class="ml-4 space-y-0.5">
                  {#each step.urls_reading as url}
                    <div class="text-[10px] text-subtle truncate">{domainFromUrl(url)}</div>
                  {/each}
                </div>
              {/if}

            {:else if step.phase === 'read_complete'}
              <div class="flex items-center gap-1.5 text-[11.5px] text-subtle">
                <svg class="w-2.5 h-2.5 flex-shrink-0 text-muted opacity-75" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M5 13l4 4L19 7"/></svg>
                <span>{$t('research.pagesRead', { values: { count: step.urls_read ?? 0 } })}</span>
              </div>

            {:else if step.phase === 'synthesizing'}
              <div class="flex items-center gap-1.5 text-[11.5px] text-muted">
                {#if isRunning}
                  <span class="spinner-ring flex-shrink-0" style="width: 9px; height: 9px; border-width: 1.5px"></span>
                {:else}
                  <svg class="w-2.5 h-2.5 flex-shrink-0 text-muted opacity-75" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M5 13l4 4L19 7"/></svg>
                {/if}
                <span>{$t('research.synthesizing')}</span>
              </div>

            {:else if step.phase === 'steering'}
              <div class="flex items-center gap-1.5 text-[11.5px] text-muted">
                <svg class="w-2.5 h-2.5 flex-shrink-0" viewBox="0 0 24 24" fill="none" stroke="var(--quip-link)" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12h14"/><path d="M12 5l7 7-7 7"/></svg>
                <span class="truncate">
                  {$t('research.steeringApplied')}{#if step.detail}: {step.detail}{/if}
                </span>
              </div>
            {/if}
          {/each}
        </div>
      {/if}

      {#if showTimeline && subagentList.length > 0}
        <div class="space-y-1.5 pt-1">
          {#each subagentList as agent (agent.task_id)}
            <SubAgentCard {agent} />
          {/each}
        </div>
      {/if}

      {#if showTimeline && canSteer}
        <form class="flex items-center gap-1.5 pt-1" onsubmit={handleSteer}>
          <input
            type="text"
            bind:value={steerText}
            disabled={isSteering}
            maxlength="2000"
            placeholder={$t('research.steerPlaceholder')}
            aria-label={$t('research.steerPlaceholder')}
            class="flex-1 min-w-0 px-2.5 py-1 rounded-lg text-[11.5px] focus:outline-none disabled:opacity-50"
            style="background: var(--quip-bg-raised); border: 1px solid var(--quip-border); color: var(--quip-text)"
          />
          <button
            type="submit"
            disabled={isSteering || !steerText.trim()}
            class="px-2.5 py-1 rounded-lg text-[11px] font-medium transition-colors cursor-pointer shrink-0 disabled:opacity-40 disabled:cursor-not-allowed"
            style="background: var(--quip-bg-raised); border: 1px solid var(--quip-border); color: var(--quip-text)"
          >
            {$t('research.steerSend')}
          </button>
        </form>
      {/if}

      {#if errors.length > 0}
        <ul class="pl-4 list-disc text-[11px] space-y-0.5" style="color: var(--quip-warning)">
          {#each errors as item, i}<li>{item.message}</li>{/each}
        </ul>
      {/if}
      {#if truncated}
        <p class="text-[11px] text-subtle">{$t('research.snapshotTruncated')}</p>
      {/if}
    </div>
  {/if}
</div>
